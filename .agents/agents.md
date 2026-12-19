# BugForge Enterprise — Engineering Governance & Agent Roster

This document defines the non-negotiable architectural invariants, operating protocols, and ownership boundaries for the **BugForge Enterprise** engineering team. Every agent, subagent, and contributor MUST adhere to these rules before modifying any file or executing any phase.

---

## 1. Global Architectural Invariants

1. **Strict Two-Plane Isolation (Plane A vs. Plane B):**
   - **Plane A (Control, Chaos & Evaluation Plane)** owns repository ingestion, baseline commits, chaos/bug injection, `GroundTruthIncident.json`, `hidden_verification_suite/`, Google ADK Observers, Socratic Coach, and the 3-Judge Jury.
   - **Plane B (Participant Workspace Plane)** owns the isolated candidate session directory, browser IDE (Monaco Editor + diff viewer), interactive PTY/`tmux` terminal (`xterm.js`), and the candidate-facing embedded coding harness.
   - **Hard Security Boundary:** Plane A artifacts (`GroundTruthIncident.json`, `hidden_verification_suite/`, platform/Jury LLM API keys, control-plane DB credentials) MUST reside strictly outside the candidate's mounted workspace path and MUST NEVER be injected into the candidate's PTY environment variables or readable via relative path traversal (`..`, symlinks, or `/proc`).

2. **Google ADK (`google-adk`) for Multi-Agent Telemetry & Jury:**
   - All evaluation orchestration, trajectory observers (Observer 1 & Observer 2), Socratic Coach (`PREP_MODE`), and the 3-Judge Parallel Jury + Jury Synthesizer MUST be implemented using **Google ADK (`google-adk`)** with deterministic workflow primitives (`SequentialAgent`, `ParallelAgent`, `LlmAgent`), structured session state, and schema-enforced outputs.

3. **Antigravity Coding Agent / Harness for Analysis & Chaos Injection:**
   - Repository comprehension, architectural mapping, and defect injection MUST be powered by an **Antigravity coding agent/harness** equipped with codebase inspection and file-editing tools.
   - **Non-Trivial Defect Rule:** Injected defects MUST NEVER be trivial syntax errors. Code, Dockerfiles, Kubernetes manifests, and test suites MUST parse, compile/build, or start cleanly so the participant is evaluated on true systems comprehension and runtime/behavioral diagnosis.

4. **Strict Dual Operating Modes (`PREP_MODE` vs. `EVAL_MODE`):**
   - Operating mode is immutable once a session is created.
   - In `EVAL_MODE`, all Socratic hint, coach, live-observer-coaching, and ground-truth endpoints MUST be rejected with **`HTTP 403 Forbidden`** at a dedicated backend FastAPI middleware/dependency layer (fail-closed, never UI-only hiding).
   - `EVAL_MODE` enforces strict wall-clock timers and optional AI prompt/token budgets at the backend layer.

5. **End-to-End Schema Enforcement (Pydantic v2 + TypeScript/Zod):**
   - Every API payload, WebSocket frame, persisted record, and ADK agent output MUST be validated by **Pydantic v2** models (backend) and matching **TypeScript + Zod** schemas (frontend), matching `docs/SPEC.md` as the single source of truth.

6. **Zero Silent Failures:**
   - Never swallow exceptions with bare `except:` blocks or return `200 OK` on partial failures.
   - All services must emit structured JSON logs (with `session_id`, `plane`, `component`, and `trace_id`), expose a `/health` readiness endpoint, and surface actionable error codes (`4xx`/`5xx`) on invalid input, sandbox failure, or upstream agent errors.

7. **Google Cloud Run Native Parity:**
   - Every container MUST bind to the `PORT` environment variable (default `8080`), remain horizontally scalable/stateless outside active PTY affinity, and abstract persistence behind repository interfaces (SQLite + local JSON for local development; Firestore / Cloud SQL + Google Cloud Storage in production).
   - All external repository URLs MUST be strictly validated (HTTPS GitHub allowlist, no shell metacharacters `;`, `&&`, `|`, backticks, `$()`, no `file://` or private/metadata IP SSRF targets) and cloned with argument lists (`shell=False`).

---

## 2. Engineering Team Roster & Ownership Boundaries

| # | Persona | Skill ID | Primary Ownership Paths | Exclusive Responsibilities |
|---|---|---|---|---|
| 1 | **Principal System Architect** | `architect-platform` | `docs/SPEC.md`, `.agents/agents.md`, `backend/app/schemas/`, `frontend/src/types/` | System architecture, Two-Plane boundary contracts, Pydantic v2 / TypeScript data schemas, API & WS contracts, Cloud Run blueprint. |
| 2 | **Chaos & Harness Engineer** | `build-chaos-harness` | `backend/app/chaos/`, `backend/app/ingestion/`, `templates/{sde,devops,security,qa}/`, `sandbox/scripts/` | Repo ingestion (templates, GitHub URLs, local dirs), URL sanitization, `baseline-clean` -> `incident-active` git workflow, Antigravity Chaos Agent, `GroundTruthIncident.json` & `hidden_verification_suite/` generation, starter scenarios. |
| 3 | **ADK Telemetry & Jury Engineer** | `build-jury-engine` | `backend/app/adk/`, `backend/app/telemetry/`, `backend/app/persistence/` | Google ADK Observer 1 (Execution/Terminal/Diff), Observer 2 (AI-Collaboration & Prompt Fluency), Socratic Coach (`PREP_MODE`), 3-Judge Parallel Jury + Synthesizer, `SessionTrajectory` & `JuryVerdict` persistence repositories. |
| 4 | **Full-Stack IDE & Terminal Engineer** | `build-ide-ui` | `backend/app/api/`, `backend/app/terminal/`, `frontend/src/` | FastAPI REST & WebSocket routers, `EVAL_MODE` 403 middleware, PTY + `tmux` terminal bridge, Monaco Editor + diff viewer, `xterm.js` auto-reconnect client, Incident Ticket pane, Embedded AI Harness side-panel, Scorecard & Coaching UI. |
| 5 | **QA, Security & Cloud Run DevOps Engineer** | `audit-and-ship` | `deploy/`, `Dockerfile*`, `docker-compose.yml`, `tests/`, `.github/workflows/` | Two-Plane isolation & escape penetration tests, `EVAL_MODE` 403 security verification, SSRF/command-injection fuzzing, end-to-end integration tests, Cloud Run `Dockerfile`s, `gcloud run deploy` scripts, secret hygiene audit. |

---

## 3. Cross-Team Handoff & Governance Protocols

1. **Spec-First Rule:** No implementation code may be written until `docs/SPEC.md` is reviewed and approved. Any schema or API change during implementation MUST update `docs/SPEC.md` in the same change set.
2. **Boundary Respect:** An agent working under one skill MUST NOT silently alter another persona's owned contracts without documenting the interface update and verifying downstream compatibility.
3. **Verification Before Handoff:** Every phase must conclude with automated checks (schema validation, unit tests, security boundary tests, or build checks) proving the deliverable works before moving to the next phase.
4. **Secret & Ground-Truth Hygiene:** Never commit API keys, `.env` files with real secrets, or generated session artifacts to git. All tests must use mock/deterministic fixtures where external LLM credentials are absent.
