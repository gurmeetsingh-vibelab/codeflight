import React from "react";
import { Building2, TerminalSquare, ArrowRight, Check } from "lucide-react";

interface Props {
  onSelectOrganizer: () => void;
  onSelectCandidate: () => void;
}

export const PortalLanding: React.FC<Props> = ({ onSelectOrganizer, onSelectCandidate }) => (
  <div className="min-h-screen bg-[#f8f9fb] text-slate-900 flex flex-col">
    <header className="h-16 bg-white/95 backdrop-blur border-b border-[#e4e7ec] px-8 flex items-center justify-between sticky top-0 z-10">
      <div className="flex items-center gap-3">
        <div className="w-8 h-8 rounded-lg bg-slate-900 text-white font-bold flex items-center justify-center text-xs tracking-tight shadow-sm">
          CF
        </div>
        <div className="flex items-baseline gap-2.5">
          <span className="font-semibold text-[15px] tracking-tight text-slate-900">CodeFlight</span>
          <span className="text-xs text-slate-500">Engineering Evaluation</span>
        </div>
      </div>
    </header>

    <main className="flex-1 max-w-5xl w-full mx-auto px-6 py-16 flex flex-col justify-center">
      <div className="max-w-2xl space-y-4 mb-12">
        <h1 className="text-4xl sm:text-[42px] font-semibold tracking-tight text-slate-900 leading-[1.12]">
          Evaluate real-world engineering skill in the AI era.
        </h1>
        <p className="text-[15px] text-slate-600 leading-relaxed">
          Real codebases, browser developer workspaces, and transparent engineering reviews for
          hiring teams and universities.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <button
          onClick={onSelectOrganizer}
          className="group bg-white border border-[#e4e7ec] hover:border-slate-900 rounded-2xl p-7 text-left shadow-[0_1px_3px_rgba(16,24,40,0.05)] hover:shadow-[0_8px_24px_-6px_rgba(16,24,40,0.1)] transition-all flex flex-col justify-between"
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

            <ul className="space-y-1.5 text-xs text-slate-500">
              <li className="flex items-center gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                Launch tasks from starter projects, GitHub repositories, or blank workspaces
              </li>
              <li className="flex items-center gap-2">
                <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                Customize problem statements, AI assistant skills, and review criteria
              </li>
            </ul>
          </div>

          <div className="mt-7 pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-sm font-semibold text-slate-900">
            <span>Open Organizer Console</span>
            <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-1" />
          </div>
        </button>

        <button
          onClick={onSelectCandidate}
          className="group bg-white border border-[#e4e7ec] hover:border-indigo-600 rounded-2xl p-7 text-left shadow-[0_1px_3px_rgba(16,24,40,0.05)] hover:shadow-[0_8px_24px_-6px_rgba(79,70,229,0.12)] transition-all flex flex-col justify-between"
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
              Join with an invite code to code, debug, run tests, and build in a cloud workspace.
            </p>

            <ul className="space-y-1.5 text-xs text-slate-500">
              <li className="flex items-center gap-2">
                <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                Browser code editor, file explorer, diffs, and interactive terminal
              </li>
              <li className="flex items-center gap-2">
                <Check className="w-3.5 h-3.5 text-indigo-600 shrink-0" />
                Optional AI assistant and API access when configured by your organizer
              </li>
            </ul>
          </div>

          <div className="mt-7 pt-4 border-t border-[#f2f4f7] flex items-center justify-between text-sm font-semibold text-indigo-600">
            <span>Join with Invite Code</span>
            <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-1" />
          </div>
        </button>
      </div>
    </main>

    <footer className="border-t border-[#e4e7ec] bg-white/60 py-4 px-8">
      <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-3 text-[11px] text-slate-500">
        <span>CodeFlight · Engineering Evaluation Platform</span>
        <span>Real Codebases · Cloud Workspaces · Transparent Reviews</span>
      </div>
    </footer>
  </div>
);
