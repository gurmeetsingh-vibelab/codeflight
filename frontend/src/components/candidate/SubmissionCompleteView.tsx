import React from "react";
import { CheckCircle2, Building2, Home, ShieldCheck } from "lucide-react";

interface Props {
  organizationName: string;
  assessmentTitle: string;
  onGoHome: () => void;
  onOpenOrganizer: () => void;
}

export const SubmissionCompleteView: React.FC<Props> = ({
  organizationName,
  assessmentTitle,
  onGoHome,
  onOpenOrganizer
}) => (
  <div className="min-h-screen bg-[#f8f9fb] flex items-center justify-center p-6">
    <div className="w-full max-w-lg bg-white border border-[#e4e7ec] rounded-2xl shadow-[0_4px_16px_-4px_rgba(16,24,40,0.08)] p-8 text-center space-y-6">
      <div className="w-12 h-12 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-600 flex items-center justify-center mx-auto">
        <CheckCircle2 className="w-6 h-6" />
      </div>

      <div className="space-y-2">
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/80 text-[11px] font-semibold text-emerald-700">
          Submission Verified
        </span>
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">
          Assessment Submitted
        </h1>
        <p className="text-sm text-slate-600 leading-relaxed">
          Your workspace changes, verification results, and engineering trace for{" "}
          <span className="font-semibold text-slate-900">{assessmentTitle}</span> have been securely
          delivered to <span className="font-semibold text-slate-900">{organizationName}</span>.
        </p>
      </div>

      <div className="p-3.5 rounded-xl bg-slate-50 border border-[#e4e7ec] text-xs text-slate-500 flex items-center justify-center gap-2">
        <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
        <span>
          Your evaluation report is reviewed privately by the organizer team. You may now close this
          window.
        </span>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
        <button
          onClick={onGoHome}
          className="px-4 py-2.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold flex items-center gap-1.5 transition"
        >
          <Home className="w-3.5 h-3.5" /> Portal Home
        </button>
        <button
          onClick={onOpenOrganizer}
          className="px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold flex items-center gap-1.5 transition shadow-sm"
        >
          <Building2 className="w-3.5 h-3.5" /> View in Organizer Console
        </button>
      </div>
    </div>
  </div>
);
