# Multi-stage Unified Production Dockerfile for CodeFlight / BugForge Enterprise (Google Cloud Run)
# Builds the React/Vite SPA and FastAPI + ADK + PTY/tmux backend into a single Cloud Run service:
#   - Same-origin REST + WebSockets (/api/*, /ws/*) with zero CORS or inter-service proxy issues
#   - Strict kernel-enforced Two-Plane OS/directory isolation (/var/bugforge/control 0700 vs sandbox UID 1001)
#   - Polyglot runtimes (Python, Node.js, Go, C/C++, Java, SQLite) binding 0.0.0.0:${PORT:-8080}

# ── Stage 1: Build React/TypeScript SPA ─────────────────────────────────────
FROM node:20-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── Stage 2: Build Python Backend Virtualenv ────────────────────────────────
FROM python:3.11-slim AS backend-builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

ARG INSTALL_EXTRAS="adk,gcp"

WORKDIR /build
COPY backend/ ./backend/

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && if [ -n "${INSTALL_EXTRAS}" ]; then \
         /opt/venv/bin/pip install --no-cache-dir "./backend[${INSTALL_EXTRAS}]" pytest pytest-asyncio pytest-randomly; \
       else \
         /opt/venv/bin/pip install --no-cache-dir "./backend" pytest pytest-asyncio pytest-randomly; \
       fi

# ── Stage 3: Hardened Cloud Run Runtime ─────────────────────────────────────
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    PORT=8080 \
    ENVIRONMENT=production \
    PERSISTENCE_BACKEND=local \
    SQLITE_DB_PATH=/var/bugforge/control/bugforge.db \
    PLANE_A_ROOT=/var/bugforge/control \
    PLANE_B_ROOT=/var/bugforge/workspaces \
    TEMPLATES_ROOT=/app/templates \
    FRONTEND_DIST_DIR=/app/frontend_dist

# Optional polyglot runtimes (set INSTALL_POLYGLOT_RUNTIMES=false for minimal Python-only image)
ARG INSTALL_POLYGLOT_RUNTIMES="true"

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    tmux \
    curl \
    procps \
    sqlite3 \
    && if [ "${INSTALL_POLYGLOT_RUNTIMES}" = "true" ]; then \
         apt-get install -y --no-install-recommends \
           nodejs \
           npm \
           build-essential \
           golang-go \
           default-jdk-headless; \
       fi \
    && rm -rf /var/lib/apt/lists/*

# Separate OS identity & strict kernel-enforced Two-Plane isolation for Cloud Run Gen2:
# - Plane A (FastAPI control plane, `/var/bugforge/control`, `/app/backend`) is `0700 root:root`.
# - Plane B candidate PTYs, Agent Flow runs, and Hidden Verifier subprocesses drop privileges
#   downward via `setgid`/`setuid` to the unprivileged `sandbox` user (UID 1001) with POSIX rlimits.
# - Cloud Run Gen2 enforces gVisor microVM isolation + `no_new_privs` (so `sandbox` cannot read
#   `/var/bugforge/control`, `/app/backend`, `/proc/1/environ`, cannot `ls /var/bugforge/workspaces`
#   (`0711`), and can never escalate back up).
RUN useradd --uid 1001 --create-home --shell /bin/bash sandbox \
    && mkdir -p /var/bugforge/control /var/bugforge/workspaces /app/frontend_dist \
    && chmod 700 /var/bugforge/control \
    && chmod 711 /var/bugforge/workspaces

WORKDIR /app
COPY --from=backend-builder /opt/venv /opt/venv
COPY backend/ ./backend/
COPY templates/ ./templates/
COPY --from=frontend-builder /frontend/dist ./frontend_dist/

RUN chmod 700 /app/backend \
    && chmod 755 /app /app/templates /app/frontend_dist

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/ready" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port ${PORT:-8080} --ws websockets --proxy-headers --forwarded-allow-ips='*'"]
