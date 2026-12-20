# CodeFlight — AI-Era Engineering Evaluation Platform

[![Google Cloud Run](https://img.shields.io/badge/Deploy-Google%20Cloud%20Run-4285F4?logo=googlecloud&logoColor=white)](https://codeflight-722096269523.asia-south1.run.app)
[![Gemini 4 Live](https://img.shields.io/badge/Live%20Voice-Gemini%204%20Live-8E75B2?logo=googlegemini&logoColor=white)](#multi-agent-architecture)
[![Google ADK](https://img.shields.io/badge/Multi--Agent%20Jury-Google%20ADK-34A853)](#multi-agent-architecture)
[![Google Antigravity](https://img.shields.io/badge/Authoring%20Agent-Google%20Antigravity-0F172A)](#multi-agent-architecture)
[![Python 3.11+](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.11-009688?logo=fastapi&logoColor=white)](backend/pyproject.toml)
[![React + TypeScript](https://img.shields.io/badge/Frontend-React%20%7C%20TypeScript%20%7C%20Monaco-3178C6?logo=typescript&logoColor=white)](frontend/package.json)

> **Don't test syntax memorization. Evaluate real engineering with AI.**

**CodeFlight** is an enterprise-grade, Two-Plane **AI-assisted engineering evaluation platform** built for **technology hiring teams** and **universities**. Instead of static algorithm trivia that breaks in the age of LLMs, CodeFlight places candidates and students inside **real codebases**, an isolated cloud Monaco IDE & POSIX terminal, governed AI tooling, and a **real-time Gemini 4 Live Voice Proctor & Technical Viva** — then produces transparent, evidence-backed scorecards using a **Multi-Agent Evaluation Jury built on Google ADK and Gemini models**.

- **Live Deployment (Google Cloud Run):** https://codeflight-722096269523.asia-south1.run.app
- **System Specification:** [docs/SPEC.md](docs/SPEC.md)
- **Cloud Run Deployment Guide:** [docs/CLOUD_RUN_DEPLOYMENT.md](docs/CLOUD_RUN_DEPLOYMENT.md)
- **Pitch Deck:** [docs/CodeFlight_Google_Pitch_Deck.pdf](docs/CodeFlight_Google_Pitch_Deck.pdf)

---

## Why CodeFlight? (USP vs. Legacy Platforms)

Legacy coding platforms were designed before generative AI existed. Candidates either face artificial puzzles nobody writes at work, or copy-paste LLM output they cannot explain.

| Dimension | Traditional Platforms (LeetCode / HackerRank / Take-Homes) | CodeFlight |
|---|---|---|
| **Scenario Authoring** | Fixed bank of synthetic puzzles | **Google Antigravity Workspace Agent** builds new greenfield projects from scratch, authors custom problems, imports any GitHub repo/folder, or injects realistic runtime defects with hidden test suites |
| **AI-Era Realism** | Bans AI tools (unrealistic & easily bypassed) | **Governed AI collaboration** with organizer-set prompt/token budgets, isolated proxy API keys, and dedicated Prompt-Fluency evaluation |
| **Integrity & Oral Proof** | Answers leak online; pasted code goes unverified | Unique repo scenarios + **real-time Gemini 4 Live Technical Voice Viva** probing the candidate's own `git diff` aloud |
| **Sandbox Security** | Flat test runners risk leaking hidden tests or keys | **Strict Two-Plane Isolation** (Plane A Control vs. POSIX-jailed Plane B IDE) keeps Ground Truth, hidden suites, and platform API keys unreachable |
| **Evaluation Depth** | Opaque unit-test pass percentage | **3-Agent Evaluation Jury + Synthesizer (Google ADK & Gemini)** scoring hidden tests, diagnostic process, diff quality, AI discipline, and playable `.wav` oral defense |
| **Exam Experience** | Cold static form with abrupt timers | **Real-Time Live Exam Proctor** (Gemini 4 Live native audio) welcomes candidates, explains rules/expectations (zero spoilers), and resumes mid-session without losing context |

---

## Built for Industries & Universities

| Tech Industries & Hiring Teams | Universities, Colleges & Bootcamps |
|---|---|
| Evaluate real production skills across **SDE, Full-Stack, DevOps/SRE, Security, Data Engineering, QA & MLOps** | Restore academic integrity by verifying students genuinely understand the code they submit — at classroom scale |
| Import your own GitHub repository or scaffold realistic microservices & incidents in minutes via **Organizer Studio** | Pre-installed polyglot runtimes (**Python, C, C++, Java, Go, Node.js, SQLite**) for **CS Foundations, DSA, OS, DBMS/SQL, and Capstones** |
| Measure **AI Engineering Fluency** (prompt scoping, diff critique, test verification vs. blind copy-pasting) | **Automated Live Oral Voice Viva** inspects each student's actual diff and records playable `.wav` audio + transcripts |
| Deliver committee-ready **Hire / No-Hire Scorecards** under fail-closed `EVAL_MODE` | Run **`PREP_MODE`** (Socratic coaching) for practice labs and locked-down **`EVAL_MODE`** for graded midterms & finals |

---

## Two-Plane Architecture

CodeFlight enforces a strict security boundary between **Plane A** (authoring, ground truth, hidden tests, telemetry, live voice agents, and the evaluation jury) and **Plane B** (the candidate's isolated POSIX workspace, browser IDE, and terminal).

```mermaid
flowchart LR
    subgraph ORG["Organizer Console (Plane A)"]
        O1["Workspace Studio + Antigravity Agent"]
        O2["Agent Studio (Models, Rubrics, SKILL.md)"]
        O3["Hiring / Academic Scorecard & Audio Playback"]
    end

    subgraph PA["Plane A — Control, Voice & Evaluation Plane (FastAPI on Cloud Run)"]
        A1["GroundTruthIncident.json & Hidden Verification Suite"]
        A2["Gemini 4 Live Proctor & Technical Viva Bridge (WebSocket)"]
        A3["Continuous Observers (Terminal, Diff, AI Fluency, Screen)"]
        A4["3-Agent Evaluation Jury + Synthesizer (Google ADK & Gemini)"]
        A5[("Firestore + GCS / Local SQLite")]
    end

    subgraph PB["Plane B — Isolated Candidate Workspace Plane"]
        B1["Browser IDE (Monaco Editor, File Tree, Git Diff)"]
        B2["POSIX-Jailed PTY + Per-Session tmux Terminal (UID 1001)"]
        B3["Governed AI Assistant & Scoped Proxy Token (bf_cand_*)"]
        B4["Movable Live Voice Host Orb & Live Voice Viva Panel"]
    end

    O1 --> A1
    O2 --> A4
    A4 --> O3
    A1 --- A4
    A2 <-->|"16kHz / 24kHz PCM Native Audio"| B4
    B1 & B2 & B3 -->|"Read-only Telemetry & Git Diffs"| A3
    A3 --> A4
    A4 <--> A5
```

---

## Multi-Agent Architecture

All evaluation, authoring, observation, and voice interaction is orchestrated by specialized Plane A agents — customizable in **Organizer Agent Studio** (model selection, system instructions, `SKILL.md` rubrics, and weights):

| Agent / Team | Powered By | Role |
|---|---|---|
| **Workspace & Authoring Agent** | **Google Antigravity** + Gemini 4 Neon / 3.8 Flash | Builds greenfield projects from scratch, authors custom problems, inspects repos, injects non-trivial behavioral defects, and synthesizes hidden verification suites |
| **Live Exam Proctor (`voice_briefing_host`)** | **Gemini 4 Live** (WebSocket 24kHz native audio) | Greets candidates, walks through problem & instructions, clarifies rules/expectations (strictly zero Ground Truth access or spoilers), remembers session context on resume |
| **Live Technical Viva Interviewer (`voice_interviewer`)** | **Gemini 4 Live** (WebSocket native audio + tool calls) | Conducts code-grounded oral defense against the candidate's real `git diff`, syncs written questions live, captures 16kHz RIFF `.wav` audio + verbatim transcripts, and grades comprehension |
| **Continuous Plane A Observers** | **Google ADK** | Tracks terminal commands (`observer_execution`), AI prompt verification discipline (`observer_ai_collab`), and consented IDE focus (`observer_screen`) |
| **3-Agent Evaluation Jury + Synthesizer** | **Google ADK** (`ParallelAgent` + `SequentialAgent`) & Gemini | Runs **Root-Cause/Diagnostic**, **Code Quality & Diff Review**, and **AI-Collaboration Fluency** agents in parallel, then synthesizes a calibrated weighted scorecard |
| **Socratic Coach (`PREP_MODE` only)** | **Google ADK** | Provides progressive non-spoiler guidance for practice labs; strictly locked with **`HTTP 403 Forbidden`** in `EVAL_MODE` |

---

## What CodeFlight Records & How Scoring Works

### 1. Session Evidence Recorded
1. **Terminal & Execution Timeline** — every shell command, build, and test invocation inside the candidate's isolated terminal.
2. **Baseline-to-Final Git Diffs** — clean `baseline-clean` / `incident-active` git commits and line-by-line final unified diffs across all modified files.
3. **AI Collaboration & Prompt Telemetry** — every prompt, token/prompt budget usage, sandboxed proxy call, and patch review discipline.
4. **Consented Visual Context** — continuous Plane A screen focus signals when enabled by the organizer.
5. **Recorded Live Voice Viva Audio** — playable `.wav` recordings and verbatim transcripts per question & follow-up.
6. **Hidden Plane A Verification Suite** — deterministic execution of unseen edge-case tests on submission.

### 2. Configurable Weighted Scoring Criteria
Organizers configure custom rubric weights and thresholds per assessment:
- **Hidden Verification Suite (Deterministic Tests)** — objective pass/fail verification on unseen tests.
- **Root-Cause & Systems Diagnosis Agent** — investigative sequence, hypothesis testing, and systems comprehension.
- **Code Quality & Git Diff Review Agent** — cleanliness, edge-case safety, maintainability, and regression risk.
- **AI-Collaboration & Prompt Fluency Agent** — responsible, verified AI engineering vs. blind copy-pasting.
- **Oral Voice Viva Comprehension** — genuine code ownership, trade-off depth, and clarity under live follow-ups.
- **Synthesizer Verdict** — weighted composite score, confidence band, Hire/Academic recommendation, and full reasoning trace.

---

## Security & Governance Invariants

- **Strict Two-Plane Isolation:** `GroundTruthIncident.json`, `hidden_verification_suite/`, platform `GEMINI_API_KEY`, and control-plane credentials live strictly under `PLANE_A_ROOT` and are scrubbed from every candidate PTY/subprocess environment.
- **POSIX Sandbox Privilege Drop:** Candidate PTY shells and test runs execute under an unprivileged `sandbox` UID (`1001`) with per-session isolated `tmux` sockets (`-L <session> -f /dev/null`) and strict workspace path-jailing (blocking `..`, `.git` traversal, and escaping symlinks).
- **Scoped Plane B Proxy Tokens:** Candidates never see raw organizer/platform Gemini keys; optional sandbox API access uses per-session opaque proxy tokens (`bf_cand_*`) enforced fail-closed at `/api/v1/sessions/{id}/sandbox/gemini`.
- **Fail-Closed `EVAL_MODE`:** Dedicated FastAPI middleware (`EvalModeGuardMiddleware`) rejects `/coach/*` and `/ground-truth` with **`HTTP 403 Forbidden`** in `EVAL_MODE`.
- **Safe Repo Ingestion:** External repository URLs enforce strict HTTPS GitHub allowlisting (no shell metacharacters, no `file://`, no SSRF targets) and execute `git clone` with `shell=False`.

---

## Evaluator Quick-Test Guide (2 Minutes on Live Cloud Run)

Try the full live workflow on **https://codeflight-722096269523.asia-south1.run.app**:

1. **Open Organizer Console** from the Home Page.
2. **Create or Open an Assessment** (choose any track template, upload a folder, clone a GitHub repo, or start a blank workspace and ask the **Antigravity Studio Agent** to build a custom project or inject a challenge).
3. **Click `Preview as Candidate`** — it opens cleanly in a **new browser tab** so your Organizer Console stays open for side-by-side evaluation.
4. **Experience the Candidate IDE**:
   - Allow microphone access to speak live with the **movable bottom-center CodeFlight Voice Host** (interrupt anytime by speaking, or close and reopen from the top-right **Voice Host** button to resume in context).
   - Inspect files in Monaco Editor, run tests in the isolated terminal, use the governed AI Assistant, and switch to the **Voice Viva** tab for the **real-time Gemini 4 Live oral code defense**.
5. **Click `Submit Assessment`**, then switch back to your **Organizer Console tab** to inspect the complete **Multi-Agent Scorecard**, full git diff review, hidden test outcomes, terminal/AI telemetry, and playable `.wav` Voice Viva recordings.

---

## Supported Languages & Tracks

- **14+ Languages** (with **Python, TypeScript/JavaScript/Node.js, Java, Go, C, C++, SQL/SQLite, Kotlin/JVM, and DevOps/IaC** pre-installed in the Cloud Run runtime image).
- **15 Role & Academic Tracks:** `sde`, `frontend`, `fullstack`, `data_engineering`, `devops`, `security`, `qa`, `mlops`, `aiops`, `greenfield`, `cs_foundations`, `dsa_algorithms`, `systems_os`, `dbms_sql`, `software_capstone`.

---

## Repository Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── adk/                # Google ADK Observers, Socratic Coach, 3-Agent Jury & Resilient GenAI Client
│   │   ├── api/                # FastAPI REST routers + WebSockets (terminal, Gemini Live Host & Viva)
│   │   ├── chaos/              # Antigravity Harness, defect injector & hidden verifier
│   │   ├── ingestion/          # Safe repo loader (templates, GitHub URLs, uploads, blank) & git ops
│   │   ├── middleware/         # Fail-closed EVAL_MODE 403 guard & workspace path jail
│   │   ├── multimodal/         # Screen Observer, Voice Briefing Host & Voice Viva Grader
│   │   ├── organizer_agent/    # Universal Antigravity Organizer Workspace Coding Agent
│   │   ├── persistence/        # Dual-backend repositories (Local SQLite + GCP Firestore/GCS)
│   │   ├── schemas/            # Strict Pydantic v2 contracts
│   │   └── terminal/           # PTY + tmux resilient bridge & POSIX sandbox privilege drop
│   └── pyproject.toml
├── frontend/
│   └── src/
│       ├── components/         # PortalLanding, Organizer Studio/Agent Studio/Scorecard, Candidate IDE & Live Voice
│       ├── types/              # Matching TypeScript + Zod contracts
│       └── utils/              # Real-time 16kHz/24kHz PCM Web Audio engine & speech utilities
├── templates/                  # Built-in role starter repositories (sde, devops, security, qa, mlops, aiops, greenfield)
├── deploy/                     # Cloud Run Dockerfiles, Cloud Build configs & deploy scripts
├── docs/                       # SPEC.md, CLOUD_RUN_DEPLOYMENT.md & Pitch Deck PDF
├── tests/                      # 24 unit, integration, and security/isolation test modules
└── Dockerfile                  # Root unified multi-stage production image for Cloud Run CD
```

---

## Local Development

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and `npm`
- **Git**
- Optional: A **Gemini API key** (`GEMINI_API_KEY`) for live Gemini 4 Live Voice, Antigravity Studio Agent, and live ADK Jury (the entire platform and test suite also run deterministically offline without an API key).

### 1. Backend Setup
```bash
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -e "./backend[adk,dev]"
cp .env.example .env
# (Optional) Add GEMINI_API_KEY=... in .env

uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8080 --reload
```

### 2. Frontend Setup
```bash
cd frontend
npm ci
npm run dev
```

Open **http://localhost:5173** (Vite proxies `/api`, `/health`, and `/ws` to `http://127.0.0.1:8080`).

### 3. Running Verification Tests & Linting
```bash
# Backend lint
ruff check backend tests

# Full unit, integration & security isolation test suite
pytest -q

# Frontend TypeScript & production build
cd frontend && npm run build
```

---

## Google Cloud Run Deployment

CodeFlight ships with a unified multi-stage root [Dockerfile](Dockerfile) (serving both the compiled React SPA and FastAPI REST/WebSocket backend on `$PORT=8080`) with native **Firestore** + **Google Cloud Storage** + **Secret Manager** integration.

See the complete step-by-step guide in **[docs/CLOUD_RUN_DEPLOYMENT.md](docs/CLOUD_RUN_DEPLOYMENT.md)** or deploy directly via [deploy/cloudrun-deploy.sh](deploy/cloudrun-deploy.sh) / [deploy/cloudrun-deploy.ps1](deploy/cloudrun-deploy.ps1).
