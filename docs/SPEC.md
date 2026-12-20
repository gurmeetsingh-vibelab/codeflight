# CodeFlight — System Specification (`docs/SPEC.md`)

**Version:** 1.1.0  
**Status:** Production Architecture Specification  
**Author:** Principal System Architect (`architect-platform`) & API/Cloud Run Team

---

## 1. Executive Overview & Architectural Principles

**CodeFlight** is a cloud-native, AI-assisted engineering evaluation platform supporting industry and academic tracks including **SDE**, **Full-Stack**, **Frontend**, **Data Engineering**, **DevOps / SRE**, **Security**, **QA / SDET**, **MLOps**, **AIOps**, **Greenfield**, **CS Foundations**, **DSA**, **Systems/OS**, **DBMS/SQL**, and **Software Capstones**.

The platform is governed by four foundational invariants:
1. **Strict Two-Plane Isolation:**
   - **Plane A (Control, Chaos & Evaluation Plane)** is owned exclusively by the platform. It executes repository ingestion, Antigravity defect injection, hidden test verification, Google ADK telemetry observers, Socratic coaching (`PREP_MODE`), and the 3-Judge Jury.
   - **Plane B (Participant Workspace Plane)** is the candidate's isolated sandbox, providing a browser IDE (Monaco Editor + diff viewer), a real Linux terminal (`xterm.js` over WebSocket -> PTY + `tmux`), an optional Embedded AI Coding Harness, and full shell/runtime freedom to write manual fixes or custom agentic scripts.
   - Plane A files (`GroundTruthIncident.json`, `hidden_verification_suite/`) and secrets (LLM API keys, DB credentials) are strictly outside Plane B's filesystem root and scrubbed from Plane B's PTY environment.
2. **Strict Dual Operating Modes (`PREP_MODE` vs. `EVAL_MODE`):**
   - Enforced at both the **FastAPI middleware/dependency layer** (returning `HTTP 403 Forbidden` on all hint, Socratic coach, live-observer-coaching, and ground-truth routes in `EVAL_MODE`) and the **filesystem isolation layer**.
3. **Google ADK (`google-adk`) Multi-Agent Orchestration:**
   - Deterministic orchestration of Observer 1, Observer 2, Socratic Coach (`PREP_MODE`), and the Parallel 3-Judge Jury + Jury Synthesizer with Pydantic v2 schema-enforced outputs.
4. **Google Cloud Run Native Architecture:**
   - Stateless container design with `PORT` binding (default `8080`), `/health` readiness probes, `--session-affinity` + `--timeout=3600` for resilient WebSocket/`tmux` PTYs, and abstracted external persistence (SQLite/JSON locally; Firestore / Cloud SQL + Cloud Storage in production).

---

## 2. System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Browser Client (Plane B UI)"]
        IDE["Monaco Editor + Diff Viewer + File Tree"]
        Ticket["Incident Ticket Pane"]
        TermUI["xterm.js Terminal (Auto-Reconnect + Replay)"]
        HarnessUI["Embedded AI Coding Harness Side-Panel"]
        ModeUI["PREP: Socratic Hints & Observer Log | EVAL: Timer & Budget"]
    end

    subgraph CloudRun["Google Cloud Run (PORT=8080, --session-affinity, --timeout=3600)"]
        subgraph Gateway["FastAPI API & WebSocket Gateway"]
            ModeMW["EVAL_MODE 403 Guard Middleware"]
            RestAPI["REST API Routers (/api/v1/*)"]
            WSBridge["WebSocket PTY Bridge (/ws/terminal/{id})"]
            Health["/health Readiness Endpoint"]
        end

        subgraph PlaneA["Plane A: Control, Chaos & Evaluation Plane (Platform-Only)"]
            Ingest["Repo Ingestion & URL Sanitizer (Template / GitHub / Local)"]
            Chaos["Antigravity Chaos / Bug-Injection Agent"]
            GTStore["Isolated Ground Truth Dir (GroundTruthIncident.json + hidden_verification_suite/)"]
            HiddenRunner["Isolated Hidden Verification Runner"]

            subgraph ADK["Google ADK Multi-Agent Engine (google-adk)"]
                Obs1["Observer 1: Execution, Terminal & Diff Logger"]
                Obs2["Observer 2: AI-Collaboration & Prompt Fluency Auditor"]
                Coach["Socratic Coach Agent (PREP_MODE Only)"]
                subgraph Jury["3-Judge Parallel Jury (ParallelAgent)"]
                    J1["Judge 1: Root-Cause & Diagnostic Rigor (35%)"]
                    J2["Judge 2: AI-Collaboration & Control (30%)"]
                    J3["Judge 3: Patch Quality & Regression Safety (35%)"]
                end
                Synth["Jury Synthesizer (SequentialAgent -> JuryVerdict)"]
            end
        end

        subgraph PlaneB["Plane B: Candidate Sandbox (Scrubbed Env, Jailed Path)"]
            WorkDir["Mounted Session Workspace (/var/bugforge/workspaces/{id}/repo)"]
            TMUX["PTY + tmux Session (Candidate Shell / Custom Agent Loops)"]
            EmbedAgent["Candidate-Facing AI Coding Harness (Workspace-Scoped)"]
        end
    end

    subgraph External["Externalized Persistence & Secrets"]
        DB["Repository Interface: Local SQLite+JSON / Prod Firestore+Cloud SQL"]
        GCS["Artifact Store: Local FS / Prod Google Cloud Storage"]
        Secrets["Google Secret Manager (Platform & Jury API Keys — Plane A Only)"]
    end

    IDE --> RestAPI
    Ticket --> RestAPI
    ModeUI --> ModeMW
    HarnessUI --> RestAPI
    TermUI <--> WSBridge

    ModeMW --> RestAPI
    RestAPI --> Ingest
    RestAPI --> WorkDir
    RestAPI --> EmbedAgent
    RestAPI --> Coach
    WSBridge <--> TMUX
    TMUX <--> WorkDir
    EmbedAgent <--> WorkDir

    Ingest --> Chaos
    Chaos -->|Writes baseline-clean & incident-active| WorkDir
    Chaos -->|Writes hidden ground truth| GTStore

    RestAPI -->|FILE_READ / FILE_EDIT / HYPOTHESIS| Obs1
    TMUX -->|TERMINAL_CMD / TEST_RUN / git diff| Obs1
    EmbedAgent -->|AI_PROMPT / AI_DIFF_APPLIED| Obs2
    TMUX -->|Custom Agent Scripts| Obs2

    RestAPI -->|On Submit| HiddenRunner
    HiddenRunner -->|Applies candidate diff & runs hidden tests| GTStore
    HiddenRunner --> J3
    Obs1 --> J1
    Obs2 --> J2
    GTStore --> J1
    GTStore --> Coach
    J1 --> Synth
    J2 --> Synth
    J3 --> Synth

    Obs1 --> DB
    Obs2 --> DB
    Synth --> DB
    GTStore --> GCS
    Secrets -.->|Injected only into Plane A| PlaneA
```

### Two-Plane Filesystem & Process Isolation Contract

| Asset | Plane | Filesystem Path (Container) | Candidate Access |
|---|---|---|---|
| Candidate Repository | Plane B | `/var/bugforge/workspaces/{session_id}/repo` | Read/Write (jailed) |
| `tmux` Socket | Plane B | `/var/bugforge/workspaces/{session_id}/.tmux.sock` | Own session only |
| `GroundTruthIncident.json` | Plane A | `/var/bugforge/control/{session_id}/ground_truth/GroundTruthIncident.json` | **DENIED** (0700 control user) |
| `hidden_verification_suite/` | Plane A | `/var/bugforge/control/{session_id}/ground_truth/hidden_verification_suite/` | **DENIED** (0700 control user) |
| Platform & Jury API Keys | Plane A | Process env of Plane A worker only | **SCRUBBED** from PTY `env` |

---

## 3. Complete Directory & File Tree

```text
bugforge-enterprise/
├── .agents/
│   ├── agents.md                               # Governance invariants & 5-persona roster
│   └── skills/
│       ├── architect-platform/SKILL.md
│       ├── build-chaos-harness/SKILL.md
│       ├── build-jury-engine/SKILL.md
│       ├── build-ide-ui/SKILL.md
│       └── audit-and-ship/SKILL.md
├── docs/
│   └── SPEC.md                                 # This specification (Single Source of Truth)
├── backend/
│   ├── pyproject.toml                          # Python 3.11+, FastAPI, Pydantic v2, google-adk, aiosqlite
│   ├── app/
│   │   ├── main.py                             # FastAPI app factory, CORS, lifespan, PORT=8080
│   │   ├── config.py                           # Pydantic Settings (PLANE_A_ROOT, PLANE_B_ROOT, PERSISTENCE_BACKEND)
│   │   ├── schemas/                            # Pydantic v2 Single-Source Data Contracts
│   │   │   ├── __init__.py
│   │   │   ├── session.py                      # SessionConfig, RepoSource, OperatingMode, RoleTrack
│   │   │   ├── incident.py                     # GroundTruthIncident, IncidentTicket, HiddenTestCommand
│   │   │   ├── trajectory.py                   # TrajectoryEvent, EventType, typed event payloads
│   │   │   ├── verdict.py                      # JuryVerdict, JudgeDeliberation, EvidenceCitation, HiddenSuiteResult
│   │   │   └── harness.py                      # HarnessPromptRequest/Response, HintRequest/Response
│   │   ├── middleware/
│   │   │   ├── mode_guard.py                   # Strict EVAL_MODE HTTP 403 Forbidden enforcement
│   │   │   └── path_jail.py                    # Canonical Plane B path containment guard
│   │   ├── ingestion/
│   │   │   ├── validator.py                    # GitHub HTTPS allowlist, SSRF & command-injection sanitizer
│   │   │   ├── repo_loader.py                  # Template copy, shallow git clone (--depth 1), local dir loader
│   │   │   └── git_ops.py                      # Strip remote credentials, baseline-clean & incident-active commits
│   │   ├── chaos/
│   │   │   ├── antigravity_harness.py          # Antigravity coding agent/harness client & tool loop
│   │   │   ├── injector.py                     # Multi-track defect injection + post-injection syntax/boot verifier
│   │   │   ├── ticket_generator.py             # Realistic PagerDuty/Jira/Customer escalation generator
│   │   │   └── template_catalog.py             # Deterministic fast-boot defect specs for 4 starter tracks
│   │   ├── terminal/
│   │   │   ├── pty_manager.py                  # PTY + tmux session lifecycle, env scrubber, resize, buffer replay
│   │   │   └── command_hook.py                 # Shell prompt/command capture -> Observer 1 TrajectoryEvent
│   │   ├── telemetry/
│   │   │   ├── collector.py                    # Async TrajectoryEvent ingestor, sequence numbering, diff snapshots
│   │   │   └── diff_tracker.py                 # Incremental git diff capture vs incident-active
│   │   ├── adk/
│   │   │   ├── runner.py                       # Google ADK Runner & SessionService wrapper
│   │   │   ├── observer_execution.py           # Observer Agent 1 (Execution, Terminal & Diff Logger)
│   │   │   ├── observer_ai_collab.py           # Observer Agent 2 (AI-Collaboration & Prompt Fluency Auditor)
│   │   │   ├── socratic_coach.py               # Socratic Coach Agent (PREP_MODE only, progressive hints)
│   │   │   ├── jury_judges.py                  # ParallelAgent: Judge 1, Judge 2, Judge 3
│   │   │   ├── jury_synthesizer.py             # SequentialAgent: Synthesizer -> JuryVerdict
│   │   │   └── hidden_verifier.py              # Plane A isolated test runner executing hidden_verification_suite/
│   │   ├── persistence/
│   │   │   ├── base.py                         # Abstract async Repository interfaces
│   │   │   ├── local_sqlite.py                 # Local dev: SQLite (aiosqlite) + local JSON/diff artifacts
│   │   │   └── gcp_store.py                    # Cloud Run prod: Firestore / Cloud SQL + Google Cloud Storage
│   │   └── api/
│   │       ├── health.py                       # GET /health
│   │       ├── sessions.py                     # POST/GET /api/v1/sessions, submit, status
│   │       ├── workspace.py                    # File tree, read, write, git diff, hypothesis submission
│   │       ├── terminal.py                     # WS /ws/terminal/{session_id}
│   │       ├── harness.py                      # POST /api/v1/sessions/{id}/harness/prompt & apply-diff
│   │       ├── coach.py                        # PREP_MODE only: Socratic hints, live observer log, ground truth
│   │       └── evaluation.py                   # GET verdict, hiring scorecard JSON/UI, reasoning trace
├── frontend/
│   ├── package.json                            # React 18, TypeScript, Vite, Tailwind, Monaco, xterm.js, Zod
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── types/                              # Zod + TypeScript 1:1 mirrors of backend/app/schemas/
│       │   ├── session.ts
│       │   ├── incident.ts
│       │   ├── trajectory.ts
│       │   └── verdict.ts
│       ├── api/
│       │   ├── client.ts                       # Typed REST client with 403/budget/timer error handling
│       │   └── terminalSocket.ts               # Resilient WebSocket client with backoff & scrollback replay
│       ├── components/
│       │   ├── launcher/SessionLauncher.tsx    # Track, Repo Source, Mode (PREP vs EVAL) configurator
│       │   ├── ide/WorkspaceLayout.tsx         # Resizable dark-mode IDE layout
│       │   ├── ide/FileTree.tsx                # Workspace file explorer (emits FILE_READ)
│       │   ├── ide/CodeEditor.tsx              # Multi-tab Monaco Editor + Diff Viewer
│       │   ├── ide/IncidentTicketPane.tsx      # PagerDuty/Jira incident brief + Hypothesis logger
│       │   ├── ide/TerminalPane.tsx            # xterm.js + FitAddon + reconnect status banner
│       │   ├── ide/AiHarnessPanel.tsx          # Embedded AI Coding Assistant + diff review/apply
│       │   ├── prep/SocraticCoachDrawer.tsx    # PREP_MODE progressive hints + live Observer Step Log
│       │   ├── eval/EvalStatusBar.tsx          # EVAL_MODE countdown timer + AI prompt/token budget bar
│       │   └── results/VerdictDashboard.tsx    # PREP debrief vs EVAL Auditable Hiring Scorecard
├── sandbox/
│   ├── scripts/
│   │   ├── init_sandbox.sh                     # Prepares Plane B workspace permissions & tmux config
│   │   └── bash_audit_rc.sh                    # PROMPT_COMMAND / DEBUG trap logging commands to telemetry pipe
│   └── tmux.conf                               # History limit (50k), mouse support, status-off clean PTY
├── templates/
│   ├── sde/                                    # Order-fulfillment & inventory microservice (FastAPI + asyncio)
│   ├── devops/                                 # Containerized API + Dockerfile + K8s manifests + Nginx proxy
│   ├── security/                               # Multi-tenant Document Vault API (JWT + RBAC + export CLI)
│   └── qa/                                     # Async Payment Webhook Processor + Pytest suite & fixtures
├── deploy/
│   ├── Dockerfile.backend                      # Multi-stage Python 3.11 + tmux + git + non-root runtime
│   ├── Dockerfile.frontend                     # Multi-stage Node 20 build -> Nginx static (PORT=8080)
│   ├── docker-compose.yml                      # Local parity stack (backend + frontend + mounted volumes)
│   ├── service.yaml                            # Cloud Run Knative Service manifest
│   └── cloudrun-deploy.sh                      # Production gcloud run deploy script with session-affinity
└── tests/
    ├── unit/                                   # Schema validation, URL sanitizer, ADK mocked agents
    ├── security/                               # Plane A escape tests, EVAL_MODE 403 matrix, PTY env scrub tests
    └── integration/                            # End-to-end session lifecycle & hidden suite verification
```

---

## 4. Exact Data Contracts & Schemas

All backend schemas use **Pydantic v2** (`model_config = ConfigDict(extra="forbid", strict=False)`) with ISO-8601 UTC timestamps (`datetime`). Frontend schemas mirror these exactly in TypeScript + Zod.

### 4.1 `SessionConfig`

| Field | Type | Validation / Default | Description |
|---|---|---|---|
| `session_id` | `str` (UUIDv4) | Auto-generated, immutable | Unique session identifier |
| `role_track` | `Literal["sde", "devops", "security", "qa", "mlops", "aiops", "greenfield"]` | Required | Engineering evaluation track |
| `mode` | `Literal["PREP_MODE", "EVAL_MODE"]` | Required, immutable after creation | Controls hint/ground-truth access & timer enforcement |
| `task_type` | `Literal["BUG_FIX", "FEATURE_IMPROVEMENT", "ARCHITECTURE_DESIGN", "NEW_PROJECT", "PIPELINE_FLOW_BUG"]` | Default `"BUG_FIX"` | Assessment task archetype |
| `repo_source_type` | `Literal["TEMPLATE", "GITHUB_URL", "LOCAL_DIR", "EMPTY_PROJECT"]` | Required | Origin of repository (`EMPTY_PROJECT` scaffolds a clean project) |
| `repo_source_ref` | `str` | Required (normalized to `"empty"` for `EMPTY_PROJECT`); if `GITHUB_URL`, must match `^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$` | Template ID, sanitized GitHub URL, allowed local path, or `"empty"` |
| `difficulty` | `Literal["junior", "mid", "senior", "staff"]` | Default `"senior"` | Controls defect subtlety & multi-file complexity |
| `time_limit_minutes` | `int \| None` | `15 <= v <= 180`; required (`default=60`) in `EVAL_MODE`, optional in `PREP_MODE` | Hard wall-clock deadline |
| `ai_harness_enabled` | `bool` | Default `True` | Enables/disables Candidate Gemini Chat Assistant |
| `sandbox_gemini_api_enabled` | `bool` | Default `True` | Enables/disables candidate-scoped Sandbox Gemini API (`$BUGFORGE_GEMINI_ENDPOINT`) |
| `allow_direct_coding_agent` | `bool` | Default `False` | When `False`, `mode="agent"` in IDE harness returns `HTTP 403 Forbidden` |
| `candidate_chat_instructions` | `str` | Default `""`, max 3000 chars | Organizer-authored system rules enforced on Candidate Gemini Chat |
| `candidate_chat_skills` | `list[str]` | Default `[]` | Organizer-approved capability tags for Candidate Gemini Chat |
| `candidate_gemini_model` | `str` | Default `"gemini-2.5-flash"`, max 64 chars | Default Gemini model for Candidate Chat and Sandbox Gemini API |
| `ai_prompt_budget` | `int \| None` | `1 <= v <= 200` if set; `None` = unlimited | Max prompts allowed in `EVAL_MODE` |
| `ai_token_budget` | `int \| None` | `1000 <= v <= 500000` if set; `None` = unlimited | Max total tokens allowed in `EVAL_MODE` |
| `candidate_id` | `str \| None` | Optional, max 128 chars | External ATS/recruiter candidate identifier |
| `status` | `Literal["PROVISIONING", "ACTIVE", "SUBMITTED", "EVALUATING", "COMPLETED", "EXPIRED", "FAILED"]` | Default `"PROVISIONING"` | Session lifecycle state |
| `baseline_commit_sha` | `str \| None` | 40-char hex SHA | Commit SHA of `baseline-clean` |
| `incident_commit_sha` | `str \| None` | 40-char hex SHA | Commit SHA of `incident-active` |
| `created_at` | `datetime` | UTC ISO-8601 | Creation timestamp |
| `started_at` | `datetime \| None` | UTC ISO-8601 | Timestamp when `ACTIVE` begins |
| `expires_at` | `datetime \| None` | Computed from `started_at + time_limit_minutes` | Hard expiry timestamp |
| `submitted_at` | `datetime \| None` | UTC ISO-8601 | Timestamp of candidate submission |

### 4.2 `GroundTruthIncident` (Plane A Only — Never Exposed in `EVAL_MODE`)

| Field | Type | Validation | Description |
|---|---|---|---|
| `incident_id` | `str` (UUIDv4) | Required | Unique incident ID |
| `session_id` | `str` (UUIDv4) | Required | Parent session ID |
| `role_track` | `Literal["sde", "devops", "security", "qa"]` | Required | Track classification |
| `defect_count` | `int` | `1 <= v <= 2` | Number of injected defects |
| `defects` | `list[InjectedDefect]` | Min 1, max 2 items | Structured defect metadata (see below) |
| `root_cause_summary` | `str` | Min 30 chars | Authoritative technical explanation of the failure |
| `expected_diagnostic_sequence` | `list[str]` | Min 3 steps | Ordered optimal debugging path (Reproduce -> Isolate -> Hypothesize -> Verify) |
| `canonical_fix_summary` | `str` | Min 20 chars | Minimal, regression-safe fix description |
| `hidden_verification_commands` | `list[HiddenTestCommand]` | Min 1 command | Commands run in Plane A against candidate's patched repo |
| `socratic_hint_ladder` | `list[SocraticHintTier]` | Exactly 3 tiers (`level: 1..3`) | Progressive guidance tiers used by Socratic Coach in `PREP_MODE` |
| `incident_ticket` | `IncidentTicket` | Required | Candidate-visible PagerDuty/Jira/Customer ticket (copied to Plane B UI) |

**Nested Types:**
- `InjectedDefect`: `{ defect_id: str, category: str, affected_files: list[str], affected_symbols: list[str], symptom_description: str, why_not_syntax_error: str }`
- `HiddenTestCommand`: `{ test_id: str, description: str, command: list[str], timeout_seconds: int (5..120), weight: float (0..1), must_pass: bool }`
- `IncidentTicket`: `{ ticket_id: str, source: Literal["PAGERDUTY", "JIRA", "CUSTOMER_ESCALATION"], severity: Literal["SEV1", "SEV2", "SEV3"], title: str, reported_at: datetime, environment: str, observed_symptoms: list[str], reproduction_clues: list[str], acceptance_criteria: list[str] }`

### 4.3 `TrajectoryEvent`

| Field | Type | Validation | Description |
|---|---|---|---|
| `event_id` | `str` (UUIDv4) | Auto-generated | Unique event ID (cited by Judges) |
| `session_id` | `str` (UUIDv4) | Required | Parent session ID |
| `seq` | `int` | Monotonic `>= 1` per session | Strict chronological ordering |
| `timestamp` | `datetime` | UTC ISO-8601 | Event capture time |
| `event_type` | `Literal["FILE_READ", "FILE_EDIT", "TERMINAL_CMD", "TEST_RUN", "AI_PROMPT", "AI_DIFF_APPLIED", "HYPOTHESIS_SUBMITTED"]` | Required | Discriminator for `payload` |
| `actor` | `Literal["CANDIDATE", "EMBEDDED_HARNESS", "CUSTOM_AGENT_SCRIPT", "SYSTEM"]` | Required | Who initiated the action |
| `payload` | `dict[str, Any]` (discriminated union) | Strict schema per `event_type` | Structured event details (see below) |

**Payload Schemas by `event_type`:**
- `FILE_READ`: `{ path: str, start_line: int | None, end_line: int | None, duration_ms: int | None }`
- `FILE_EDIT`: `{ path: str, lines_added: int, lines_removed: int, unified_diff: str (max 32KB), edit_source: Literal["MANUAL", "AI_APPLIED", "TERMINAL_SCRIPT"] }`
- `TERMINAL_CMD`: `{ command: str, cwd: str, exit_code: int | None, stdout_excerpt: str (max 4KB), stderr_excerpt: str (max 4KB), duration_ms: int, detected_custom_agent: bool }`
- `TEST_RUN`: `{ command: str, framework: str, passed: int, failed: int, errors: int, exit_code: int, duration_ms: int }`
- `AI_PROMPT`: `{ prompt_id: str, prompt_text: str, referenced_files: list[str], referenced_logs: bool, states_hypothesis: bool, tokens_in: int, tokens_out: int, tool_calls: list[str] }`
- `AI_DIFF_APPLIED`: `{ prompt_id: str, files_modified: list[str], lines_added: int, lines_removed: int, reviewed_before_apply: bool, unified_diff: str }`
- `HYPOTHESIS_SUBMITTED`: `{ hypothesis_text: str, suspected_files: list[str], supporting_evidence: list[str] }`

### 4.4 `JuryVerdict` & `JudgeDeliberation`

**`EvidenceCitation`:**
- `event_id: str` (must reference a real `TrajectoryEvent.event_id` or `"HIDDEN_SUITE"`)
- `timestamp: datetime | None`
- `quote_or_artifact: str` (e.g., command run, prompt excerpt, diff hunk, or test failure)
- `assessment: Literal["POSITIVE", "NEUTRAL", "NEGATIVE"]`

**`JudgeDeliberation`:**

| Field | Type | Validation | Description |
|---|---|---|---|
| `judge_id` | `Literal["judge_root_cause", "judge_ai_collab", "judge_patch_quality"]` | Required | Judge identity |
| `judge_name` | `str` | Required | Human-readable judge title |
| `weight` | `float` | `0.35`, `0.30`, or `0.35` (sum = `1.0`) | Contribution to overall score |
| `score` | `float` | `0.0 <= v <= 100.0` | Normalized rubric score |
| `sub_scores` | `dict[str, float]` | Each `0.0..100.0` | Dimension breakdown (e.g., `reproduce_first`, `hypothesis_discipline`, `diff_minimalism`) |
| `passed_criteria` | `list[str]` | Non-empty if `score >= 70` | Met engineering criteria |
| `failed_criteria` | `list[str]` | List of unmet criteria | Gaps or anti-patterns detected |
| `evidence_citations` | `list[EvidenceCitation]` | Min 2 citations | Grounded citations into `TrajectoryEvent` / diffs / tests |
| `reasoning_trace` | `list[str]` | Min 3 ordered steps | Transparent step-by-step deliberation log |

**`JuryVerdict`:**

| Field | Type | Validation | Description |
|---|---|---|---|
| `verdict_id` | `str` (UUIDv4) | Auto-generated | Unique verdict ID |
| `session_id` | `str` (UUIDv4) | Required | Parent session ID |
| `mode` | `Literal["PREP_MODE", "EVAL_MODE"]` | Required | Controls returned coaching vs. scorecard fields |
| `overall_score` | `float` | Weighted sum of 3 judges (`0.0..100.0`) | Composite score |
| `passed` | `bool` | `overall_score >= 70.0` AND all `must_pass` hidden tests passed | Hard pass/fail outcome |
| `recommendation` | `Literal["STRONG_HIRE", "HIRE", "LEAN_HIRE", "NO_HIRE"]` | Required | Standardized hiring signal |
| `hidden_suite_results` | `list[HiddenTestResult]` | `{ test_id, passed, exit_code, output_excerpt, duration_ms, must_pass }` | Deterministic Plane A verification results |
| `deliberations` | `list[JudgeDeliberation]` | Exactly 3 items (one per judge) | Full panel deliberations |
| `synthesizer_summary` | `str` | Min 50 chars | Executive synthesis of strengths & risks |
| `synthesizer_reasoning_trace` | `list[str]` | Min 3 steps | How the synthesizer reconciled the 3 judges |
| `ai_collaboration_profile` | `Literal["HYPOTHESIS_DRIVEN", "COLLABORATIVE_VERIFIER", "PASSIVE_DELEGATOR", "SOLO_ENGINEER"]` | Required | Behavioral classification from Observer 2 & Judge 2 |
| `prep_debrief` | `PrepDebrief \| None` | Populated ONLY in `PREP_MODE`; strictly `None` in `EVAL_MODE` | Unlocks `GroundTruthIncident`, optimal path diff, and coaching plan |
| `code_diff_review` | `CodeDiffReview \| None` | `{ summary, strengths[], risks[], architectural_notes[], reviewed_by }` | Antigravity Code-Diff & Answer Review Agent assessment |
| `governance_audit` | `GovernanceAudit \| None` | `{ policy_compliant, eval_mode_enforced, secret_isolation_verified, total_events_traced, custom_agent_calls, flags[] }` | Enterprise governance & policy compliance audit |
| `evaluated_at` | `datetime` | UTC ISO-8601 | Completion timestamp |

---

## 5. Role Track Specifications & Starter Scenarios

All four fast-boot starter templates under `templates/` MUST boot cleanly and pass their baseline unit suite at `baseline-clean`, then fail behaviorally (with zero syntax errors) at `incident-active`.

### Track 1: Software Development Engineer (`templates/sde/`)
- **Codebase:** Async Order Fulfillment & Inventory Reservation Microservice (`FastAPI` + in-memory/SQLite ledger).
  - Files: `app/main.py`, `app/inventory.py`, `app/orders.py`, `app/cache.py`, `tests/test_orders.py`.
- **Injected Defect Patterns (1–2 non-syntax bugs):**
  1. *Concurrency / Check-Then-Act Race Condition:* `inventory.py` removes the `asyncio.Lock` around stock check + decrement across an `await asyncio.sleep(0)` I/O boundary, causing overselling under concurrent checkout requests.
  2. *Stale Cache Invalidation:* `cache.py` caches SKU availability using a key that omits the `warehouse_id` or fails to invalidate after an order cancellation, returning stale stock counts.
- **Incident Ticket (`PAGERDUTY` / `SEV1`):** *"Production flash-sale oversold SKU-4092 by 14 units; inventory API still reports `available: 5` after cancellations."*
- **`hidden_verification_suite/`:** Launches 25 concurrent `asyncio.gather` reservation calls against stock=5 (asserts exact 5 successes, 20 `409 Conflict`, final stock=0, no negative stock) + verifies cache invalidation after cancellation + existing baseline tests.

### Track 2: DevOps / SRE (`templates/devops/`)
- **Codebase:** Containerized Python Web API behind Nginx reverse proxy with Kubernetes deployment manifests and GitHub Actions CI pipeline.
  - Files: `Dockerfile`, `nginx/nginx.conf`, `k8s/deployment.yaml`, `k8s/service.yaml`, `app/server.py`, `.github/workflows/ci.yml`.
- **Injected Defect Patterns (1–2 non-syntax bugs):**
  1. *Kubernetes Selector & Readiness Probe Mismatch:* `k8s/service.yaml` selects `app: billing-api` while `k8s/deployment.yaml` labels pods `app: billing-service`, AND `readinessProbe.httpGet.port` targets `8081` while the container listens on `8080` (valid YAML, zero syntax errors, zero endpoints routed).
  2. *Nginx Proxy Timeout / Upstream Buffering Bug:* `nginx/nginx.conf` sets `proxy_read_timeout 1s;` on `/api/reports` (which takes ~2.5s) and drops the `X-Forwarded-For` header.
- **Incident Ticket (`PAGERDUTY` / `SEV1`):** *"After v2.4 rollout, `billing-svc` returns 503 Service Unavailable in cluster and `/api/reports` hits 504 Gateway Timeout under normal load."*
- **`hidden_verification_suite/`:** Parses YAML/Nginx configs semantically, asserts K8s `Service.spec.selector` is a strict subset of `Deployment.spec.template.metadata.labels`, verifies `readinessProbe.port == containerPort == Service.targetPort`, validates `Dockerfile` non-root + `PORT` binding, and asserts `proxy_read_timeout >= 30s` with `nginx -t` passing.

### Track 3: Application Security (`templates/security/`)
- **Codebase:** Multi-tenant Document Vault API (`FastAPI` + JWT auth + document export helper).
  - Files: `vault/main.py`, `vault/auth.py`, `vault/documents.py`, `vault/exporter.py`, `tests/test_vault.py`.
- **Injected Defect Patterns (1–2 non-syntax bugs):**
  1. *Insecure Direct Object Reference (IDOR):* `GET /documents/{doc_id}` in `vault/documents.py` authenticates the JWT user but fetches the document solely by `doc_id` without asserting `doc.tenant_id == current_user.tenant_id`.
  2. *Flawed JWT Verification (`verify_exp=False` / `alg: none` acceptance):* `vault/auth.py` decodes tokens with `options={"verify_exp": False}` or permits unverified algorithm fallback, allowing expired tokens to access protected endpoints.
- **Incident Ticket (`CUSTOMER_ESCALATION` / `SEV1`):** *"Enterprise customer Acme Corp reported seeing another organization's invoice metadata when requesting `/documents/1042`, and a revoked/expired integration token continued working past expiry."*
- **`hidden_verification_suite/`:** Sends cross-tenant `GET /documents/{other_tenant_doc}` (asserts `403`/`404`, never `200`), sends expired JWT and `alg: none` JWT (asserts `401 Unauthorized`), and confirms legitimate same-tenant requests with valid JWT still succeed (`200 OK`).

### Track 4: QA / SDET (`templates/qa/`)
- **Codebase:** Async Payment Webhook Processor with an existing Pytest suite that passes superficially but hides real production bugs.
  - Files: `payments/processor.py`, `payments/idempotency.py`, `tests/conftest.py`, `tests/test_webhooks.py`.
- **Injected Defect Patterns (1–2 non-syntax bugs):**
  1. *Over-Mocking Masking Production Bug:* `tests/test_webhooks.py` mocks `idempotency.is_duplicate` to always return `False`, hiding a real duplicate-charge bug where duplicate webhook event IDs are processed twice, AND uses a shared module-level mutable fixture causing order-dependent flakiness.
  2. *Missing Boundary & Async Race Coverage:* Missing tests for zero/negative refund amounts and concurrent duplicate webhook delivery.
- **Incident Ticket (`JIRA` / `SEV2`):** *"CI is green, yet duplicate Stripe webhooks double-charged 38 customers overnight and `pytest --randomly` fails intermittently."*
- **`hidden_verification_suite/`:** Runs the candidate's updated test suite against (a) the fixed `processor.py` (must pass deterministically across 3 randomized runs), and (b) a hidden mutant/broken `processor.py` where duplicate-charge and negative-amount bugs are active (candidate's tests MUST catch and fail on the mutants, proving real coverage rather than mocked-away tests).

### Track 5: MLOps (`templates/mlops/`)
- **Codebase:** ML Feature Pipeline & Model Inference Service with feature normalization and model registry caching.
- **Injected Defect Patterns (non-syntax):** Training-serving feature scaling skew + stale model artifact cache serving outdated model weights after registry promotion.
- **`hidden_verification_suite/`:** Verifies consistent feature scaling statistics between training/serving paths and verifies model cache invalidation on new model version activation.

### Track 6: AIOps (`templates/aiops/`)
- **Codebase:** Alert Correlation & Incident Triage Pipeline with time-window deduplication and anomaly threshold drift detection.
- **Injected Defect Patterns (non-syntax):** Deduplication window miscalculation dropping distinct incidents or creating alert storms + stale baseline threshold drift calculation.
- **`hidden_verification_suite/`:** Validates correlation grouping accuracy, deduplication window boundaries, and dynamic threshold drift alerting.

### Track 7: Greenfield / New Project (`templates/greenfield/` & `EMPTY_PROJECT`)
- **Codebase:** Minimal clean project scaffold (`README.md` + starter package) or `EMPTY_PROJECT` workspace (`README.md` + `.gitignore`) for build-from-scratch engineering & agentic-workflow assessments.
- **`hidden_verification_suite/`:** Verifies that the candidate implements the required module contracts, folder structure, and automated tests cleanly without syntax errors.

---

## 6. API Endpoint Contract Table & `EVAL_MODE` 403 Enforcement Matrix

All REST endpoints are prefixed with `/api/v1` (except `/health` and `/ws/*`).

| Method & Path | Plane | Request / Query | Response (`200`/`201`) | `PREP_MODE` | `EVAL_MODE` |
|---|---|---|---|---|---|
| `GET /health` | System | — | `{ status: "ok", app, version, persistence_backend, antigravity_sdk_live, adk_topology }` | Allowed | Allowed |
| `GET /ready` | System | — | `{ status: "ready", app, version, environment, persistence_backend, planes_isolated }` | Allowed | Allowed |
| `POST /api/v1/sessions` | A -> B | `SessionCreateRequest` (track, mode, repo source, limits, chat governance) | `201`: `{ session: SessionConfig, incident_ticket: IncidentTicket }` | Allowed | Allowed |
| `GET /api/v1/sessions/{id}` | A/B | — | `{ session: SessionConfig, incident_ticket, remaining_seconds, budget_usage }` | Allowed | Allowed |
| `GET /api/v1/sessions/{id}/files` | B | — | `{ tree: FileNode[] }` (Plane B jailed) | Allowed | Allowed |
| `GET /api/v1/sessions/{id}/files/content` | B | `?path=relative/file` | `{ path, content, sha256 }` (emits `FILE_READ`) | Allowed | Allowed |
| `PUT /api/v1/sessions/{id}/files/content` | B | `{ path, content }` | `{ path, lines_added, lines_removed }` (emits `FILE_EDIT`) | Allowed | Allowed |
| `POST /api/v1/sessions/{id}/files/folder` | B | `{ path }` | `201`: `{ path, created: true }` (Plane B jailed; 403 on escape/`.git`) | Allowed | Allowed |
| `DELETE /api/v1/sessions/{id}/files/content` | B | `?path=relative/path` | `{ path, deleted: true }` (Plane B jailed; emits `FILE_EDIT`) | Allowed | Allowed |
| `GET /api/v1/sessions/{id}/diff` | B | — | `{ unified_diff, files_changed[] }` (vs `incident-active`) | Allowed | Allowed |
| `POST /api/v1/sessions/{id}/hypothesis` | B -> A | `{ hypothesis_text, suspected_files[], supporting_evidence[] }` | `{ event_id, recorded_at }` (emits `HYPOTHESIS_SUBMITTED`) | Allowed | Allowed |
| `POST /api/v1/sessions/{id}/harness/prompt` | B -> A | `{ prompt_text, mode, referenced_files[] }` | `{ prompt_id, response_markdown, proposed_diffs[], tokens_in, tokens_out }` (enforces Organizer `candidate_chat_instructions`/`skills`/`model`; `mode="agent"` returns `403` when `allow_direct_coding_agent=False`; 429 on budget exhaustion) | Allowed | Allowed (Budgeted / Chat-Governed) |
| `POST /api/v1/sessions/{id}/harness/apply-diff` | B -> A | `{ prompt_id, reviewed_before_apply: bool }` | `{ applied_files[], event_id }` (emits `AI_DIFF_APPLIED`) | Allowed | Allowed |
| `GET /api/v1/sessions/{id}/sandbox/info` | B -> A | — | Non-secret Sandbox Gemini API metadata (`enabled`, `endpoint_url`, `env_var_name`, `allowed_model`, remaining prompt/token budgets) | Allowed | Allowed |
| `POST /api/v1/sessions/{id}/sandbox/gemini` | B -> A | `{ prompt?, messages[], system_instruction?, model?, temperature? }` | `{ model, live, text, tokens_in, tokens_out, remaining_prompts, remaining_tokens }` (`403` if disabled, `429` if prompt/token budget exhausted; emits `AI_PROMPT` with `actor="CUSTOM_AGENT_SCRIPT"`) | Allowed | Allowed (Budgeted) |
| `POST /api/v1/sessions/{id}/submit` | A | `{ final_notes?: str }` | `202`: `{ status: "EVALUATING", session_id }` (triggers Hidden Runner + ADK 3-Judge Jury) | Allowed | Allowed |
| `GET /api/v1/sessions/{id}/verdict` | A | — | `JuryVerdict` (`prep_debrief` populated ONLY in `PREP_MODE`, `null` in `EVAL_MODE`) | Allowed | Allowed (No `prep_debrief`) |
| `GET /api/v1/sessions/{id}/scorecard` | A | `?format=json` | Auditable Hiring Scorecard JSON (deliberations, citations, `reasoning_trace`) | Allowed | Allowed |
| **`POST /api/v1/sessions/{id}/coach/hint`** | **A** | `{ level?: 1\|2\|3, question?: str }` | `{ hint_level, socratic_guidance, guiding_questions[] }` | **Allowed** | **`403 Forbidden`** |
| **`GET /api/v1/sessions/{id}/coach/observer-log`** | **A** | `?since_seq=0` | `{ events[], observer_feedback[] }` | **Allowed** | **`403 Forbidden`** |
| **`GET /api/v1/sessions/{id}/ground-truth`** | **A** | — | `GroundTruthIncident` (unlocked post-submission in `PREP_MODE`) | **Allowed (post-submit)** | **`403 Forbidden`** |
| `WS /ws/terminal/{id}` | B | Frames: `{ type: "input"\|"resize"\|"ping", data, cols, rows }` | Frames: `{ type: "output"\|"replay"\|"pong"\|"error", data }` | Allowed | Allowed |

### `EVAL_MODE` Middleware Contract (`backend/app/middleware/mode_guard.py`)
- Any request matching `/api/v1/sessions/{id}/coach/*` or `/api/v1/sessions/{id}/ground-truth` resolves the session's immutable `mode` from Plane A persistence **before** the route handler executes.
- If `session.mode == "EVAL_MODE"`, the middleware immediately aborts with:
  ```json
  {
    "error": "EVAL_MODE_RESTRICTED",
    "message": "Hints, Socratic coaching, live observer logs, and ground-truth endpoints are strictly disabled in EVAL_MODE.",
    "status_code": 403
  }
  ```
- Additionally, `POST /api/v1/sessions/{id}/harness/prompt` rejects requests with `429 Too Many Requests` once `ai_prompt_budget` or `ai_token_budget` is exhausted, and all mutating Plane B endpoints reject requests with `410 Gone` once `now > expires_at`.

---

## 7. Google Cloud Run Deployment Blueprint

### 7.1 Container & `PORT` Strategy
- **Backend Container (`deploy/Dockerfile.backend`):**
  - Multi-stage `python:3.11-slim` build installing optional production extras (`adk,gcp`) cleanly in a virtualenv, plus `git`, `tmux`, `procps`, and `curl`.
  - Copies `backend/` and all 7 starter role templates under `templates/` (`sde`, `devops`, `security`, `qa`, `mlops`, `aiops`, `greenfield`).
  - Runs as non-root `USER control` with `0700` permissions on `/var/bugforge/control/` and isolated `/var/bugforge/workspaces/`.
  - Exposes `/health` (liveness) and `/ready` (readiness) probes, plus HTTP security headers middleware (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`).
  - Resolves `$BUGFORGE_GEMINI_ENDPOINT` dynamically via `settings.public_api_base_url` (`BUGFORGE_INTERNAL_API_URL` or `http://127.0.0.1:${PORT}`), ensuring identical behavior on local dev (`PORT=8081`) and Cloud Run (`PORT=8080`).
- **Frontend Container (`deploy/Dockerfile.frontend`):**
  - Multi-stage `node:20-alpine` build -> `nginx:1.27-alpine` listening on `${PORT:-8080}` (via `envsubst` on startup) serving the SPA and proxying `/api/`, `/health`, `/ready`, and `/ws/` to the backend service URL.
- **Knative Service Manifest (`deploy/service.yaml`):**
  - Declarative Cloud Run manifest with `run.googleapis.com/sessionAffinity: "true"`, `timeoutSeconds: 3600`, `startupProbe` (`/health`), `livenessProbe` (`/ready`), and Secret Manager bindings for Plane A API keys.

### 7.2 Cloud Run Deployment Flags (`deploy/cloudrun-deploy.sh`)
```bash
gcloud run deploy bugforge-backend \
  --image="gcr.io/${PROJECT_ID}/bugforge-backend:latest" \
  --region="${REGION}" \
  --port=8080 \
  --cpu=2 \
  --memory=4Gi \
  --timeout=3600 \
  --session-affinity \
  --concurrency=20 \
  --min-instances=1 \
  --max-instances=20 \
  --set-env-vars="PERSISTENCE_BACKEND=gcp,PLANE_A_ROOT=/var/bugforge/control,PLANE_B_ROOT=/var/bugforge/workspaces" \
  --set-secrets="GEMINI_API_KEY=bugforge-gemini-api-key:latest,ANTIGRAVITY_API_KEY=bugforge-antigravity-key:latest" \
  --no-allow-unauthenticated
```
- **`--session-affinity`** ensures WebSocket reconnects from `xterm.js` land on the same Cloud Run instance holding the active `tmux` PTY session.
- **`--timeout=3600`** allows 60-minute continuous WebSocket terminal sessions without premature proxy drops.
- **`--set-secrets`** mounts API keys from Google Secret Manager exclusively into the Plane A FastAPI process; `pty_manager.py` constructs a strict allowlist `env` dict (`PATH`, `HOME`, `TERM`, `LANG`, `TMUX_TMPDIR`) when spawning candidate PTYs so zero Plane A secrets ever enter Plane B.

### 7.3 Local-to-Cloud Parity Matrix

| Capability | Local Development (`PERSISTENCE_BACKEND=local`) | Google Cloud Run (`PERSISTENCE_BACKEND=gcp`) |
|---|---|---|
| Session & Trajectory DB | SQLite (`aiosqlite`) at `./data/bugforge.db` | Cloud Firestore / Cloud SQL (PostgreSQL) |
| Diffs, Verdicts & Ground Truth | Local filesystem (`./data/control/`) | Google Cloud Storage (`gs://bugforge-artifacts-{env}/`) |
| Terminal Persistence | Local PTY + `tmux` | Cloud Run `--session-affinity` + `tmux` + client replay |
| Secrets | `.env` (gitignored, scrubbed from PTY) | Google Secret Manager (scrubbed from PTY) |
| Container Port | `PORT=8080` (`docker-compose.yml`) | `PORT=8080` (Cloud Run managed) |

---

## 8. Two-Portal Product Architecture (Organizer Console vs. Candidate Workspace)

To serve **Companies, Universities, and Colleges** cleanly while keeping future Learner/Practice mode (`PREP_MODE`) pluggable:

1. **Organizer Console (`/organizer` — Plane A Authorized View):**
   - **Assessments (`AssessmentConfig`):** Organizers create reusable evaluation campaigns specifying:
     - `title`, `organization_name`, `role_track` (`sde | devops | security | qa | mlops | aiops | greenfield`),
     - `task_type` (`BUG_FIX | FEATURE_IMPROVEMENT | ARCHITECTURE_DESIGN | NEW_PROJECT | PIPELINE_FLOW_BUG`),
     - `repo_source_type` (`TEMPLATE | GITHUB_URL | LOCAL_DIR | EMPTY_PROJECT`) and `repo_source_ref`,
     - `time_limit_minutes`, `ai_prompt_budget`, `custom_instructions`,
     - **Organizer AI Governance Controls:** `candidate_chat_instructions`, `candidate_chat_skills`, `candidate_gemini_model`, `allow_direct_coding_agent` (default `False`), and `sandbox_gemini_api_enabled` (default `True`).
   - Generates a unique **`invite_code`** (e.g., `BF-8A4K2Q`) for candidates/students.
   - **Full Candidate Trace & Review Report (`GET /api/v1/organizer/sessions/{id}/report` & `/report/export`):**
     - Returns `SessionConfig`, `JuryVerdict`, `code_diff_review` (Antigravity Code-Diff Agent), `governance_audit`, `organizer_chat_policy`, **Human vs. AI Authorship Breakdown** (`manual_lines_changed`, `ai_lines_changed`, `human_authorship_ratio`), **Complete Chronological Action Timeline** (`TrajectoryEvent[]`), final unified `git diff`, and `GroundTruthIncident` comparison, plus downloadable JSON governance export.
2. **Candidate Workspace (`/candidate` — Plane B Distraction-Free View):**
   - Joins an Assessment via `invite_code` + `candidate_name` / `candidate_email` (`POST /api/v1/organizer/assessments/{invite_code}/join`), creating an `EVAL_MODE` session with all hints & ground truth strictly locked (`HTTP 403 Forbidden`).
   - Full modern engineer capabilities: Monaco Editor + Diff Viewer + Folder/File CRUD, real interactive terminal, Organizer-governed **Gemini Chat Assistant** (with direct coding agent disabled by default via HTTP 403), optional candidate-scoped Sandbox Gemini API (`$BUGFORGE_GEMINI_ENDPOINT`) for custom agentic workflows, and hypothesis/architecture notes.
   - On submission, displays a clean **"Assessment Submitted"** confirmation without exposing scores, rubric traces, or ground truth to the candidate.

### Additional Organizer API Routes

| Method & Path | Purpose |
|---|---|
| `POST /api/v1/organizer/assessments` | Create a new reusable assessment & generate `invite_code` (supports all 7 tracks, `EMPTY_PROJECT`, and AI Chat governance) |
| `GET /api/v1/organizer/assessments` | List all assessments with candidate counts & pass stats |
| `POST /api/v1/organizer/assessments/{invite_code}/join` | Candidate joins an assessment -> provisions isolated Plane B session (`EVAL_MODE`) inheriting Organizer AI governance policy |
| `GET /api/v1/organizer/submissions` | List all candidate attempts with status, track, score, and recommendation |
| `GET /api/v1/organizer/sessions/{session_id}/report` | Full Organizer Review Report: Jury verdict, `code_diff_review`, `governance_audit`, `organizer_chat_policy`, authorship metrics, chronological trace, final diff, and ground truth |
| `GET /api/v1/organizer/sessions/{session_id}/report/export` | Downloadable JSON governance report (`Content-Disposition: attachment`) |

---

## 9. Phase 2+ Implementation Roadmap (Post-Approval)

Once this specification is approved, execution proceeds in order across the 5 personas:
1. **Phase 2 (`architect-platform` + `build-chaos-harness`):** Pydantic v2 schemas, 4 starter templates (`sde`, `devops`, `security`, `qa`), sanitized repo ingestion, Antigravity Chaos Agent, and hidden verification suites.
2. **Phase 3 (`build-jury-engine`):** Persistence layer (SQLite/JSON + GCP adapter), Telemetry collector, Google ADK Observers 1 & 2, Socratic Coach (`PREP_MODE`), and 3-Judge Parallel Jury + Synthesizer.
3. **Phase 4 (`build-ide-ui`):** FastAPI routers, `EVAL_MODE` 403 middleware, PTY + `tmux` WebSocket bridge, React/TypeScript dark-mode IDE (Monaco, `xterm.js`, Incident Ticket, Embedded AI Harness, Verdict/Scorecard UI).
4. **Phase 5 (`audit-and-ship`):** Two-Plane isolation & escape tests, `EVAL_MODE` 403 audit, SSRF/injection fuzzing, end-to-end integration tests, Dockerfiles, and Cloud Run deployment scripts.
