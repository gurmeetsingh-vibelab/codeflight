import React from "react";
import {
  Activity,
  ArrowRight,
  Bot,
  Building2,
  Check,
  CheckCircle2,
  ClipboardCheck,
  Code2,
  Cpu,
  Eye,
  FileCheck2,
  FileDiff,
  FolderGit2,
  GitBranch,
  GraduationCap,
  Layers,
  Lock,
  Mic,
  Scale,
  ShieldCheck,
  Sliders,
  Sparkles,
  Terminal,
  TerminalSquare,
  XCircle
} from "lucide-react";
import { CodeFlightVoiceIcon } from "./ide/CodeFlightVoiceIcon";

interface Props {
  onSelectOrganizer: () => void;
  onSelectCandidate: () => void;
}

const CAPABILITIES = [
  { label: "14+ Languages & Polyglot Runtimes", icon: Code2 },
  { label: "15 Industry & University Tracks", icon: Layers },
  { label: "Google Antigravity Authoring Agent", icon: Cpu },
  { label: "Gemini 4 Live Proctor & Voice Viva", icon: Mic },
  { label: "Two-Plane Sandbox Isolation", icon: ShieldCheck },
  { label: "Multi-Agent Evaluation Jury", icon: Scale }
] as const;

const USP_COMPARISON = [
  {
    dimension: "Scenario Authoring & Realism",
    traditional: "Fixed bank of artificial algorithm puzzles that never reflect real software engineering.",
    codeflight:
      "Google Antigravity Coding Agent builds new greenfield projects from scratch, authors custom problems, imports any GitHub repo, or injects realistic runtime defects with hidden verification suites."
  },
  {
    dimension: "AI-Era Engineering Reality",
    traditional: "Bans AI tools (unrealistic & easily bypassed) or ignores how engineers actually work with LLMs.",
    codeflight:
      "Supports governed AI collaboration with configurable prompt/token budgets, isolated proxy API keys, and dedicated Prompt-Fluency evaluation."
  },
  {
    dimension: "Integrity & Oral Proof",
    traditional: "Static answers leak online quickly; candidates paste AI-generated code they cannot explain.",
    codeflight:
      "Unique repo scenarios paired with a real-time Gemini 4 Live Technical Voice Viva prove authentic code ownership and deep architectural reasoning."
  },
  {
    dimension: "Two-Plane Security Isolation",
    traditional: "Single-plane test runners risk leaking hidden tests, answer keys, or upstream credentials.",
    codeflight:
      "Strict Two-Plane Architecture (Plane A Control & Evaluation vs. POSIX-jailed Plane B IDE) ensures Ground Truth, hidden suites, and API keys never enter candidate workspaces."
  },
  {
    dimension: "Evaluation & Candidate Experience",
    traditional: "Cold static form delivering only an opaque unit-test pass percentage.",
    codeflight:
      "Live Exam Proctor guides onboarding & clarifies rules (zero spoilers), while a 3-Agent Evaluation Jury (built on Google ADK & Gemini) delivers full evidence-backed scorecards."
  }
] as const;

const TELEMETRY_SIGNALS = [
  {
    title: "Terminal & Execution Timeline",
    description:
      "Captures every shell command, compiler run, test execution, and debugging iteration inside the isolated cloud terminal.",
    icon: Terminal
  },
  {
    title: "Line-by-Line Git Diffs & Code Changes",
    description:
      "Snapshots clean baseline commits and tracks every file edit, refactor, and final unified git diff across the workspace.",
    icon: FileDiff
  },
  {
    title: "Candidate Actions & AI Prompt Telemetry",
    description:
      "Logs how candidates prompt the governed AI assistant, enforce budgets, review patches before applying, and iterate toward fixes.",
    icon: Activity
  },
  {
    title: "Consented Visual Workspace Context",
    description:
      "Continuous Plane A Screen Observer records consented visual IDE focus transitions without ever exposing control-plane state.",
    icon: Eye
  },
  {
    title: "Recorded Live Voice Viva Audio",
    description:
      "Persists real playable .wav audio recordings and verbatim transcripts from the live Technical Viva for committee playback.",
    icon: Mic
  },
  {
    title: "Hidden Plane A Verification Suite",
    description:
      "Executes unseen deterministic unit, integration, and edge-case test suites against the candidate's final repository on submit.",
    icon: ShieldCheck
  }
] as const;

const SCORING_PILLARS = [
  {
    weight: "Deterministic Tests",
    title: "Hidden Verification Suite",
    description:
      "Unseen automated tests in Plane A verify functional correctness, concurrency/edge cases, and zero regressions."
  },
  {
    weight: "Agent 1 · Reasoning",
    title: "Root-Cause & Systems Diagnosis",
    description:
      "Evaluates investigative sequence, log/test hypothesis discipline, and architectural accuracy against scenario ground truth."
  },
  {
    weight: "Agent 2 · Craft",
    title: "Code Quality & Git Diff Review",
    description:
      "Reviews the actual git diff for clean abstractions, safety, maintainability, boundary handling, and production readiness."
  },
  {
    weight: "Agent 3 · AI Era",
    title: "AI-Collaboration & Prompt Fluency",
    description:
      "Measures how effectively the candidate directs, critiques, and verifies AI assistance instead of blindly copy-pasting."
  },
  {
    weight: "Oral Defense",
    title: "Live Voice Viva Comprehension",
    description:
      "Grades spoken walkthroughs of the candidate's own code diff, trade-off explanations, and real-time follow-up depth."
  },
  {
    weight: "Final Synthesis",
    title: "Calibrated Synthesizer Verdict",
    description:
      "Combines all weighted rubric scores, evidence traces, and governance audits into a clear Hire / Academic Scorecard."
  }
] as const;

const MULTI_AGENT_CARDS = [
  {
    badge: "Google Antigravity",
    title: "Antigravity Workspace & Authoring Agent",
    description:
      "Creates brand-new greenfield projects from scratch, authors custom problems, inspects imported repos, injects non-trivial defects, and generates hidden verification tests.",
    icon: Cpu
  },
  {
    badge: "Gemini 4 Live Audio",
    title: "Live Exam Proctor & Viva Team",
    description:
      "Two dedicated real-time voice agents for every exam session: a Live Exam Proctor for onboarding & rules Q&A (zero spoilers) and a Technical Interviewer for oral code defense.",
    icon: Mic
  },
  {
    badge: "Plane A Observers",
    title: "Telemetry, Diff & Focus Observers",
    description:
      "Continuously observes terminal execution, code diffs, AI prompt habits, and consented visual workspace activity inside an isolated control plane.",
    icon: Eye
  },
  {
    badge: "Google ADK + Gemini",
    title: "3-Agent Evaluation Jury & Synthesizer",
    description:
      "Best-in-class multi-agent evaluator built on Google ADK and Gemini models — running parallel specialist agents with organizer-customizable rubrics in Agent Studio.",
    icon: Scale
  }
] as const;

const WORKFLOW_STEPS = [
  {
    number: "01",
    title: "Build or Import Scenario",
    description:
      "Create a new project from scratch with the Antigravity Studio Agent, upload a folder, clone a GitHub repo, or pick from 15 industry & university tracks.",
    icon: FolderGit2
  },
  {
    number: "02",
    title: "Live Exam Onboarding",
    description:
      "Candidates join with one invite code. The Live Exam Proctor welcomes them, explains the problem & expectations, and answers format doubts without revealing hints.",
    icon: Mic
  },
  {
    number: "03",
    title: "Code, Test & Defend Live",
    description:
      "Candidates solve real tasks in a cloud Monaco IDE + isolated terminal with governed AI tools, then complete a real-time Gemini Live Voice Viva.",
    icon: TerminalSquare
  },
  {
    number: "04",
    title: "Multi-Agent Scorecard",
    description:
      "Hidden tests run automatically while our Multi-Agent Evaluation Jury synthesizes git diffs, telemetry, and playable Viva audio into an evidence-backed report.",
    icon: FileCheck2
  }
] as const;

export const PortalLanding: React.FC<Props> = ({ onSelectOrganizer, onSelectCandidate }) => (
  <div className="min-h-screen bg-[#f8f9fb] text-slate-900 flex flex-col">
    {/* Sticky Navigation Header */}
    <header className="h-16 bg-white/90 backdrop-blur-md border-b border-[#e4e7ec] sticky top-0 z-30">
      <div className="max-w-6xl w-full h-full mx-auto px-6 flex items-center justify-between gap-4">
        <a href="#top" className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-xl bg-slate-950 text-white flex items-center justify-center shadow-sm shrink-0 border border-slate-800">
            <CodeFlightVoiceIcon className="w-5 h-5" />
          </div>
          <div className="flex items-baseline gap-2 truncate">
            <span className="font-semibold text-[15px] tracking-tight text-slate-900">
              CodeFlight
            </span>
            <span className="text-slate-300 hidden md:inline">·</span>
            <span className="text-xs text-slate-500 hidden md:inline truncate">
              AI-Era Engineering Evaluation
            </span>
          </div>
        </a>

        <div className="hidden lg:flex items-center gap-5 text-xs font-medium text-slate-600">
          <a href="#why-codeflight" className="hover:text-slate-950 transition">
            Why CodeFlight
          </a>
          <a href="#use-cases" className="hover:text-slate-950 transition">
            Industries &amp; Universities
          </a>
          <a href="#scoring-telemetry" className="hover:text-slate-950 transition">
            Telemetry &amp; Scoring
          </a>
          <a href="#architecture" className="hover:text-slate-950 transition">
            Multi-Agent Engine
          </a>
          <a href="#how-it-works" className="hover:text-slate-950 transition">
            How It Works
          </a>
        </div>

        <nav className="flex items-center gap-2.5 shrink-0" aria-label="Primary actions">
          <button
            type="button"
            onClick={onSelectCandidate}
            className="px-4 py-1.5 rounded-full border border-[#e4e7ec] bg-white hover:border-slate-300 hover:bg-slate-50 text-xs font-medium text-slate-700 hover:text-slate-900 transition shadow-[0_1px_2px_rgba(16,24,40,0.03)]"
          >
            Join Assessment
          </button>
          <button
            type="button"
            onClick={onSelectOrganizer}
            className="px-4 py-1.5 rounded-full bg-slate-900 hover:bg-slate-800 text-xs font-semibold text-white inline-flex items-center gap-1.5 transition shadow-sm"
          >
            <span>Organizer Console</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </nav>
      </div>
    </header>

    <main id="top" className="flex-1 max-w-6xl w-full mx-auto px-6 py-12 sm:py-16 space-y-20">
      {/* 1. EXECUTIVE HERO + INSTANT PORTAL CARDS */}
      <section className="space-y-10">
        <div className="max-w-3xl mx-auto text-center space-y-5">
          <div className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-white border border-[#e4e7ec] shadow-[0_1px_2px_rgba(16,24,40,0.03)] text-[11px] font-medium text-slate-600">
            <Sparkles className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
            <span>
              Powered by Google Antigravity · Gemini 4 Live · Multi-Agent Google ADK · Cloud Run Sandboxes
            </span>
          </div>

          <h1 className="text-4xl sm:text-[50px] font-semibold tracking-[-0.03em] text-slate-950 leading-[1.08]">
            Don&apos;t test syntax memorization.{" "}
            <span className="bg-gradient-to-r from-indigo-600 via-violet-600 to-sky-600 bg-clip-text text-transparent">
              Evaluate real engineering with AI.
            </span>
          </h1>

          <p className="text-[15px] sm:text-[16.5px] text-slate-600 leading-relaxed max-w-2xl mx-auto">
            Static coding puzzles are broken in the AI era. CodeFlight empowers teams and faculty to
            build <strong className="font-semibold text-slate-800">custom projects, real-repo challenges, and debugging exams</strong>{" "}
            in isolated cloud workspaces — complete with a{" "}
            <strong className="font-semibold text-slate-800">Live Voice Proctor &amp; Technical Viva</strong>{" "}
            and a{" "}
            <strong className="font-semibold text-slate-800">Multi-Agent Evaluation Jury</strong>{" "}
            built on Google ADK and Gemini models.
          </p>

          {/* Capability Strip */}
          <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
            {CAPABILITIES.map(({ label, icon: Icon }) => (
              <div
                key={label}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white border border-[#e4e7ec] shadow-[0_1px_2px_rgba(16,24,40,0.03)] text-[11.5px] font-medium text-slate-700"
              >
                <Icon className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                <span>{label}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Immediate Portal Selection Cards (Zero-Scroll Launch) */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6" aria-label="Portals">
          <button
            type="button"
            onClick={onSelectOrganizer}
            className="group bg-white border border-[#e4e7ec] hover:border-slate-900 rounded-2xl p-7 text-left shadow-[0_1px_3px_rgba(16,24,40,0.04)] hover:shadow-[0_14px_32px_-10px_rgba(15,23,42,0.12)] hover:-translate-y-0.5 transition-all duration-200 flex flex-col justify-between"
          >
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <div className="w-11 h-11 rounded-xl bg-slate-900 text-white flex items-center justify-center shadow-sm">
                  <Building2 className="w-5 h-5" />
                </div>
                <span className="px-2.5 py-1 rounded-full bg-slate-100 text-slate-600 text-[10.5px] font-semibold">
                  Plane A · Authoring &amp; Evaluation
                </span>
              </div>

              <div>
                <h2 className="text-lg font-semibold tracking-tight text-slate-900">
                  Organizer Console
                </h2>
                <p className="text-xs font-medium text-indigo-600 mt-0.5">
                  For Engineering Leaders, Hiring Teams &amp; University Faculty
                </p>
              </div>

              <p className="text-sm text-slate-600 leading-relaxed">
                Build greenfield projects, author custom coding challenges, or import real
                repositories with the Google Antigravity Studio Agent — then govern AI budgets and
                review full Multi-Agent Scorecards.
              </p>

              <ul className="space-y-2 text-xs text-slate-500">
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    Build new projects from scratch, upload folders, clone GitHub repos, or inject realistic defects
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    Customize rubrics, Agent Studio models &amp; SKILL.md, hidden tests, and Voice Viva questions
                  </span>
                </li>
              </ul>
            </div>

            <div className="mt-6 pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-sm font-semibold text-slate-900">
              <span>Open Organizer Console</span>
              <ArrowRight className="w-4 h-4 transition-transform duration-200 group-hover:translate-x-1" />
            </div>
          </button>

          <button
            type="button"
            onClick={onSelectCandidate}
            className="group bg-white border border-[#e4e7ec] hover:border-indigo-500 rounded-2xl p-7 text-left shadow-[0_1px_3px_rgba(16,24,40,0.04)] hover:shadow-[0_14px_32px_-10px_rgba(79,70,229,0.14)] hover:-translate-y-0.5 transition-all duration-200 flex flex-col justify-between"
          >
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-3">
                <div className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-600 border border-indigo-100 flex items-center justify-center">
                  <TerminalSquare className="w-5 h-5" />
                </div>
                <span className="px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-700 text-[10.5px] font-semibold">
                  Plane B · Isolated Sandbox IDE
                </span>
              </div>

              <div>
                <h2 className="text-lg font-semibold tracking-tight text-slate-900">
                  Candidate Workspace
                </h2>
                <p className="text-xs font-medium text-slate-500 mt-0.5">
                  For Interview Candidates &amp; University Students
                </p>
              </div>

              <p className="text-sm text-slate-600 leading-relaxed">
                Enter your invite code to step into a zero-setup browser IDE with an isolated
                POSIX terminal, Live Voice Exam Proctor, governed AI assistant, and oral Voice Viva.
              </p>

              <ul className="space-y-2 text-xs text-slate-500">
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    Multi-tab Monaco editor, live git diffs, polyglot runtimes (Python, Node, Go, Java, C/C++, SQL)
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    Real-time Gemini Live Exam Proctor for session onboarding &amp; Live Technical Viva defense
                  </span>
                </li>
              </ul>
            </div>

            <div className="mt-6 pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-sm font-semibold text-indigo-600">
              <span>Join with Invite Code</span>
              <ArrowRight className="w-4 h-4 transition-transform duration-200 group-hover:translate-x-1" />
            </div>
          </button>
        </div>
      </section>

      {/* 2. WHY CODEFLIGHT IS DIFFERENT — USP COMPARISON MATRIX */}
      <section id="why-codeflight" className="scroll-mt-20 space-y-6">
        <div className="max-w-2xl space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-600">
            Unique Value Proposition
          </div>
          <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-slate-950">
            Why CodeFlight outperforms legacy coding assessments.
          </h2>
          <p className="text-sm text-slate-600 leading-relaxed">
            Legacy platforms were built before AI coding assistants existed. CodeFlight evaluates
            the full modern engineering lifecycle — from project creation and debugging to governed
            AI collaboration and live oral code defense.
          </p>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl overflow-hidden shadow-[0_2px_10px_rgba(16,24,40,0.04)]">
          <div className="grid grid-cols-1 md:grid-cols-12 bg-slate-50/90 border-b border-[#e4e7ec] px-5 py-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            <div className="md:col-span-3">Dimension</div>
            <div className="md:col-span-4 hidden md:block">
              Traditional Platforms (LeetCode / HackerRank)
            </div>
            <div className="md:col-span-5 hidden md:flex items-center gap-1.5 text-indigo-700">
              <CodeFlightVoiceIcon className="w-3.5 h-3.5" />
              <span>CodeFlight Platform</span>
            </div>
          </div>

          <div className="divide-y divide-[#eef0f4]">
            {USP_COMPARISON.map((row) => (
              <div
                key={row.dimension}
                className="grid grid-cols-1 md:grid-cols-12 gap-3 md:gap-5 px-5 py-4 items-start hover:bg-slate-50/50 transition"
              >
                <div className="md:col-span-3 font-semibold text-[13px] text-slate-900">
                  {row.dimension}
                </div>
                <div className="md:col-span-4 flex items-start gap-2 text-xs text-slate-500 leading-relaxed">
                  <XCircle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
                  <span>{row.traditional}</span>
                </div>
                <div className="md:col-span-5 flex items-start gap-2 text-xs text-slate-800 font-medium leading-relaxed">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>{row.codeflight}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 3. BUILT FOR INDUSTRIES & UNIVERSITIES */}
      <section id="use-cases" className="scroll-mt-20 space-y-6">
        <div className="max-w-2xl space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-600">
            Industries &amp; Academia
          </div>
          <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-slate-950">
            Built for both enterprise engineering hiring and university exams.
          </h2>
          <p className="text-sm text-slate-600 leading-relaxed">
            Whether evaluating Staff Engineers on live production services or grading hundreds of
            Computer Science capstones, CodeFlight delivers authentic hands-on rigor with verifiable
            oral defense.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Enterprise / Industry Card */}
          <div className="bg-white border border-[#e4e7ec] rounded-2xl p-7 shadow-[0_1px_3px_rgba(16,24,40,0.04)] flex flex-col justify-between space-y-6">
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-2">
                <span className="w-11 h-11 rounded-xl bg-slate-900 text-white flex items-center justify-center">
                  <Building2 className="w-5 h-5" />
                </span>
                <span className="px-2.5 py-1 rounded-full bg-slate-100 text-slate-700 text-[11px] font-semibold">
                  Tech Industries &amp; Hiring Teams
                </span>
              </div>

              <div>
                <h3 className="text-xl font-semibold tracking-tight text-slate-950">
                  Hire engineers who design, debug, ship &amp; govern AI.
                </h3>
                <p className="text-xs sm:text-[13px] text-slate-600 leading-relaxed mt-2">
                  Replace noisy whiteboard trivia and unproctored take-homes with realistic
                  feature builds, system design tasks, and production debugging tailored to your
                  exact stack.
                </p>
              </div>

              <ul className="space-y-2.5 text-xs text-slate-700 pt-1">
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Any Task Type, Any Repo:</strong>{" "}
                    Build new microservices, implement features, fix production incidents, refactor legacy modules, or harden DevOps/Security configs across 14+ languages.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Measure Real AI Fluency:</strong>{" "}
                    See who scopes prompts cleanly, validates edge cases, and reviews diffs vs. blindly pasting LLM output.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Committee-Ready Evidence:</strong>{" "}
                    Playable Voice Viva .wav recordings, complete git diffs, terminal traces, hidden test verdicts, and calibrated Hire/No-Hire scorecards.
                  </span>
                </li>
              </ul>
            </div>

            <div className="pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-xs">
              <span className="text-slate-500 font-medium">Fail-closed EVAL_MODE · Isolated sandboxes</span>
              <button
                type="button"
                onClick={onSelectOrganizer}
                className="font-semibold text-slate-900 hover:text-indigo-600 inline-flex items-center gap-1 transition"
              >
                <span>Create Hiring Exam</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Universities / Academic Card */}
          <div className="bg-white border border-[#e4e7ec] rounded-2xl p-7 shadow-[0_1px_3px_rgba(16,24,40,0.04)] flex flex-col justify-between space-y-6">
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-2">
                <span className="w-11 h-11 rounded-xl bg-indigo-600 text-white flex items-center justify-center shadow-sm">
                  <GraduationCap className="w-5 h-5" />
                </span>
                <span className="px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-100 text-[11px] font-semibold">
                  Universities, Colleges &amp; Bootcamps
                </span>
              </div>

              <div>
                <h3 className="text-xl font-semibold tracking-tight text-slate-950">
                  Restore academic integrity with scaled Live Oral Vivas.
                </h3>
                <p className="text-xs sm:text-[13px] text-slate-600 leading-relaxed mt-2">
                  Solve the defining challenge in computer science education: verifying whether
                  every student genuinely understands the code they submit — automatically at
                  classroom scale.
                </p>
              </div>

              <ul className="space-y-2.5 text-xs text-slate-700 pt-1">
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Automated Live Code Defense:</strong>{" "}
                    The Live Technical Voice Interviewer inspects each student&apos;s actual code diff and probes conceptual mastery aloud.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Zero-Setup CS Lab Runtimes:</strong>{" "}
                    Pre-installed Python, C/C++, Java, Go, Node.js, and SQLite for CS Foundations, DSA, OS, DBMS/SQL, and Software Capstones.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Practice Labs &amp; Proctored Finals:</strong>{" "}
                    Run PREP_MODE Socratic coaching for guided practice and locked-down EVAL_MODE for graded exams with custom rubrics.
                  </span>
                </li>
              </ul>
            </div>

            <div className="pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-xs">
              <span className="text-slate-500 font-medium">PREP_MODE Coaching · EVAL_MODE Grading</span>
              <button
                type="button"
                onClick={onSelectOrganizer}
                className="font-semibold text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1 transition"
              >
                <span>Build Course Exam</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* 4. COMPLETE TELEMETRY & TRANSPARENT SCORING CRITERIA */}
      <section id="scoring-telemetry" className="scroll-mt-20 space-y-8">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
          <div className="max-w-2xl space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-600">
              Complete Evidence &amp; Evaluation Criteria
            </div>
            <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-slate-950">
              Every engineering step recorded. Every score backed by proof.
            </h2>
            <p className="text-sm text-slate-600 leading-relaxed">
              Instead of guessing from a single test output, CodeFlight captures the candidate&apos;s
              complete problem-solving trajectory and evaluates it through customizable weighted
              rubrics powered by Google ADK and Gemini models.
            </p>
          </div>

          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-indigo-50 border border-indigo-100 text-indigo-700 text-[11px] font-semibold shrink-0 self-start md:self-auto">
            <Sliders className="w-3.5 h-3.5" />
            <span>100% Configurable Rubric Weights in Agent Studio</span>
          </span>
        </div>

        {/* Part A: What CodeFlight Records */}
        <div className="space-y-3">
          <div className="text-xs font-semibold uppercase tracking-[0.08em] text-slate-400">
            1. What CodeFlight Records During Every Session
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {TELEMETRY_SIGNALS.map(({ title, description, icon: Icon }) => (
              <div
                key={title}
                className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.03)] space-y-2.5"
              >
                <div className="flex items-center gap-2.5">
                  <span className="w-8 h-8 rounded-lg bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" />
                  </span>
                  <h3 className="text-[13px] font-semibold text-slate-900">{title}</h3>
                </div>
                <p className="text-xs text-slate-600 leading-relaxed">{description}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Part B: How Multi-Agent Scoring Happens */}
        <div className="space-y-3">
          <div className="text-xs font-semibold uppercase tracking-[0.08em] text-slate-400">
            2. How Multi-Agent Evaluation &amp; Weighted Scoring Works
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {SCORING_PILLARS.map((pillar) => (
              <div
                key={pillar.title}
                className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.03)] space-y-2"
              >
                <span className="inline-block px-2 py-0.5 rounded-md bg-slate-100 border border-slate-200/80 text-slate-700 font-mono text-[10px] font-semibold">
                  {pillar.weight}
                </span>
                <h3 className="text-[13.5px] font-semibold text-slate-900">{pillar.title}</h3>
                <p className="text-xs text-slate-600 leading-relaxed">{pillar.description}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 5. MULTI-AGENT ARCHITECTURE SHOWCASE (Sleek Dark Contrast Band) */}
      <section
        id="architecture"
        className="scroll-mt-20 rounded-3xl bg-slate-950 text-white p-7 sm:p-10 border border-slate-800 shadow-[0_16px_48px_-12px_rgba(15,23,42,0.45)] space-y-8"
      >
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
          <div className="space-y-2 max-w-2xl">
            <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-400">
              <Bot className="w-3.5 h-3.5" />
              <span>Google Antigravity &amp; Custom Multi-Agent System</span>
            </div>
            <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-white">
              A complete multi-agent engineering assessment engine on Google Cloud Run.
            </h2>
            <p className="text-xs sm:text-sm text-slate-400 leading-relaxed">
              Combines Google Antigravity for universal workspace authoring, Gemini 4 Live for
              real-time voice proctoring and oral interviews, and a customizable multi-agent
              evaluation team built on Google ADK — all strictly isolated inside Plane A.
            </p>
          </div>

          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/5 border border-white/10 text-[11px] font-medium text-emerald-300 shrink-0 self-start md:self-auto">
            <Lock className="w-3.5 h-3.5" />
            <span>Two-Plane Isolation · Firestore + Cloud Storage</span>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {MULTI_AGENT_CARDS.map(({ badge, title, description, icon: Icon }) => (
            <div
              key={title}
              className="rounded-2xl bg-white/[0.04] border border-white/10 p-5 space-y-3 hover:bg-white/[0.07] transition"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="px-2 py-0.5 rounded-md bg-indigo-500/15 border border-indigo-400/25 text-indigo-300 text-[10px] font-semibold">
                  {badge}
                </span>
                <Icon className="w-4 h-4 text-sky-300 shrink-0" />
              </div>
              <h3 className="text-sm font-semibold text-white leading-snug">{title}</h3>
              <p className="text-xs text-slate-400 leading-relaxed">{description}</p>
            </div>
          ))}
        </div>

        <div className="pt-4 border-t border-white/10 flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <GitBranch className="w-3.5 h-3.5 text-indigo-400" />
            <span>Customize models, instructions, SKILL.md rubrics &amp; weights for every agent in Organizer Agent Studio</span>
          </span>
          <span className="text-slate-300 font-medium">
            Gemini 4 Neon · Gemini 3.8 Flash · Gemini 4 Live
          </span>
        </div>
      </section>

      {/* 6. HOW CODEFLIGHT WORKS (4-STEP END-TO-END FLOW) */}
      <section id="how-it-works" className="scroll-mt-20 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-600">
              End-to-End Workflow
            </div>
            <h2 className="text-2xl font-semibold tracking-tight text-slate-950">
              From scenario creation to defensible verdict in four steps.
            </h2>
          </div>
          <span className="text-xs text-slate-500 inline-flex items-center gap-1.5">
            <Terminal className="w-3.5 h-3.5 text-indigo-600" />
            <span>Zero local setup for organizers, candidates, or students</span>
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {WORKFLOW_STEPS.map(({ number, title, description, icon: Icon }) => (
            <div
              key={number}
              className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.03)] space-y-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-bold text-indigo-600 bg-indigo-50 px-2 py-0.5 rounded-md border border-indigo-100">
                  {number}
                </span>
                <span className="w-8 h-8 rounded-lg bg-slate-50 border border-[#e4e7ec] text-slate-600 flex items-center justify-center shrink-0">
                  <Icon className="w-4 h-4" />
                </span>
              </div>
              <h3 className="text-sm font-semibold tracking-tight text-slate-900">{title}</h3>
              <p className="text-xs text-slate-600 leading-relaxed">{description}</p>
            </div>
          ))}
        </div>
      </section>

      {/* 7. BOTTOM CTA BANNER */}
      <section className="rounded-2xl bg-white border border-[#e4e7ec] p-7 sm:p-9 shadow-[0_2px_8px_rgba(16,24,40,0.04)] flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
        <div className="space-y-1.5 max-w-xl">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600">
            <ClipboardCheck className="w-4 h-4" />
            <span>Ready to evaluate real engineering mastery?</span>
          </div>
          <h2 className="text-xl sm:text-2xl font-semibold tracking-tight text-slate-950">
            Launch a live assessment in under 60 seconds.
          </h2>
          <p className="text-xs sm:text-sm text-slate-600">
            Open the Organizer Console to stage a new project or repository, then preview the
            candidate workspace side-by-side in a dedicated tab.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={onSelectCandidate}
            className="px-5 py-2.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 text-xs font-semibold text-slate-800 transition"
          >
            Join with Invite Code
          </button>
          <button
            type="button"
            onClick={onSelectOrganizer}
            className="px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-xs font-semibold text-white inline-flex items-center gap-2 shadow-sm transition"
          >
            <span>Open Organizer Console</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </section>
    </main>

    <footer className="border-t border-[#e4e7ec] bg-white py-5 px-6 mt-8">
      <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-500">
        <div className="flex items-center gap-2">
          <CodeFlightVoiceIcon className="w-4 h-4" />
          <span className="font-semibold text-slate-700">CodeFlight</span>
          <span>· AI-Era Engineering Evaluation Platform</span>
        </div>
        <span>Google Antigravity · Gemini 4 Live · Multi-Agent Google ADK · Two-Plane Cloud Run</span>
      </div>
    </footer>
  </div>
);
