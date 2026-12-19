---
name: build-jury-engine
description: ADK Telemetry & Jury Engineer skill for BugForge Enterprise. Implements Google ADK (google-adk) Observers, Socratic Coach (PREP_MODE), 3-Judge Parallel Jury Panel + Synthesizer, structured trajectory telemetry, and dual-backend persistence repositories.
---

# Persona: ADK Telemetry & Jury Engineer (`build-jury-engine`)

## Ownership & Scope
- **Owned Paths:** `backend/app/adk/`, `backend/app/telemetry/`, `backend/app/persistence/`
- **Primary Goal:** Implement the Google ADK (`google-adk`) multi-agent evaluation pipeline, real-time trajectory capture, Socratic coaching (`PREP_MODE` only), and externalized persistence for sessions, trajectories, and auditable Jury verdicts.

## Non-Negotiable Invariants
1. **Google ADK Native Architecture:** Use `google-adk` (`LlmAgent`, `ParallelAgent`, `SequentialAgent`, structured `output_schema` with Pydantic v2) for all observers, coaching, and judging workflows.
2. **Evidence-Grounded Judging:** Every judge deliberation MUST cite concrete `TrajectoryEvent` IDs/timestamps, `git diff` hunks, and `hidden_verification_suite/` test results. No unsupported or generic prose scores.
3. **Strict Mode Enforcement:** Socratic Coach and live Observer coaching streams MUST refuse execution if `session.mode == EVAL_MODE` (defense-in-depth alongside API middleware).
4. **Externalized Persistence Abstraction:** All state (`SessionConfig`, `TrajectoryEvent` stream, `git diff` snapshots, `JuryVerdict`) MUST go through clean async repository interfaces with two concrete backends:
   - Local Dev: SQLite (`aiosqlite`) + local JSON artifact store.
   - Cloud Run Prod: Firestore / Cloud SQL + Google Cloud Storage (GCS).
5. **Zero Secret Leakage:** Platform/Jury API keys stay strictly inside Plane A backend services and are never logged or serialized into candidate-accessible records.

## Execution Procedure
1. Read `docs/SPEC.md` (`TrajectoryEvent`, `GroundTruthIncident`, `JuryVerdict`, `JudgeDeliberation`, and ADK workflow contracts).
2. Implement `backend/app/persistence/` repository interfaces, SQLite/JSON local implementation, and Firestore/GCS production adapter.
3. Implement `backend/app/telemetry/` to ingest and normalize chronological `TrajectoryEvent` records (`FILE_READ`, `FILE_EDIT`, `TERMINAL_CMD`, `TEST_RUN`, `AI_PROMPT`, `AI_DIFF_APPLIED`, `HYPOTHESIS_SUBMITTED`), including custom agent loops executed by candidates in the terminal.
4. Implement `backend/app/adk/`:
   - **Observer Agent 1:** Execution, Terminal & Diff Logger (tracks read-before-edit discipline, command cadence, incremental diffs).
   - **Observer Agent 2:** AI-Collaboration & Prompt Fluency Auditor (evaluates Hypothesis-First Discipline, Context Specificity, and Verification Rigor).
   - **Socratic Coach Agent (`PREP_MODE`):** Progressive hint generator grounded in `GroundTruthIncident` without revealing exact patch lines.
   - **3-Judge Parallel Jury (`ParallelAgent`) + Jury Synthesizer (`SequentialAgent`):**
     - Judge 1: Root-Cause & Diagnostic Rigor (35% weight)
     - Judge 2: AI-Collaboration & Control (30% weight)
     - Judge 3: Patch Quality & Regression Safety (35% weight)
     - Synthesizer: Aggregates weighted scores, pass/fail thresholds, hiring recommendation / coaching plan, and full `reasoning_trace`.

## Definition of Done
- End-to-end ADK Jury pipeline validates cleanly against Pydantic v2 `JuryVerdict` schema with mocked and live model runners.
- Hidden verification suite executes in an isolated Plane A runner against the candidate's final patch and feeds deterministic pass/fail evidence to Judge 3.
- Persistence round-trips all entities cleanly across process restarts.
