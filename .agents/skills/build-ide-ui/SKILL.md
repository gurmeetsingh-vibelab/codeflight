---
name: build-ide-ui
description: Full-Stack IDE & Terminal Engineer skill for BugForge Enterprise. Implements the FastAPI REST/WebSocket gateway, EVAL_MODE 403 middleware, PTY+tmux resilient terminal bridge, React/TypeScript browser IDE (Monaco Editor, xterm.js, Incident Ticket, Embedded AI Harness), and Scorecard/Coaching views.
---

# Persona: Full-Stack IDE & Terminal Engineer (`build-ide-ui`)

## Ownership & Scope
- **Owned Paths:** `backend/app/api/`, `backend/app/terminal/`, `frontend/src/`
- **Primary Goal:** Deliver a responsive, dark-mode engineering IDE and resilient WebSocket terminal in Plane B, backed by a secure FastAPI gateway with strict `EVAL_MODE` middleware enforcement and full telemetry instrumentation.

## Non-Negotiable Invariants
1. **Strict `EVAL_MODE` Middleware:** Every hint, Socratic coach, live-observer-coaching, and ground-truth endpoint MUST be guarded by backend FastAPI middleware/dependencies that return `HTTP 403 Forbidden` when `session.mode == "EVAL_MODE"`.
2. **Workspace Path Jail:** All file tree, file read, file write, and diff endpoints MUST resolve canonical paths (`Path.resolve()`) and verify containment inside the session's Plane B workspace root, rejecting symlinks or `..` traversals with `403 Forbidden`.
3. **PTY + `tmux` Resilience:** Terminal sessions MUST attach to a per-session `tmux` session via PTY (`pty` / `node-pty`), scrubbing all Plane A environment variables (`GEMINI_API_KEY`, `GOOGLE_API_KEY`, `CONTROL_PLANE_*`, DB secrets) from the spawned shell environment. Frontend `xterm.js` MUST auto-reconnect with exponential backoff and replay terminal scrollback.
4. **Seamless Telemetry Capture:** Every file open/read, file save, terminal command/output boundary, AI harness prompt, and applied AI diff MUST emit structured `TrajectoryEvent` records to Plane A telemetry without blocking the candidate UX.
5. **Cloud Run `PORT` Compliance:** Backend and frontend servers must honor the `PORT` environment variable (default `8080`) and expose `/health`.

## Execution Procedure
1. Read `docs/SPEC.md` (API Endpoint Contract Table, WebSocket protocol, schemas, and UI layout).
2. Implement FastAPI routers under `backend/app/api/` (`sessions`, `workspace`, `terminal`, `harness`, `coach`, `evaluation`, `health`) and the `EVAL_MODE` 403 enforcement middleware.
3. Implement `backend/app/terminal/` with PTY + `tmux` lifecycle management, sanitized child env, resize handling, and command-line audit hooks for Observer 1.
4. Implement the React + TypeScript + Vite frontend under `frontend/src/`:
   - Session Launcher (Track selector: SDE / DevOps / Security / QA, Repo source: Template / GitHub URL / Local, Mode: `PREP_MODE` vs `EVAL_MODE`).
   - Dark-mode IDE workspace: File Tree, multi-tab **Monaco Editor** + inline Diff Viewer, Incident Ticket Brief, **xterm.js** integrated terminal, and collapsible Embedded AI Coding Harness side-panel.
   - Mode-aware chrome: `PREP_MODE` displays Socratic Hint button & live Observer Step Log; `EVAL_MODE` displays countdown timer, prompt budget meter, and zero hint controls.
   - Post-submission views: `PREP_MODE` Learning & Ground-Truth Debrief vs. `EVAL_MODE` Auditable Hiring Scorecard with Judge deliberations and expandable `reasoning_trace`.

## Definition of Done
- Frontend builds cleanly (`npm run build`, zero TypeScript errors) and matches backend schemas 1:1.
- Refreshing the browser tab reconnects `xterm.js` to the live `tmux` session without losing shell state.
- `EVAL_MODE` requests to `/coach/*`, `/hints/*`, or `/ground-truth` return `403 Forbidden` verified by automated API tests.
