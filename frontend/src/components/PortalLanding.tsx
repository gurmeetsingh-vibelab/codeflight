import React from "react";
import {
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
  FolderGit2,
  GraduationCap,
  Layers,
  Lock,
  Mic,
  Scale,
  ShieldCheck,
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
  { label: "Gemini 4 Live Voice Host & Viva", icon: Mic },
  { label: "Two-Plane Security Isolation", icon: ShieldCheck },
  { label: "3-Judge Google ADK Jury", icon: Scale }
] as const;

const USP_COMPARISON = [
  {
    dimension: "AI-Era Realism",
    traditional: "Bans AI tools (unrealistic) or ignores how candidates actually work with LLMs.",
    codeflight:
      "Embraces governed AI collaboration with scoped prompt budgets, sandboxed API proxy keys, and live Prompt-Fluency telemetry."
  },
  {
    dimension: "Anti-Cheating & Authenticity",
    traditional: "Static algorithm puzzles leak online; anyone can paste AI code without understanding it.",
    codeflight:
      "Antigravity Chaos Agent injects unique runtime defects into real repos + real-time Gemini Live Voice Viva proves true code comprehension."
  },
  {
    dimension: "Sandbox & Answer Security",
    traditional: "Flat test runners risk leaking hidden test suites or API credentials to candidates.",
    codeflight:
      "Strict Two-Plane Isolation (Plane A Control vs. POSIX-jailed Plane B IDE) keeps Ground Truth, hidden suites, and keys completely unreachable."
  },
  {
    dimension: "Evaluation Signal",
    traditional: "Opaque pass/fail unit-test percentages with zero visibility into debugging process.",
    codeflight:
      "3-Judge Parallel Google ADK Jury grades root-cause reasoning, diff quality, AI verification discipline, and oral defense with full evidence."
  },
  {
    dimension: "Candidate Experience",
    traditional: "Cold static form with confusing instructions and abrupt automated timers.",
    codeflight:
      "Human-like floating Gemini Live Exam Host welcomes, explains expectations (zero spoilers), and transitions into a live Technical Viva."
  }
] as const;

const MULTI_AGENT_CARDS = [
  {
    badge: "Authoring & Chaos",
    title: "Antigravity Workspace & Chaos Agent",
    description:
      "Inspects any GitHub repo, uploaded folder, or starter workspace to scaffold real scenarios, inject non-trivial behavioral bugs, and synthesize hidden verification suites.",
    icon: Cpu
  },
  {
    badge: "Real-Time Native Audio",
    title: "Gemini 4 Live Voice Team",
    description:
      "Two distinct live voice agents: a movable Exam Host for onboarding & zero-spoiler Q&A, plus a Technical Interviewer conducting code-grounded oral Viva defense with WAV capture.",
    icon: Mic
  },
  {
    badge: "Plane A Telemetry",
    title: "Execution, AI & Screen Observers",
    description:
      "Continuously tracks terminal commands, git diffs, AI prompt iteration habits, and consented visual focus signals strictly inside Plane A.",
    icon: Eye
  },
  {
    badge: "Google ADK Evaluation",
    title: "3-Judge Parallel Jury & Synthesizer",
    description:
      "Independent Diagnostic, Code-Quality, and AI-Collaboration Judges score evidence in parallel and synthesize calibrated Hire/Academic scorecards.",
    icon: Scale
  }
] as const;

const WORKFLOW_STEPS = [
  {
    number: "01",
    title: "Stage & Inject",
    description:
      "Import a GitHub repo, upload a folder, or pick a track template. Customize rules, AI budgets, Viva questions, and hidden tests in Organizer Studio.",
    icon: FolderGit2
  },
  {
    number: "02",
    title: "Live Voice Onboarding",
    description:
      "Candidates join with one invite code. The movable CodeFlight Voice Host greets them live, walks through instructions, and clears rules doubts with zero spoilers.",
    icon: Mic
  },
  {
    number: "03",
    title: "Build, Debug & Defend",
    description:
      "Candidates diagnose and fix real code in a cloud Monaco IDE + isolated terminal, collaborate with governed AI, and defend their solution in a Live Voice Viva.",
    icon: TerminalSquare
  },
  {
    number: "04",
    title: "ADK Jury Scorecard",
    description:
      "Hidden tests execute automatically while the 3-Judge ADK Jury produces an evidence-backed report with git diffs, playable Viva audio, and coaching/hiring insights.",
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

        <div className="hidden lg:flex items-center gap-6 text-xs font-medium text-slate-600">
          <a href="#why-codeflight" className="hover:text-slate-950 transition">
            Why CodeFlight
          </a>
          <a href="#use-cases" className="hover:text-slate-950 transition">
            Industries &amp; Universities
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
            <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
            <span>Powered by Google ADK · Gemini 4 Live · Two-Plane Cloud Run Sandboxes</span>
          </div>

          <h1 className="text-4xl sm:text-[50px] font-semibold tracking-[-0.03em] text-slate-950 leading-[1.08]">
            Don&apos;t test syntax memorization.{" "}
            <span className="bg-gradient-to-r from-indigo-600 via-violet-600 to-sky-600 bg-clip-text text-transparent">
              Evaluate real engineering with AI.
            </span>
          </h1>

          <p className="text-[15px] sm:text-[16.5px] text-slate-600 leading-relaxed max-w-2xl mx-auto">
            Static coding puzzles are broken in the age of LLMs. CodeFlight places candidates and
            students inside <strong className="font-semibold text-slate-800">real codebases</strong>,
            an isolated cloud IDE &amp; terminal, governed AI tooling, and a{" "}
            <strong className="font-semibold text-slate-800">real-time Gemini Live Voice Viva</strong>{" "}
            — scored objectively by a 3-Judge Google ADK Jury.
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
                  Plane A · Control &amp; Jury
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
                Author real-repo assessments with our Antigravity Studio Agent, govern candidate AI
                usage, preview exams in a separate tab, and inspect 3-Judge ADK Scorecards.
              </p>

              <ul className="space-y-2 text-xs text-slate-500">
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    Ingest GitHub repos, local project folders, or 15 pre-built industry &amp; CS templates
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    Configure prompt budgets, hidden tests, Voice Viva depth, and custom Agent Studio rubrics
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
                Enter your invite code to step into a zero-setup browser IDE with a real POSIX
                terminal, live Gemini Voice Host, governed AI assistant, and oral Voice Viva.
              </p>

              <ul className="space-y-2 text-xs text-slate-500">
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    Multi-tab Monaco editor, live git diffs, polyglot runtimes (Python, Node, Go, Java, C/C++)
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    Movable Gemini Live Voice Host for doubts &amp; real-time oral code defense Viva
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
            Why CodeFlight outperforms legacy coding tests.
          </h2>
          <p className="text-sm text-slate-600 leading-relaxed">
            Legacy platforms were designed before generative AI existed. CodeFlight is purpose-built
            from day one to measure authentic engineering skill, architectural judgment, and
            verifiable comprehension.
          </p>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl overflow-hidden shadow-[0_2px_10px_rgba(16,24,40,0.04)]">
          <div className="grid grid-cols-1 md:grid-cols-12 bg-slate-50/90 border-b border-[#e4e7ec] px-5 py-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            <div className="md:col-span-3">Dimension</div>
            <div className="md:col-span-4 hidden md:block">Traditional Platforms (LeetCode / HackerRank)</div>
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
            One platform built for both technical hiring and university exams.
          </h2>
          <p className="text-sm text-slate-600 leading-relaxed">
            Whether you&apos;re hiring Staff Engineers or grading 500 Computer Science capstones,
            CodeFlight scales rigorous hands-on evaluation with verifiable oral proof.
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
                  Hire engineers who can actually debug, ship &amp; govern AI.
                </h3>
                <p className="text-xs sm:text-[13px] text-slate-600 leading-relaxed mt-2">
                  Replace noisy whiteboard trivia and unproctored take-homes with realistic
                  production incidents tailored to your exact tech stack.
                </p>
              </div>

              <ul className="space-y-2.5 text-xs text-slate-700 pt-1">
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Role-Specific Real Repos:</strong>{" "}
                    SDE, Full-Stack, DevOps/IaC, Security, Data Engineering, QA &amp; MLOps tracks — or clone your own repository.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Measure AI Engineering Fluency:</strong>{" "}
                    Distinguish engineers who verify, scope, and critique AI patches from blind copy-pasters.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Committee-Ready Evidence:</strong>{" "}
                    Playable Voice Viva WAV recordings, full git diffs, hidden test verdicts, and calibrated Hire/No-Hire scorecards.
                  </span>
                </li>
              </ul>
            </div>

            <div className="pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-xs">
              <span className="text-slate-500 font-medium">Strict EVAL_MODE · Zero-leak sandboxes</span>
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
                  Restore academic integrity with automated Live Oral Vivas.
                </h3>
                <p className="text-xs sm:text-[13px] text-slate-600 leading-relaxed mt-2">
                  Solve the biggest crisis in modern computer science education: verifying whether
                  students genuinely understand the code they submit — at classroom scale.
                </p>
              </div>

              <ul className="space-y-2.5 text-xs text-slate-700 pt-1">
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Automated Oral Code Defense:</strong>{" "}
                    Gemini Live Technical Interviewer probes every student&apos;s own git diff aloud — catching uncomprehended submissions instantly.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Zero-Setup CS Lab Environments:</strong>{" "}
                    Pre-configured Python, C/C++, Java, Go, Node.js, and SQLite runtimes for DSA, OS, DBMS, and Software Capstone courses.
                  </span>
                </li>
                <li className="flex items-start gap-2.5">
                  <CheckCircle2 className="w-4 h-4 text-indigo-600 shrink-0 mt-0.5" />
                  <span>
                    <strong className="font-semibold text-slate-900">Practice Labs + Graded Exams:</strong>{" "}
                    Use PREP_MODE Socratic coaching for learning labs and locked-down EVAL_MODE for proctored midterms &amp; finals.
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

      {/* 4. MULTI-AGENT ARCHITECTURE SHOWCASE (Sleek Dark Contrast Band) */}
      <section
        id="architecture"
        className="scroll-mt-20 rounded-3xl bg-slate-950 text-white p-7 sm:p-10 border border-slate-800 shadow-[0_16px_48px_-12px_rgba(15,23,42,0.45)] space-y-8"
      >
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
          <div className="space-y-2 max-w-2xl">
            <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-400">
              <Bot className="w-3.5 h-3.5" />
              <span>Two-Plane Multi-Agent Architecture</span>
            </div>
            <h2 className="text-2xl sm:text-3xl font-semibold tracking-tight text-white">
              An entire engineering assessment team, orchestrated on Google Cloud Run.
            </h2>
            <p className="text-xs sm:text-sm text-slate-400 leading-relaxed">
              Every agent operates inside Plane A (Control &amp; Evaluation), strictly isolated from
              the candidate&apos;s Plane B POSIX workspace — zero leaked ground truth, zero exposed keys.
            </p>
          </div>

          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/5 border border-white/10 text-[11px] font-medium text-emerald-300 shrink-0 self-start md:self-auto">
            <Lock className="w-3.5 h-3.5" />
            <span>Fail-Closed EVAL_MODE · Firestore + GCS</span>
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
      </section>

      {/* 5. HOW CODEFLIGHT WORKS (4-STEP END-TO-END FLOW) */}
      <section id="how-it-works" className="scroll-mt-20 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
          <div className="space-y-1.5">
            <div className="text-[11px] font-semibold uppercase tracking-[0.1em] text-indigo-600">
              End-to-End Flow
            </div>
            <h2 className="text-2xl font-semibold tracking-tight text-slate-950">
              From real repository to defensible verdict in four steps.
            </h2>
          </div>
          <span className="text-xs text-slate-500 inline-flex items-center gap-1.5">
            <Terminal className="w-3.5 h-3.5 text-indigo-600" />
            <span>Zero local setup for organizers or candidates</span>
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

      {/* 6. BOTTOM CTA BANNER */}
      <section className="rounded-2xl bg-white border border-[#e4e7ec] p-7 sm:p-9 shadow-[0_2px_8px_rgba(16,24,40,0.04)] flex flex-col md:flex-row items-start md:items-center justify-between gap-6">
        <div className="space-y-1.5 max-w-xl">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-600">
            <ClipboardCheck className="w-4 h-4" />
            <span>Ready to evaluate real engineering skill?</span>
          </div>
          <h2 className="text-xl sm:text-2xl font-semibold tracking-tight text-slate-950">
            Launch an assessment in under 60 seconds.
          </h2>
          <p className="text-xs sm:text-sm text-slate-600">
            Open the Organizer Console to stage a live repository and preview the candidate
            experience side-by-side in a new tab.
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
        <span>Two-Plane Isolation · Gemini 4 Live Voice · Google ADK 3-Judge Jury</span>
      </div>
    </footer>
  </div>
);
