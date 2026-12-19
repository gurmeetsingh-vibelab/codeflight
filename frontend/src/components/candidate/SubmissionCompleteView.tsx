import React from "react";
import { ArrowLeft, CheckCircle2, KeyRound, ShieldCheck } from "lucide-react";

interface Props {
  organizationName: string;
  assessmentTitle: string;
  submittedAt?: string;
  isOrganizerPreview?: boolean;
  onJoinAnother: () => void;
  onReturnToOrganizer?: () => void;
}

export const SubmissionCompleteView: React.FC<Props> = ({
  organizationName,
  assessmentTitle,
  submittedAt,
  isOrganizerPreview = false,
  onJoinAnother,
  onReturnToOrganizer
}) => {
  const formattedTime = submittedAt
    ? new Date(submittedAt).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short"
      })
    : new Date().toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short"
      });

  return (
    <div className="min-h-screen bg-[#f4f6f9] flex items-center justify-center p-6">
      <div className="w-full max-w-lg bg-white border border-slate-200/80 rounded-2xl shadow-[0_8px_24px_-8px_rgba(15,23,42,0.08)] p-8 text-center space-y-6">
        <div className="w-12 h-12 rounded-2xl bg-emerald-50 border border-emerald-200/80 text-emerald-600 flex items-center justify-center mx-auto">
          <CheckCircle2 className="w-6 h-6" />
        </div>

        <div className="space-y-2">
          <span className="inline-flex items-center gap-1 px-3 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/80 text-[11px] font-semibold text-emerald-700">
            Submission Recorded
          </span>
          <h1 className="text-xl font-semibold tracking-tight text-slate-900">
            Assessment Submitted
          </h1>
          <p className="text-sm text-slate-600 leading-relaxed">
            Thank you for completing{" "}
            <span className="font-semibold text-slate-900">{assessmentTitle}</span>. Your final
            workspace changes and verification summary have been securely delivered to{" "}
            <span className="font-semibold text-slate-900">{organizationName}</span>.
          </p>
        </div>

        <div className="rounded-xl bg-[#f7f8fa] border border-slate-200/75 p-4 text-left space-y-2.5 text-xs">
          <div className="flex items-center justify-between gap-2 text-slate-600">
            <span className="text-slate-400">Organization</span>
            <span className="font-medium text-slate-800">{organizationName}</span>
          </div>
          <div className="flex items-center justify-between gap-2 text-slate-600">
            <span className="text-slate-400">Submitted At</span>
            <span className="font-mono text-[11px] text-slate-700">{formattedTime}</span>
          </div>
          <div className="pt-2 border-t border-slate-200/70 flex items-start gap-2 text-slate-500">
            <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
            <span className="leading-relaxed">
              Your submission is reviewed privately by the {organizationName} evaluation team. You
              may safely close this browser tab.
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
          <button
            type="button"
            onClick={onJoinAnother}
            className="px-4 py-2.5 rounded-xl border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold inline-flex items-center gap-1.5 transition"
          >
            <KeyRound className="w-3.5 h-3.5 text-slate-500" />
            Enter Another Invite Code
          </button>

          {isOrganizerPreview && onReturnToOrganizer && (
            <button
              type="button"
              onClick={onReturnToOrganizer}
              className="px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Return to Organizer Preview
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
