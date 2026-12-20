# CodeFlight

**AI-Era Engineering Evaluation Platform for Tech Hiring & Universities**

[![Live App](https://img.shields.io/badge/Live%20App-Google%20Cloud%20Run-4285F4?logo=googlecloud&logoColor=white)](https://codeflight-722096269523.asia-south1.run.app)
[![Google Antigravity](https://img.shields.io/badge/Authoring-Google%20Antigravity-0F172A)](#core-capabilities)
[![Gemini 4 Live](https://img.shields.io/badge/Real--Time%20Voice-Gemini%204%20Live-8E75B2?logo=googlegemini&logoColor=white)](#core-capabilities)
[![Google ADK](https://img.shields.io/badge/Multi--Agent%20Evaluation-Google%20ADK-34A853)](#core-capabilities)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.11-009688?logo=fastapi&logoColor=white)](backend/pyproject.toml)
[![React + TypeScript](https://img.shields.io/badge/Frontend-React%20%7C%20TypeScript%20%7C%20Monaco-3178C6?logo=typescript&logoColor=white)](frontend/package.json)

**Live Deployment:** https://codeflight-722096269523.asia-south1.run.app

---

## Overview

Traditional coding assessments were designed before AI coding assistants existed — they either test memorized algorithm puzzles nobody writes at work or allow candidates and students to submit AI-generated code they do not understand.

**CodeFlight** evaluates real-world software engineering in the AI era. Organizers can build new projects from scratch, author custom engineering challenges, import GitHub repositories or project folders, and configure realistic debugging or feature-build exams. Candidates work inside an isolated browser IDE and terminal with governed AI tooling, interact with a real-time **Gemini 4 Live Exam Proctor**, and defend their own code changes in a **Live Technical Voice Viva**. Every action — terminal runs, line-by-line git diffs, AI prompts, hidden test verification, and recorded Viva audio — is synthesized by a customizable multi-agent evaluation system built on **Google ADK** and **Gemini models**.

---

## Why CodeFlight Is Different

| Area | Legacy Coding Platforms | CodeFlight |
|---|---|---|
| **Real-World Projects** | Static algorithm puzzles | **Google Antigravity Workspace Agent** scaffolds brand-new greenfield projects, authors custom challenges, imports GitHub repos/folders, or injects realistic runtime defects with hidden verification suites |
| **Governed AI Usage** | Bans AI or ignores how candidates use it | Configurable prompt/token budgets, isolated sandbox proxy tokens, and dedicated AI-collaboration & prompt-fluency scoring |
| **Authentic Code Ownership** | Answers leak online; pasted code goes unverified | Real-time **Gemini 4 Live Technical Voice Viva** inspects each candidate's `git diff` and probes their understanding aloud with playable `.wav` recordings |
| **Two-Plane Isolation** | Flat test runners risk exposing hidden tests or keys | **Plane A** (control, ground truth, hidden tests, API keys, evaluators) is strictly isolated from **Plane B** (POSIX-jailed candidate IDE & terminal) |
| **Deep Evidence & Scoring** | Opaque unit-test pass percentage | Full terminal timeline, baseline-to-final git diffs, AI prompt telemetry, deterministic hidden tests, and weighted multi-agent scorecards |

---

## Built for Both Industries & Universities

- **Engineering Hiring & Tech Teams**
  - Assess real production skills across **SDE, Full-Stack, Frontend, DevOps/SRE, Security, Data Engineering, QA & MLOps** — using your own repositories or custom scenarios.
  - Distinguish engineers who scope prompts, review diffs, and verify fixes from those who blindly copy-paste AI output.
  - Review committee-ready scorecards with unified git diffs, terminal execution logs, hidden test outcomes, and playable Voice Viva audio.
- **Universities, Colleges & Bootcamps**
  - Verify genuine student comprehension at classroom scale with automated **Live Oral Voice Vivas** tied directly to each student's submitted code.
  - Zero-setup polyglot browser labs (**Python, C, C++, Java, Go, Node.js/TypeScript, SQL/SQLite**) for **CS Foundations, DSA, Operating Systems, DBMS, and Capstones**.
  - Support both **`PREP_MODE`** (guided Socratic coaching for practice labs) and fail-closed **`EVAL_MODE`** (locked-down proctored exams).

---

## Core Capabilities

### 1. Organizer Workspace Studio & Google Antigravity Coding Agent
- Stage assessments from **empty projects (greenfield)**, **uploaded local folders**, **GitHub repositories**, or **built-in role templates**.
- Full browser studio IDE + interactive studio terminal + live **Google Antigravity Workspace Agent** supporting multiple modes (`auto`, `build`, `debug_fix`, `inject_scenario`, `review_refactor`) and live Gemini model selection.
- Author problem briefs, candidate guidelines, hidden verification commands, AI assistant rules/skills, Voice Viva questions, and custom weighted rubrics — plus open **Preview as Candidate** in a separate browser tab without losing studio context.

### 2. Isolated Cloud Candidate IDE & Terminal
- Multi-tab **Monaco Editor** with file explorer, quick-open, live unified **Git Diff viewer**, Problem Statement, and Instructions tabs.
- Real interactive **PTY + `tmux`** browser terminal (`xterm.js`) running under an unprivileged POSIX `sandbox` user (`UID 1001`) with per-session isolated sockets and strict workspace path jailing.
- Optional **Governed AI Assistant** with organizer-enforced prompt/token budgets and per-session opaque sandbox proxy tokens (`bf_cand_*`) so upstream API keys are never exposed.

### 3. Real-Time Gemini 4 Live Voice Team
- **Live Exam Proctor (`voice_briefing_host`):** Movable bottom-center live voice orb powered by **Gemini 4 Live** bidirectional native audio (16kHz PCM mic -> 24kHz PCM voice). Welcomes candidates on entry, explains the problem, instructions, expectations, and upcoming Viva, answers logistical questions with zero spoilers, supports instant voice barge-in, and preserves session memory when reopened mid-exam.
- **Live Technical Voice Viva Interviewer (`voice_interviewer`):** Activates when the candidate opens the Voice Viva tab, confirms readiness aloud, highlights written questions in real time via Gemini Live tool calls, asks code-grounded follow-ups against the candidate's `git diff`, and automatically records & evaluates each spoken response as a `.wav` file + verbatim transcript.

### 4. Complete Session Telemetry & Multi-Agent Evaluation
- **Recorded Session Data:** Terminal command & test timeline, baseline-to-final `git diff`, AI prompt & verification telemetry, consented screen-focus signals, hidden verification test results, and playable `.wav` Voice Viva recordings.
- **Multi-Agent Evaluation Engine (Google ADK + Gemini):** Specialist agents evaluate **Root-Cause & Systems Diagnosis**, **Code Quality & Git Diff Review**, **AI-Collaboration Fluency**, and **Oral Voice Viva Comprehension** alongside deterministic hidden tests — synthesized into a transparent, weighted Scorecard.
- **Organizer Agent Studio:** Customize models, system instructions, `SKILL.md` rubrics, and scoring weights across every platform agent.

---

## Architecture

CodeFlight separates all control, authoring, ground truth, and evaluation logic (**Plane A**) from the candidate's execution environment (**Plane B**):

```mermaid
flowchart LR
    subgraph ORG["Organizer Console (Plane A)"]
        O1["Workspace Studio + Antigravity Agent"]
        O2["Agent Studio (Models, Rubrics, SKILL.md)"]
        O3["Scorecard, Git Diffs & Viva Audio"]
    end

    subgraph PA["Plane A — Control, Live Voice & Evaluation (FastAPI)"]
        A1["Ground Truth & Hidden Verification Suite"]
        A2["Gemini 4 Live Proctor & Viva WebSocket Bridge"]
        A3["Session Observers (Terminal, Diff, AI, Screen)"]
        A4["Multi-Agent Evaluation Engine (Google ADK + Gemini)"]
        A5[("Firestore + Cloud Storage / Local SQLite")]
    end

    subgraph PB["Plane B — Isolated Candidate Workspace"]
        B1["Monaco Code Editor, File Tree & Git Diff"]
        B2["POSIX-Jailed PTY + tmux Terminal (UID 1001)"]
        B3["Governed AI Assistant & Proxy Token"]
        B4["Movable Live Voice Proctor & Viva Panel"]
    end

    O1 --> A1
    O2 --> A4
    A4 --> O3
    A1 --- A4
    A2 <-->|"Real-Time 16kHz / 24kHz PCM Audio"| B4
    B1 & B2 & B3 -->|"Telemetry & Workspace Diffs"| A3
    A3 --> A4
    A4 <--> A5
```

### Security & Isolation Highlights
- **Zero Plane A Leakage:** Ground truth files, hidden test suites, `GEMINI_API_KEY`, and database credentials stay strictly in `PLANE_A_ROOT` and are scrubbed from candidate PTY environments.
- **POSIX Privilege Separation:** Candidate shells drop privileges to `sandbox` (`UID 1001`), cannot access Plane A directories or traverse outside their session repo (`..`, `.git`, or escaping symlinks), and run on isolated per-session `tmux` sockets.
- **Fail-Closed `EVAL_MODE`:** Backend FastAPI middleware blocks Socratic hints, coaching, live observer logs, and ground-truth endpoints with **`HTTP 403 Forbidden`** in `EVAL_MODE`.
- **Hardened Repo Ingestion:** GitHub URLs are strictly allowlisted (`https://github.com/<owner>/<repo>`), rejecting shell metacharacters and SSRF targets, and cloned with `shell=False`.

---

## Languages & Tracks

- **14+ Languages:** Python, TypeScript, JavaScript (Node.js), Java, Go, C++, C, SQL/SQLite, Kotlin, DevOps/IaC (Docker, Kubernetes, Terraform, Bash), plus C#, Rust, Ruby, and PHP templates.
- **15 Role & Academic Tracks:** `sde`, `frontend`, `fullstack`, `data_engineering`, `devops`, `security`, `qa`, `mlops`, `aiops`, `greenfield`, `cs_foundations`, `dsa_algorithms`, `systems_os`, `dbms_sql`, `software_capstone`.

---

## Repository Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── adk/                # Google ADK Observers, Coach, Multi-Agent Evaluators & Resilient GenAI Client
│   │   ├── api/                # FastAPI REST routers + WebSockets (terminal, Gemini Live Proctor & Viva)
│   │   ├── chaos/              # Antigravity Harness, defect injector & hidden verifier
│   │   ├── ingestion/          # Safe repository ingestion (templates, GitHub URLs, uploads, blank) & git ops
│   │   ├── middleware/         # Fail-closed EVAL_MODE 403 middleware & workspace path jail
│   │   ├── multimodal/         # Screen Observer, Live Voice Proctor prompt engine & Voice Viva Grader
│   │   ├── organizer_agent/    # Universal Antigravity Organizer Workspace Coding Agent
│   │   ├── persistence/        # Dual-backend storage (Local SQLite + GCP Firestore / Cloud Storage)
│   │   ├── schemas/            # Strict Pydantic v2 contracts
│   │   └── terminal/           # Resilient PTY + tmux manager & POSIX sandbox drop
│   └── pyproject.toml
├── frontend/
│   └── src/
│       ├── components/         # Home Page, Organizer Studio/Agent Studio/Scorecard, Candidate IDE & Live Voice
│       ├── types/              # Matching TypeScript + Zod schemas
│       └── utils/              # Real-time 16kHz/24kHz PCM Web Audio engine & speech utilities
├── templates/                  # Built-in starter repositories
├── deploy/                     # Cloud Run Dockerfiles, Cloud Build configs & deploy scripts
├── docs/                       # System spec, Cloud Run deployment guide & pitch deck
├── tests/                      # Unit, integration, and security/isolation test suites
└── Dockerfile                  # Root multi-stage production image for Cloud Run
```

---

## Local Development

### Prerequisites
- **Python 3.11+**, **Node.js 20+**, and **Git**
- Optional: `GEMINI_API_KEY` for live Gemini 4 Live Voice, Antigravity Workspace Agent, and live multi-agent evaluation (offline deterministic fallbacks work without a key).

### 1. Start the Backend
```bash
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -e "./backend[adk,dev]"
cp .env.example .env
# Optional: set GEMINI_API_KEY=... in .env

uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8080 --reload
```

### 2. Start the Frontend
```bash
cd frontend
npm ci
npm run dev
```

Visit **http://localhost:5173** (Vite proxies `/api`, `/health`, and `/ws` to `http://127.0.0.1:8080`).

### 3. Run Tests & Checks
```bash
# Lint backend & tests
ruff check backend tests

# Run unit, integration & security tests
pytest -q

# Type-check & build frontend
cd frontend && npm run build
```

---

## Cloud Run Deployment & Documentation

CodeFlight deploys as a unified container via the root [Dockerfile](Dockerfile) serving both the built React frontend and FastAPI REST/WebSocket backend on `$PORT=8080`, backed by **Google Cloud Firestore**, **Google Cloud Storage**, and **Secret Manager**.

- **Deployment Guide:** [docs/CLOUD_RUN_DEPLOYMENT.md](docs/CLOUD_RUN_DEPLOYMENT.md)
- **System Architecture & API Spec:** [docs/SPEC.md](docs/SPEC.md)
- **Product Deck:** [docs/CodeFlight_Google_Pitch_Deck.pdf](docs/CodeFlight_Google_Pitch_Deck.pdf)
