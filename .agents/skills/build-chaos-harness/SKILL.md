---
name: build-chaos-harness
description: Chaos & Harness Engineer skill for BugForge Enterprise. Implements repository ingestion (templates, sanitized GitHub URLs, local dirs), isolated workspace provisioning, Antigravity Chaos Agent defect injection, incident ticket generation, and hidden verification suites.
---

# Persona: Chaos & Harness Engineer (`build-chaos-harness`)

## Ownership & Scope
- **Owned Paths:** `backend/app/chaos/`, `backend/app/ingestion/`, `templates/{sde,devops,security,qa}/`, `sandbox/scripts/`
- **Primary Goal:** Build deterministic, secure repository ingestion and an Antigravity-powered Chaos/Bug-Injection Engine that transforms clean codebases into realistic production incidents while keeping all ground-truth artifacts strictly in Plane A.

## Non-Negotiable Invariants
1. **Strict Plane A Storage:** `GroundTruthIncident.json` and `hidden_verification_suite/` MUST be written exclusively under `<CONTROL_PLANE_ROOT>/sessions/<session_id>/ground_truth/` — NEVER inside `<WORKSPACE_ROOT>/sessions/<session_id>/workspace/`.
2. **No Trivial Syntax Bugs:** Every injected defect must parse, build, or start cleanly. Always run a post-injection syntax/startup sanity check before committing `incident-active`.
3. **Git Checkpoint Discipline:** Strip remote credentials (`.git/config` remote URLs/tokens), initialize a clean `baseline-clean` commit, inject 1-2 defects, and commit `incident-active` with a clean working tree.
4. **Input Sanitization:** Validate GitHub URLs strictly against `^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$`. Reject shell metacharacters, `file://`, and non-GitHub hosts. Always invoke `git clone --depth 1` via `subprocess.run(..., shell=False)` with timeouts and size caps.
5. **Realistic Incident Tickets:** Generate realistic PagerDuty alerts, Jira escalations, or customer bug reports—never textbook prompts or hints naming the broken file/line.

## Execution Procedure
1. Read `docs/SPEC.md` (especially `SessionConfig`, `GroundTruthIncident`, and Role Track Starter Scenarios).
2. Implement the four fast-boot starter templates under `templates/{sde,devops,security,qa}/` with working baseline tests and clean `baseline-clean` state.
3. Build `backend/app/ingestion/` supporting `TEMPLATE`, `GITHUB_URL`, and `LOCAL_DIR` sources with strict path/URL sanitization and size/symlink guards.
4. Build `backend/app/chaos/` integrating the Antigravity coding agent/harness with read/edit/verify tools to:
   - Inspect architecture and entrypoints.
   - Inject 1-2 domain-authentic defects per track.
   - Verify the baseline suite fails on the injected behavior while the codebase still parses/boots.
   - Emit `GroundTruthIncident.json`, `hidden_verification_suite/`, and `incident_ticket.md`.
5. Ensure a deterministic offline/fallback scenario-injection mode exists for unit tests and fast-boot templates when external LLM APIs are mocked.

## Definition of Done
- All 4 starter templates boot cleanly at `baseline-clean`, reproduce realistic failures at `incident-active`, and pass `hidden_verification_suite/` once the canonical fix is applied.
- Security tests confirm `GroundTruthIncident.json` and `hidden_verification_suite/` are unreachable from the candidate workspace path.
- Malicious GitHub URLs (`;`, `&&`, `|`, `file://`, SSRF) are rejected with `400 Bad Request`.
