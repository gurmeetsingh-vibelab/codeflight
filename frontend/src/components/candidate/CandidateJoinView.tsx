import React, { useState } from "react";
import { ArrowLeft, ArrowRight, KeyRound, Lock, ShieldCheck } from "lucide-react";
import { joinAssessment } from "../../api/organizerApi";
import { AssessmentItem } from "../../types/organizer";
import { IncidentTicket, SessionConfig } from "../../types/schemas";

interface Props {
  initialInviteCode?: string;
  onBack: () => void;
  onJoined: (session: SessionConfig, ticket: IncidentTicket, assessment: AssessmentItem) => void;
}

export const CandidateJoinView: React.FC<Props> = ({ initialInviteCode = "", onBack, onJoined }) => {
  const [inviteCode, setInviteCode] = useState(initialInviteCode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await joinAssessment(inviteCode, name, email);
      onJoined(res.session, res.incident_ticket, res.assessment);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not join assessment");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#f8f9fb] flex flex-col">
      <header className="h-16 bg-white border-b border-[#e4e7ec] px-8 flex items-center justify-between">
        <button
          onClick={onBack}
          className="text-xs font-medium text-slate-600 hover:text-slate-900 flex items-center gap-1.5 transition"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to Portals
        </button>
        <span className="text-xs text-slate-500 flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-50 border border-[#e4e7ec]">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" /> Isolated Candidate Sandbox
        </span>
      </header>

      <main className="flex-1 flex items-center justify-center p-6">
        <form
          onSubmit={handleJoin}
          className="w-full max-w-md bg-white border border-[#e4e7ec] rounded-2xl shadow-[0_4px_16px_-4px_rgba(16,24,40,0.08)] p-8 space-y-6"
        >
          <div className="space-y-1.5">
            <div className="w-11 h-11 rounded-xl bg-indigo-50 text-indigo-600 border border-indigo-100 flex items-center justify-center mb-3">
              <KeyRound className="w-5 h-5" />
            </div>
            <h1 className="text-xl font-semibold tracking-tight text-slate-900">
              Start Engineering Assessment
            </h1>
            <p className="text-xs text-slate-500 leading-relaxed">
              Enter the invite code shared by your company or university to provision your dedicated
              engineering workspace.
            </p>
          </div>

          <div className="space-y-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">Invite Code</label>
              <input
                required
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value.toUpperCase())}
                placeholder="CF-XXXXXX"
                className="saas-input w-full px-3.5 py-2.5 rounded-xl bg-slate-50/50 font-mono text-sm tracking-widest text-slate-900 focus:bg-white"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">Full Name</label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Jane Doe"
                className="saas-input w-full px-3.5 py-2.5 rounded-xl bg-slate-50/50 text-sm text-slate-900 focus:bg-white"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">
                Email or Student Roll ID
              </label>
              <input
                required
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="jane@university.edu"
                className="saas-input w-full px-3.5 py-2.5 rounded-xl bg-slate-50/50 text-sm text-slate-900 focus:bg-white"
              />
            </div>
          </div>

          {error && (
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-sm font-semibold flex items-center justify-center gap-2 transition shadow-sm"
          >
            {loading ? "Provisioning Isolated Sandbox..." : "Enter Workspace"}
            <ArrowRight className="w-4 h-4" />
          </button>

          <div className="pt-2 border-t border-[#f2f4f7] flex items-center justify-center gap-1.5 text-[11px] text-slate-400">
            <Lock className="w-3 h-3" /> Timed evaluation session · Activity recorded for review
          </div>
        </form>
      </main>
    </div>
  );
};
