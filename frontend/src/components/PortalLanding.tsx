import React from "react";
import {
  ArrowRight,
  Building2,
  Check,
  ClipboardCheck,
  Code2,
  FileCheck2,
  FolderGit2,
  Layers,
  Terminal,
  TerminalSquare
} from "lucide-react";

interface Props {
  onSelectOrganizer: () => void;
  onSelectCandidate: () => void;
}

const CAPABILITIES = [
  { label: "14+ Languages", icon: Code2 },
  { label: "15 Industry & Academic Tracks", icon: Layers },
  { label: "Cloud IDE & Terminal", icon: Terminal },
  { label: "Evidence-Backed Scorecards", icon: ClipboardCheck }
] as const;

const WORKFLOW_STEPS = [
  {
    number: "01",
    title: "Stage & Author",
    description:
      "Load any repository, uploaded folder, or blank workspace and author realistic engineering scenarios.",
    icon: FolderGit2
  },
  {
    number: "02",
    title: "Solve in Cloud IDE",
    description:
      "Candidates debug, test, and collaborate in a real browser IDE & interactive terminal.",
    icon: TerminalSquare
  },
  {
    number: "03",
    title: "Review Evidence",
    description:
      "Inspect action traces, final diffs, hidden test results, and weighted scorecards.",
    icon: FileCheck2
  }
] as const;

export const PortalLanding: React.FC<Props> = ({ onSelectOrganizer, onSelectCandidate }) => (
  <div className="min-h-screen bg-[#f8f9fb] text-slate-900 flex flex-col">
    <header className="h-16 bg-white/90 backdrop-blur-md border-b border-[#e4e7ec] sticky top-0 z-20">
      <div className="max-w-5xl w-full h-full mx-auto px-6 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-8 h-8 rounded-lg bg-slate-900 text-white font-bold flex items-center justify-center text-xs tracking-tight shadow-sm shrink-0">
            CF
          </div>
          <div className="flex items-baseline gap-2 truncate">
            <span className="font-semibold text-[15px] tracking-tight text-slate-900">
              CodeFlight
            </span>
            <span className="text-slate-300 hidden sm:inline">·</span>
            <span className="text-xs text-slate-500 hidden sm:inline truncate">
              Engineering Evaluation
            </span>
          </div>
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

    <main className="flex-1 max-w-5xl w-full mx-auto px-6 py-12 sm:py-16 flex flex-col justify-center">
      {/* Executive Hero */}
      <section className="max-w-3xl mx-auto text-center space-y-5 mb-12">
        <div className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-white border border-[#e4e7ec] shadow-[0_1px_2px_rgba(16,24,40,0.03)] text-[11px] font-medium text-slate-600">
          <span className="w-1.5 h-1.5 rounded-full bg-indigo-600" />
          <span>Built for Engineering Hiring &amp; Universities</span>
        </div>

        <h1 className="text-4xl sm:text-[46px] font-semibold tracking-[-0.025em] text-slate-900 leading-[1.1]">
          Evaluate real-world engineering skill in the AI era.
        </h1>

        <p className="text-[15px] sm:text-base text-slate-600 leading-relaxed max-w-2xl mx-auto">
          Real codebases, cloud developer workspaces, and transparent engineering reviews built to
          measure how candidates debug, architect, and collaborate with modern AI tools.
        </p>

        {/* 4-Item Capability Strip */}
        <div className="flex flex-wrap items-center justify-center gap-2.5 pt-2">
          {CAPABILITIES.map(({ label, icon: Icon }) => (
            <div
              key={label}
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full bg-white border border-[#e4e7ec] shadow-[0_1px_2px_rgba(16,24,40,0.03)] text-xs font-medium text-slate-700"
            >
              <Icon className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
              <span>{label}</span>
            </div>
          ))}
        </div>
      </section>

      {/* Portal Selection Cards */}
      <section className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-12" aria-label="Portals">
        <button
          type="button"
          onClick={onSelectOrganizer}
          className="group bg-white border border-[#e4e7ec] hover:border-slate-900 rounded-2xl p-7 text-left shadow-[0_1px_3px_rgba(16,24,40,0.04)] hover:shadow-[0_12px_28px_-8px_rgba(15,23,42,0.10)] hover:-translate-y-0.5 transition-all duration-200 flex flex-col justify-between"
        >
          <div className="space-y-5">
            <div className="w-11 h-11 rounded-xl bg-slate-900 text-white flex items-center justify-center shadow-sm">
              <Building2 className="w-5 h-5" />
            </div>

            <div>
              <h2 className="text-lg font-semibold tracking-tight text-slate-900">
                Organizer Console
              </h2>
              <p className="text-xs font-medium text-indigo-600 mt-0.5">
                For Hiring Teams, Engineering Leaders &amp; Universities
              </p>
            </div>

            <p className="text-sm text-slate-600 leading-relaxed">
              Create assessments, configure AI assistance, and review candidate work, test outcomes,
              and code diffs in one place.
            </p>

            <ul className="space-y-2 text-xs text-slate-500">
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <span>
                  Upload project folders, clone GitHub repositories, or build from blank workspaces
                </span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <span>
                  Customize problem statements, AI assistant guardrails, and review criteria
                </span>
              </li>
            </ul>
          </div>

          <div className="mt-7 pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-sm font-semibold text-slate-900">
            <span>Open Organizer Console</span>
            <ArrowRight className="w-4 h-4 transition-transform duration-200 group-hover:translate-x-1" />
          </div>
        </button>

        <button
          type="button"
          onClick={onSelectCandidate}
          className="group bg-white border border-[#e4e7ec] hover:border-indigo-500 rounded-2xl p-7 text-left shadow-[0_1px_3px_rgba(16,24,40,0.04)] hover:shadow-[0_12px_28px_-8px_rgba(79,70,229,0.12)] hover:-translate-y-0.5 transition-all duration-200 flex flex-col justify-between"
        >
          <div className="space-y-5">
            <div className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-600 border border-indigo-100 flex items-center justify-center">
              <TerminalSquare className="w-5 h-5" />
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
              Join with an invite code to code, debug, run tests, and build working solutions in a
              dedicated cloud workspace.
            </p>

            <ul className="space-y-2 text-xs text-slate-500">
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0 mt-0.5" />
                <span>Browser code editor, file explorer, diffs, and interactive terminal</span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0 mt-0.5" />
                <span>Optional AI assistant and API access when configured by your organizer</span>
              </li>
            </ul>
          </div>

          <div className="mt-7 pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-sm font-semibold text-indigo-600">
            <span>Join with Invite Code</span>
            <ArrowRight className="w-4 h-4 transition-transform duration-200 group-hover:translate-x-1" />
          </div>
        </button>
      </section>

      {/* How CodeFlight Works */}
      <section className="space-y-4" aria-labelledby="how-codeflight-works">
        <div className="flex items-center justify-between gap-2">
          <h2
            id="how-codeflight-works"
            className="text-xs font-semibold uppercase tracking-[0.08em] text-slate-400"
          >
            How CodeFlight Works
          </h2>
          <span className="hidden sm:inline text-xs text-slate-400">
            From scenario authoring to evidence-backed review
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {WORKFLOW_STEPS.map(({ number, title, description, icon: Icon }) => (
            <div
              key={number}
              className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.03)] space-y-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[13px] font-semibold tracking-tight text-slate-900">
                  <span className="font-mono text-xs text-indigo-600">{number}</span>
                  <span className="text-slate-300 mx-1.5">·</span>
                  <span>{title}</span>
                </h3>
                <span className="w-7 h-7 rounded-lg bg-slate-50 border border-[#e4e7ec] text-slate-500 flex items-center justify-center shrink-0">
                  <Icon className="w-3.5 h-3.5" />
                </span>
              </div>
              <p className="text-xs text-slate-600 leading-relaxed">{description}</p>
            </div>
          ))}
        </div>
      </section>
    </main>

    <footer className="border-t border-[#e4e7ec] bg-white/70 py-4 px-6">
      <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-500">
        <span>CodeFlight · Engineering Evaluation Platform</span>
        <span>Real Codebases · Cloud Workspaces · Evidence-Backed Reviews</span>
      </div>
    </footer>
  </div>
);
