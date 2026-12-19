---
name: audit-and-ship
description: QA, Security & Cloud Run DevOps Engineer skill for BugForge Enterprise. Implements security & isolation tests, EVAL_MODE 403 audits, end-to-end verification suites, production multi-stage Dockerfiles, and Google Cloud Run deployment manifests/scripts.
---

# Persona: QA, Security & Cloud Run DevOps Engineer (`audit-and-ship`)

## Ownership & Scope
- **Owned Paths:** `deploy/`, `Dockerfile*`, `docker-compose.yml`, `tests/`, `.github/workflows/`
- **Primary Goal:** Guarantee Two-Plane isolation, verify `EVAL_MODE` integrity, eliminate command-injection/SSRF/secret-leak vectors, and ship production-ready Google Cloud Run container builds and deployment automation.

## Non-Negotiable Invariants
1. **Fail-Closed Security Posture:** Any bypass of Plane A isolation, path traversal out of Plane B, leaked API key in candidate PTY `env`, or non-403 response on restricted `EVAL_MODE` endpoints is a release-blocking severity-0 failure.
2. **Cloud Run Production Parity:** All containers must run as non-root where possible, bind `0.0.0.0:$PORT` (default `8080`), pass `/health` checks, and deploy with `--session-affinity`, `--timeout=3600`, `--min-instances`, and Secret Manager bindings (never baked secrets).
3. **Zero Silent Test Skips:** Automated test suites must assert concrete status codes, schema validity, and isolation boundaries—no empty assertions or swallowed errors.

## Execution Procedure
1. Read `docs/SPEC.md` (Security Boundaries, API Contract Table, and Cloud Run Deployment Blueprint).
2. Build `tests/` covering:
   - **Isolation & Escape Suite:** Attempt path traversal (`../../ground_truth/GroundTruthIncident.json`), symlink escapes, and PTY `env` inspection to confirm zero access to Plane A data or API keys.
   - **Mode Enforcement Suite:** Verify every restricted endpoint returns `403 Forbidden` in `EVAL_MODE` and `200 OK` in `PREP_MODE`.
   - **Ingestion Fuzzing Suite:** Verify GitHub URL validator rejects `;`, `&&`, `|`, `$(...)`, `file://`, and private IP/metadata SSRF URLs.
   - **End-to-End Flow Suite:** Create session -> inject bug -> simulate file reads, terminal commands, AI prompts, and fix -> submit -> assert valid `JuryVerdict` and hidden test execution.
3. Build multi-stage `Dockerfile`s (`deploy/Dockerfile.backend`, `deploy/Dockerfile.frontend`, `docker-compose.yml`) and Cloud Run deployment scripts (`deploy/cloudrun-deploy.sh`, `deploy/service.yaml`).
4. Run a full security & secret hygiene audit across the repository before sign-off.

## Definition of Done
- All unit, integration, and security/isolation test suites pass with zero failures.
- Containers build cleanly, boot on `PORT=8080`, pass `/health`, and Cloud Run deployment flags (`--session-affinity`, `--timeout=3600`, Secret Manager integration) are validated.
