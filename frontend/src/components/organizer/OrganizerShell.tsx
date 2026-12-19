import React, { useEffect, useState } from "react";
import {
  LayoutGrid,
  PlusCircle,
  Users,
  Bot,
  ArrowLeft,
  Home,
  Play,
  ExternalLink,
  RefreshCw,
  Link2,
  Check,
  SlidersHorizontal,
  ShieldCheck,
  Briefcase,
  CheckCircle2,
  Activity,
  FolderCode,
  OctagonX,
  RotateCcw,
  Scale,
  Trash2,
  AlertCircle,
  X
} from "lucide-react";
import {
  deleteAssessment,
  deleteSession,
  listAssessments,
  listSubmissions,
  restartAssessment,
  restartSession,
  stopAssessment,
  stopSession
} from "../../api/organizerApi";
import { AssessmentItem, SubmissionRow } from "../../types/organizer";
import {
  formatDifficultyLabel,
  formatTaskTypeLabel,
  formatTrackLabel
} from "../../data/assessmentCatalog";
import { CreateAssessmentForm } from "./CreateAssessmentForm";
import { CandidateReportView } from "./CandidateReportView";
import { AiPolicyConsole } from "./AiPolicyConsole";
import { AgentStudioPanel } from "./AgentStudioPanel";
import { ScoringGuidelinesPanel } from "./ScoringGuidelinesPanel";
import { OrganizerWorkspaceStudio } from "./OrganizerWorkspaceStudio";
import { ConfirmDeleteModal, ConfirmStopModal, RestartTimerModal } from "./LifecycleModals";

interface Props {
  onExitToLanding: () => void;
  onPreviewCandidate: (inviteCode: string) => void;
}

type NavTab = "assessments" | "create" | "reviews" | "agents" | "scoring";

type LifecycleModalState =
  | { kind: "stop-assessment"; assessment: AssessmentItem }
  | { kind: "restart-assessment"; assessment: AssessmentItem }
  | { kind: "delete-assessment"; assessment: AssessmentItem }
  | { kind: "stop-session"; submission: SubmissionRow }
  | { kind: "restart-session"; submission: SubmissionRow; defaultMinutes: number }
  | { kind: "delete-session"; submission: SubmissionRow }
  | null;

export const OrganizerShell: React.FC<Props> = ({ onExitToLanding, onPreviewCandidate }) => {
  const [nav, setNav] = useState<NavTab>("assessments");
  const [assessments, setAssessments] = useState<AssessmentItem[]>([]);
  const [submissions, setSubmissions] = useState<SubmissionRow[]>([]);
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [editingAssessmentId, setEditingAssessmentId] = useState<string | null>(null);
  const [studioAssessmentId, setStudioAssessmentId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [copiedInviteId, setCopiedInviteId] = useState<string | null>(null);
  const [activeModal, setActiveModal] = useState<LifecycleModalState>(null);
  const [modalLoading, setModalLoading] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const showNotice = (type: "success" | "error", text: string) => {
    setNotice({ type, text });
    window.setTimeout(() => {
      setNotice((curr) => (curr?.text === text ? null : curr));
    }, 4000);
  };

  const closeModal = () => {
    if (modalLoading) return;
    setActiveModal(null);
    setModalError(null);
  };

  const refreshData = async () => {
    setLoading(true);
    try {
      const [a, s] = await Promise.all([listAssessments(), listSubmissions()]);
      setAssessments(a);
      setSubmissions(s);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refreshData().catch(console.error);
  }, []);

  const handleCopyInviteLink = (assessment: AssessmentItem) => {
    const link = `${window.location.origin}/?invite=${encodeURIComponent(assessment.invite_code)}`;
    navigator.clipboard.writeText(link);
    setCopiedInviteId(assessment.assessment_id);
    window.setTimeout(() => setCopiedInviteId(null), 1800);
  };

  const handleOpenSettingsFor = (assessmentId: string) => {
    setSelectedSessionId(null);
    setStudioAssessmentId(null);
    setEditingAssessmentId(assessmentId);
    setNav("assessments");
  };

  const handleOpenWorkspaceFor = (assessmentId: string) => {
    setSelectedSessionId(null);
    setEditingAssessmentId(null);
    setStudioAssessmentId(assessmentId);
    setNav("assessments");
  };

  const handleOpenScoringGuidelines = () => {
    setSelectedSessionId(null);
    setEditingAssessmentId(null);
    setStudioAssessmentId(null);
    setNav("scoring");
  };

  const editingAssessment = editingAssessmentId
    ? assessments.find((a) => a.assessment_id === editingAssessmentId) ?? null
    : null;

  const studioAssessment = studioAssessmentId
    ? assessments.find((a) => a.assessment_id === studioAssessmentId) ?? null
    : null;

  const handleAssessmentUpdated = (updated: AssessmentItem) => {
    setAssessments((prev) =>
      prev.map((a) => (a.assessment_id === updated.assessment_id ? { ...a, ...updated } : a))
    );
  };

  const handleAssessmentCreated = (created: AssessmentItem) => {
    setAssessments((prev) => {
      const exists = prev.some((a) => a.assessment_id === created.assessment_id);
      return exists
        ? prev.map((a) => (a.assessment_id === created.assessment_id ? { ...a, ...created } : a))
        : [created, ...prev];
    });
    setSelectedSessionId(null);
    setEditingAssessmentId(null);
    setNav("assessments");
    setStudioAssessmentId(created.assessment_id);
    refreshData().catch(console.error);
  };

  const handleConfirmStopAssessment = async (assessment: AssessmentItem) => {
    setModalLoading(true);
    setModalError(null);
    try {
      const res = await stopAssessment(assessment.assessment_id);
      handleAssessmentUpdated(res.assessment);
      setActiveModal(null);
      await refreshData();
      showNotice(
        "success",
        `Stopped "${assessment.title}"${
          res.stopped_sessions > 0
            ? ` and ended ${res.stopped_sessions} active candidate session${
                res.stopped_sessions === 1 ? "" : "s"
              }.`
            : "."
        }`
      );
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Failed to stop assessment.");
    } finally {
      setModalLoading(false);
    }
  };

  const handleConfirmRestartAssessment = async (
    assessment: AssessmentItem,
    timeLimitMinutes: number,
    reopenStoppedSessions: boolean
  ) => {
    setModalLoading(true);
    setModalError(null);
    try {
      const res = await restartAssessment(
        assessment.assessment_id,
        timeLimitMinutes,
        reopenStoppedSessions
      );
      handleAssessmentUpdated(res.assessment);
      setActiveModal(null);
      await refreshData();
      showNotice(
        "success",
        `Restarted "${assessment.title}" with a ${timeLimitMinutes}-minute timer${
          res.restarted_sessions > 0
            ? ` (${res.restarted_sessions} candidate session${
                res.restarted_sessions === 1 ? "" : "s"
              } updated).`
            : "."
        }`
      );
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Failed to restart assessment.");
    } finally {
      setModalLoading(false);
    }
  };

  const handleConfirmDeleteAssessment = async (
    assessment: AssessmentItem,
    cascadeSessions: boolean
  ) => {
    setModalLoading(true);
    setModalError(null);
    try {
      const res = await deleteAssessment(assessment.assessment_id, cascadeSessions);
      setAssessments((prev) => prev.filter((a) => a.assessment_id !== assessment.assessment_id));
      if (editingAssessmentId === assessment.assessment_id) setEditingAssessmentId(null);
      if (studioAssessmentId === assessment.assessment_id) setStudioAssessmentId(null);
      setActiveModal(null);
      await refreshData();
      showNotice(
        "success",
        `Deleted "${assessment.title}"${
          res.deleted_sessions > 0
            ? ` and ${res.deleted_sessions} linked candidate submission${
                res.deleted_sessions === 1 ? "" : "s"
              }.`
            : "."
        }`
      );
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Failed to delete assessment.");
    } finally {
      setModalLoading(false);
    }
  };

  const handleConfirmStopSession = async (submission: SubmissionRow) => {
    setModalLoading(true);
    setModalError(null);
    try {
      await stopSession(submission.session_id);
      setActiveModal(null);
      await refreshData();
      showNotice("success", `Stopped session for ${submission.candidate_name}.`);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Failed to stop session.");
    } finally {
      setModalLoading(false);
    }
  };

  const handleConfirmRestartSession = async (
    submission: SubmissionRow,
    timeLimitMinutes: number
  ) => {
    setModalLoading(true);
    setModalError(null);
    try {
      await restartSession(submission.session_id, timeLimitMinutes);
      setActiveModal(null);
      await refreshData();
      showNotice(
        "success",
        `Restarted session for ${submission.candidate_name} with a ${timeLimitMinutes}-minute timer.`
      );
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Failed to restart session.");
    } finally {
      setModalLoading(false);
    }
  };

  const handleConfirmDeleteSession = async (submission: SubmissionRow) => {
    setModalLoading(true);
    setModalError(null);
    try {
      await deleteSession(submission.session_id);
      setSubmissions((prev) => prev.filter((s) => s.session_id !== submission.session_id));
      if (selectedSessionId === submission.session_id) setSelectedSessionId(null);
      setActiveModal(null);
      await refreshData();
      showNotice("success", `Deleted submission for ${submission.candidate_name}.`);
    } catch (err) {
      setModalError(err instanceof Error ? err.message : "Failed to delete submission.");
    } finally {
      setModalLoading(false);
    }
  };

  const activeAssessmentCount = assessments.filter(
    (a) => (a.status ?? "ACTIVE") !== "STOPPED"
  ).length;
  const completedCount = submissions.filter((s) => s.status === "COMPLETED").length;
  const passedCount = submissions.filter((s) => s.passed === true).length;
  const passRate = completedCount > 0 ? Math.round((passedCount / completedCount) * 100) : null;

  const pageMeta = selectedSessionId
    ? {
        title: "Candidate Evaluation Report",
        subtitle: "Complete review breakdown, code-diff analysis, and session timeline."
      }
    : editingAssessment
    ? {
        title: "Assessment Settings",
        subtitle:
          "Configure AI assistant instructions, skill files, problem brief, and Gemini API access."
      }
    : nav === "assessments"
    ? {
        title: "Assessments Overview",
        subtitle: "Manage active engineering evaluation campaigns and share candidate invites."
      }
    : nav === "create"
    ? {
        title: "New Engineering Assessment",
        subtitle: "Configure repository source, role track, AI assistant, and candidate brief."
      }
    : nav === "agents"
    ? {
        title: "Platform Agents",
        subtitle:
          "Configure models, weights, system instructions, and skill files for setup and review agents."
      }
    : nav === "scoring"
    ? {
        title: "Scoring Guidelines & Calibration",
        subtitle:
          "Transparent scoring formulas, anti-inflation rules, university vs. industry bands, and Voice Viva policy."
      }
    : {
        title: "Candidate Reviews & Traces",
        subtitle: "Inspect candidate submissions, authorship ratios, and evaluation scorecards."
      };

  const navItems: Array<{
    id: NavTab;
    label: string;
    icon: React.ReactNode;
    badge?: string | number;
  }> = [
    {
      id: "assessments",
      label: "Assessments",
      icon: <LayoutGrid className="w-4 h-4" />,
      badge: assessments.length > 0 ? assessments.length : undefined
    },
    {
      id: "create",
      label: "Create Assessment",
      icon: <PlusCircle className="w-4 h-4" />
    },
    {
      id: "reviews",
      label: "Candidate Reviews",
      icon: <Users className="w-4 h-4" />,
      badge: submissions.length > 0 ? submissions.length : undefined
    },
    {
      id: "agents",
      label: "Agents",
      icon: <Bot className="w-4 h-4" />
    },
    {
      id: "scoring",
      label: "Scoring Guide",
      icon: <Scale className="w-4 h-4" />
    }
  ];

  if (studioAssessment) {
    return (
      <OrganizerWorkspaceStudio
        assessment={studioAssessment}
        onBack={() => {
          setStudioAssessmentId(null);
          refreshData().catch(console.error);
        }}
        onPreviewCandidate={onPreviewCandidate}
        onAssessmentUpdated={handleAssessmentUpdated}
      />
    );
  }

  return (
    <div className="min-h-screen bg-[#f8f9fb] text-slate-900 flex">
      {/* Sidebar (hidden when printing a report) */}
      <aside className="w-64 bg-white border-r border-[#e4e7ec] flex flex-col justify-between p-4 shrink-0 no-print">
        <div className="space-y-6">
          <button
            type="button"
            onClick={onExitToLanding}
            title="Back to CodeFlight Home"
            className="w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-xl text-left hover:bg-slate-50 transition group"
          >
            <div className="w-8 h-8 rounded-lg bg-slate-900 group-hover:bg-slate-800 text-white font-bold flex items-center justify-center text-xs tracking-tight shadow-sm transition shrink-0">
              CF
            </div>
            <div className="min-w-0">
              <div className="font-semibold text-sm leading-tight text-slate-900">CodeFlight</div>
              <div className="text-[11px] text-slate-500">Organizer Console</div>
            </div>
          </button>

          <div className="space-y-1">
            <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Workspace
            </div>
            <nav className="space-y-1 text-xs font-medium">
              {navItems.map((item) => {
                const active = !selectedSessionId && nav === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => {
                      setSelectedSessionId(null);
                      setEditingAssessmentId(null);
                      setNav(item.id);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-3 py-2.5 rounded-xl transition ${
                      active
                        ? "bg-slate-900 text-white font-semibold shadow-sm"
                        : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <span className={active ? "text-indigo-300" : "text-slate-400"}>
                        {item.icon}
                      </span>
                      {item.label}
                    </span>
                    {item.badge !== undefined && (
                      <span
                        className={`px-1.5 py-0.5 rounded-md font-mono text-[10px] ${
                          active
                            ? "bg-white/15 text-white"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {item.badge}
                      </span>
                    )}
                  </button>
                );
              })}
            </nav>
          </div>
        </div>

        <div className="space-y-3 pt-4 border-t border-[#f2f4f7]">
          <div className="px-3 py-2.5 rounded-xl bg-slate-50 border border-[#e4e7ec] flex items-center gap-2 text-[11px] text-slate-600">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
            <span className="leading-tight">Isolated Workspaces Active</span>
          </div>
          <button
            type="button"
            onClick={onExitToLanding}
            className="group w-full flex items-center justify-between gap-2 px-3 py-2 rounded-xl border border-transparent hover:border-[#e4e7ec] text-xs font-medium text-slate-600 hover:text-slate-900 hover:bg-slate-50 transition"
          >
            <span className="flex items-center gap-2">
              <Home className="w-3.5 h-3.5 text-slate-400 group-hover:text-slate-700 transition" />
              <span>Back to Home</span>
            </span>
            <ArrowLeft className="w-3.5 h-3.5 text-slate-400 group-hover:text-slate-700 group-hover:-translate-x-0.5 transition-all" />
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 px-8 py-7 overflow-y-auto print:p-0">
        <div className="max-w-6xl mx-auto space-y-6">
          <div className="flex flex-wrap items-start justify-between gap-4 pb-5 border-b border-[#e4e7ec] no-print">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                {pageMeta.title}
              </h1>
              <p className="text-xs text-slate-500 mt-1">{pageMeta.subtitle}</p>
            </div>
            <div className="flex items-center gap-2">
              {nav === "assessments" && !selectedSessionId && !editingAssessment && (
                <button
                  onClick={() => setNav("create")}
                  className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition shadow-sm"
                >
                  + New Assessment
                </button>
              )}
              <button
                onClick={refreshData}
                className="px-3.5 py-2 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 flex items-center gap-1.5 transition shadow-[0_1px_2px_rgba(16,24,40,0.04)]"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
              </button>
            </div>
          </div>

          {notice && (
            <div
              className={`rounded-xl border px-4 py-2.5 text-xs font-medium flex items-center justify-between gap-3 no-print ${
                notice.type === "error"
                  ? "bg-rose-50 border-rose-200 text-rose-700"
                  : "bg-emerald-50 border-emerald-200 text-emerald-800"
              }`}
            >
              <span className="flex items-center gap-2 min-w-0">
                {notice.type === "error" ? (
                  <AlertCircle className="w-4 h-4 shrink-0" />
                ) : (
                  <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600" />
                )}
                <span className="truncate">{notice.text}</span>
              </span>
              <button
                type="button"
                onClick={() => setNotice(null)}
                className="p-0.5 rounded hover:bg-black/5 shrink-0"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}

          {selectedSessionId ? (
            <CandidateReportView
              sessionId={selectedSessionId}
              onBack={() => setSelectedSessionId(null)}
              onDeleted={() => {
                setSelectedSessionId(null);
                setNav("reviews");
                refreshData().catch(console.error);
                showNotice("success", "Candidate submission deleted.");
              }}
            />
          ) : editingAssessment ? (
            <AiPolicyConsole
              assessment={editingAssessment}
              onBack={() => setEditingAssessmentId(null)}
              onAssessmentUpdated={handleAssessmentUpdated}
              onOpenScoringGuidelines={handleOpenScoringGuidelines}
            />
          ) : nav === "create" ? (
            <CreateAssessmentForm
              onCreated={handleAssessmentCreated}
              onPreviewCandidate={onPreviewCandidate}
              onOpenScoringGuidelines={handleOpenScoringGuidelines}
            />
          ) : nav === "agents" ? (
            <AgentStudioPanel />
          ) : nav === "scoring" ? (
            <ScoringGuidelinesPanel />
          ) : nav === "assessments" ? (
            <div className="space-y-6">
              {/* Executive KPI Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex items-start justify-between">
                  <div>
                    <div className="text-xs font-medium text-slate-500">Active Assessments</div>
                    <div className="text-2xl font-semibold tracking-tight text-slate-900 mt-1.5">
                      {activeAssessmentCount}
                    </div>
                    <div className="text-[11px] text-slate-400 mt-1">
                      {assessments.length === activeAssessmentCount
                        ? "Invite-ready evaluation campaigns"
                        : `${assessments.length} total (${
                            assessments.length - activeAssessmentCount
                          } stopped)`}
                    </div>
                  </div>
                  <div className="w-9 h-9 rounded-xl bg-slate-50 border border-[#e4e7ec] text-slate-600 flex items-center justify-center">
                    <Briefcase className="w-4 h-4" />
                  </div>
                </div>

                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex items-start justify-between">
                  <div>
                    <div className="text-xs font-medium text-slate-500">
                      Total Candidate Attempts
                    </div>
                    <div className="text-2xl font-semibold tracking-tight text-slate-900 mt-1.5">
                      {submissions.length}
                    </div>
                    <div className="text-[11px] text-slate-400 mt-1">
                      Isolated workspaces provisioned
                    </div>
                  </div>
                  <div className="w-9 h-9 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center">
                    <Activity className="w-4 h-4" />
                  </div>
                </div>

                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex items-start justify-between">
                  <div>
                    <div className="text-xs font-medium text-slate-500">Completed / Passed</div>
                    <div className="text-2xl font-semibold tracking-tight text-slate-900 mt-1.5 flex items-baseline gap-2">
                      <span>{completedCount}</span>
                      <span className="text-xs font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200/70 px-2 py-0.5 rounded-full">
                        {passedCount} passed{passRate !== null ? ` · ${passRate}%` : ""}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400 mt-1">
                      Automated multi-reviewer evaluations
                    </div>
                  </div>
                  <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-100 text-emerald-600 flex items-center justify-center">
                    <CheckCircle2 className="w-4 h-4" />
                  </div>
                </div>
              </div>

              {/* Assessments Table */}
              <div className="bg-white border border-[#e4e7ec] rounded-2xl overflow-hidden shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
                <div className="px-5 py-4 border-b border-[#e4e7ec] flex items-center justify-between">
                  <div>
                    <span className="text-sm font-semibold text-slate-900">Your Assessments</span>
                    <span className="ml-2 text-xs text-slate-400">({assessments.length})</span>
                  </div>
                </div>
                {assessments.length === 0 ? (
                  <div className="p-12 text-center space-y-3">
                    <p className="text-sm font-medium text-slate-700">No assessments created yet.</p>
                    <p className="text-xs text-slate-500 max-w-sm mx-auto">
                      Launch a realistic bug-fix, pipeline, or greenfield evaluation from any GitHub
                      repo, uploaded project folder, or blank workspace.
                    </p>
                    <button
                      onClick={() => setNav("create")}
                      className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold transition"
                    >
                      Create Your First Assessment
                    </button>
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-50/80 border-b border-[#e4e7ec] text-slate-500 uppercase text-[11px] tracking-wide">
                        <tr>
                          <th className="py-3 px-5 font-semibold">Assessment</th>
                          <th className="py-3 px-4 font-semibold">Track / Task</th>
                          <th className="py-3 px-4 font-semibold">AI & API</th>
                          <th className="py-3 px-4 font-semibold">Invite Code</th>
                          <th className="py-3 px-4 font-semibold">Candidates</th>
                          <th className="py-3 px-5 text-right font-semibold">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#f2f4f7]">
                        {assessments.map((a) => {
                          const isStopped = a.status === "STOPPED";
                          return (
                            <tr
                              key={a.assessment_id}
                              className="hover:bg-slate-50/70 transition-colors"
                            >
                              <td className="py-3.5 px-5">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="font-semibold text-slate-900">{a.title}</span>
                                  {isStopped ? (
                                    <span className="px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200/80 text-rose-700 text-[10px] font-semibold inline-flex items-center gap-1">
                                      <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                                      Stopped
                                    </span>
                                  ) : (
                                    <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200/80 text-emerald-700 text-[10px] font-semibold inline-flex items-center gap-1">
                                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                                      Active
                                    </span>
                                  )}
                                  {a.scenario_injected ? (
                                    <span className="px-1.5 py-0.5 rounded-full bg-indigo-50 border border-indigo-200/80 text-indigo-700 text-[10px] font-semibold">
                                      Scenario Ready
                                    </span>
                                  ) : a.staged_ready ? (
                                    <span className="px-1.5 py-0.5 rounded-full bg-sky-50 border border-sky-200/80 text-sky-700 text-[10px] font-semibold">
                                      Files Loaded
                                    </span>
                                  ) : null}
                                </div>
                                <div className="text-[11px] text-slate-500 mt-0.5">
                                  {a.organization_name} · {a.time_limit_minutes}m
                                </div>
                              </td>
                              <td className="py-3.5 px-4">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span className="px-2 py-0.5 rounded-md bg-slate-100 font-semibold text-slate-700 text-[10px]">
                                    {formatTrackLabel(a.role_track)}
                                  </span>
                                  {a.difficulty && (
                                    <span className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 font-medium text-[10px]">
                                      {formatDifficultyLabel(a.difficulty)}
                                    </span>
                                  )}
                                </div>
                                <div className="text-slate-500 text-[11px] mt-1">
                                  {formatTaskTypeLabel(a.task_type)}
                                </div>
                              </td>
                              <td className="py-3.5 px-4">
                                <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-medium">
                                  <span
                                    className={`px-2 py-0.5 rounded-full border ${
                                      a.ai_harness_enabled
                                        ? "bg-emerald-50 text-emerald-700 border-emerald-200/70"
                                        : "bg-slate-100 text-slate-500 border-slate-200"
                                    }`}
                                  >
                                    Chat {a.ai_harness_enabled ? "On" : "Off"}
                                  </span>
                                  <span
                                    className={`px-2 py-0.5 rounded-full border ${
                                      a.sandbox_gemini_api_enabled ?? true
                                        ? "bg-indigo-50 text-indigo-700 border-indigo-200/70"
                                        : "bg-slate-100 text-slate-500 border-slate-200"
                                    }`}
                                  >
                                    {a.sandbox_gemini_api_enabled ?? true
                                      ? a.candidate_api_key
                                        ? "Custom Key"
                                        : "API Enabled"
                                      : "API Off"}
                                  </span>
                                </div>
                              </td>
                              <td className="py-3.5 px-4">
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono font-semibold text-indigo-600 bg-indigo-50/70 px-2 py-0.5 rounded-md border border-indigo-100">
                                    {a.invite_code}
                                  </span>
                                  <button
                                    type="button"
                                    title="Copy Direct Invite Link"
                                    onClick={() => handleCopyInviteLink(a)}
                                    className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-400 hover:text-slate-800 transition"
                                  >
                                    {copiedInviteId === a.assessment_id ? (
                                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                                    ) : (
                                      <Link2 className="w-3.5 h-3.5" />
                                    )}
                                  </button>
                                </div>
                              </td>
                              <td className="py-3.5 px-4 text-slate-600 whitespace-nowrap">
                                <span className="font-medium text-slate-900">
                                  {a.candidate_count ?? 0}
                                </span>{" "}
                                joined ·{" "}
                                <span className="font-medium text-slate-900">
                                  {a.completed_count ?? 0}
                                </span>{" "}
                                submitted
                              </td>
                              <td className="py-3.5 px-5 text-right">
                                <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => handleOpenWorkspaceFor(a.assessment_id)}
                                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold inline-flex items-center gap-1 transition shadow-xs"
                                  >
                                    <FolderCode className="w-3 h-3 text-indigo-300" /> Open Workspace
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleOpenSettingsFor(a.assessment_id)}
                                    className="px-2.5 py-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 hover:border-slate-300 text-slate-700 font-medium inline-flex items-center gap-1 transition"
                                  >
                                    <SlidersHorizontal className="w-3 h-3 text-indigo-600" /> Settings
                                  </button>
                                  <button
                                    type="button"
                                    disabled={isStopped}
                                    title={
                                      isStopped
                                        ? "Assessment is stopped — restart to preview"
                                        : "Preview as Candidate"
                                    }
                                    onClick={() => onPreviewCandidate(a.invite_code)}
                                    className="px-2.5 py-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:border-slate-900 disabled:opacity-40 disabled:hover:border-[#e4e7ec] text-slate-900 font-semibold inline-flex items-center gap-1 transition"
                                  >
                                    <Play className="w-3 h-3" /> Preview
                                  </button>
                                  {!isStopped && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setModalError(null);
                                        setActiveModal({ kind: "stop-assessment", assessment: a });
                                      }}
                                      title="Stop assessment and end active sessions"
                                      className="px-2.5 py-1.5 rounded-lg border border-amber-200 bg-amber-50/60 hover:bg-amber-100/80 text-amber-800 font-semibold inline-flex items-center gap-1 transition"
                                    >
                                      <OctagonX className="w-3 h-3" /> Stop
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setModalError(null);
                                      setActiveModal({
                                        kind: "restart-assessment",
                                        assessment: a
                                      });
                                    }}
                                    title={
                                      isStopped
                                        ? "Restart assessment with a custom time limit"
                                        : "Restart or extend assessment timer"
                                    }
                                    className={`px-2.5 py-1.5 rounded-lg border font-semibold inline-flex items-center gap-1 transition ${
                                      isStopped
                                        ? "border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700"
                                        : "border-[#e4e7ec] bg-white hover:bg-slate-50 hover:border-slate-300 text-slate-700"
                                    }`}
                                  >
                                    <RotateCcw className="w-3 h-3" /> Restart
                                  </button>
                                  <button
                                    type="button"
                                    aria-label={`Delete ${a.title}`}
                                    title="Delete Assessment"
                                    onClick={() => {
                                      setModalError(null);
                                      setActiveModal({
                                        kind: "delete-assessment",
                                        assessment: a
                                      });
                                    }}
                                    className="p-1.5 rounded-lg border border-rose-200/80 bg-white hover:bg-rose-50 text-rose-600 transition"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="bg-white border border-[#e4e7ec] rounded-2xl overflow-hidden shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50/80 border-b border-[#e4e7ec] text-slate-500 uppercase text-[11px] tracking-wide">
                    <tr>
                      <th className="py-3 px-5 font-semibold">Candidate</th>
                      <th className="py-3 px-4 font-semibold">Assessment / Track</th>
                      <th className="py-3 px-4 font-semibold">Manual vs AI</th>
                      <th className="py-3 px-4 font-semibold">Score / Verdict</th>
                      <th className="py-3 px-5 text-right font-semibold">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#f2f4f7]">
                    {submissions.map((s) => {
                      const isActiveSession = s.status === "ACTIVE";
                      const isExpiredSession = s.status === "EXPIRED";
                      const linkedAssessment = assessments.find(
                        (a) => a.assessment_id === s.assessment_id
                      );
                      const defaultSessionMinutes = linkedAssessment?.time_limit_minutes ?? 60;

                      return (
                        <tr key={s.session_id} className="hover:bg-slate-50/70 transition-colors">
                          <td className="py-3.5 px-5">
                            <div className="font-semibold text-slate-900">{s.candidate_name}</div>
                            <div className="text-[11px] text-slate-500 mt-0.5">
                              {s.candidate_email}
                            </div>
                          </td>
                          <td className="py-3.5 px-4">
                            <div className="font-medium text-slate-800">{s.assessment_title}</div>
                            <div className="text-[11px] text-slate-500 uppercase font-mono mt-0.5">
                              {s.role_track} · {s.event_count} events
                            </div>
                          </td>
                          <td className="py-3.5 px-4">
                            <div className="flex items-center gap-2">
                              <div className="w-16 h-1.5 rounded-full bg-slate-100 overflow-hidden">
                                <div
                                  className="h-full bg-slate-900 rounded-full"
                                  style={{
                                    width: `${Math.round(s.human_authorship_ratio * 100)}%`
                                  }}
                                />
                              </div>
                              <span className="text-slate-700 font-medium">
                                {Math.round(s.human_authorship_ratio * 100)}% manual
                              </span>
                            </div>
                          </td>
                          <td className="py-3.5 px-4">
                            {s.overall_score !== null ? (
                              <div className="inline-flex items-center gap-2">
                                <span className="font-mono font-bold text-slate-900">
                                  {s.overall_score}/100
                                </span>
                                <span
                                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                                    s.passed
                                      ? "bg-emerald-50 text-emerald-700 border-emerald-200/80"
                                      : "bg-rose-50 text-rose-700 border-rose-200/80"
                                  }`}
                                >
                                  {s.recommendation}
                                </span>
                              </div>
                            ) : isActiveSession ? (
                              <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold inline-flex items-center gap-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                                ACTIVE
                              </span>
                            ) : isExpiredSession ? (
                              <span className="px-2 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-700 text-[10px] font-semibold inline-flex items-center gap-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                                STOPPED
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-700 text-[10px] font-semibold">
                                {s.status}
                              </span>
                            )}
                          </td>
                          <td className="py-3.5 px-5 text-right">
                            <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                              {isActiveSession && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setModalError(null);
                                    setActiveModal({ kind: "stop-session", submission: s });
                                  }}
                                  title="Stop candidate session immediately"
                                  className="px-2.5 py-1.5 rounded-lg border border-amber-200 bg-amber-50/60 hover:bg-amber-100/80 text-amber-800 font-semibold inline-flex items-center gap-1 transition"
                                >
                                  <OctagonX className="w-3 h-3" /> Stop
                                </button>
                              )}
                              {(isExpiredSession || isActiveSession) && (
                                <button
                                  type="button"
                                  onClick={() => {
                                    setModalError(null);
                                    setActiveModal({
                                      kind: "restart-session",
                                      submission: s,
                                      defaultMinutes: defaultSessionMinutes
                                    });
                                  }}
                                  title={
                                    isExpiredSession
                                      ? "Restart session with a custom time limit"
                                      : "Reset session timer with custom minutes"
                                  }
                                  className={`px-2.5 py-1.5 rounded-lg border font-semibold inline-flex items-center gap-1 transition ${
                                    isExpiredSession
                                      ? "border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-700"
                                      : "border-[#e4e7ec] bg-white hover:bg-slate-50 hover:border-slate-300 text-slate-700"
                                  }`}
                                >
                                  <RotateCcw className="w-3 h-3" /> Restart
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => setSelectedSessionId(s.session_id)}
                                className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
                              >
                                Inspect Trace <ExternalLink className="w-3 h-3" />
                              </button>
                              <button
                                type="button"
                                aria-label={`Delete submission for ${s.candidate_name}`}
                                title="Delete Submission"
                                onClick={() => {
                                  setModalError(null);
                                  setActiveModal({ kind: "delete-session", submission: s });
                                }}
                                className="p-1.5 rounded-lg border border-rose-200/80 bg-white hover:bg-rose-50 text-rose-600 transition"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                    {submissions.length === 0 && (
                      <tr>
                        <td colSpan={5} className="py-12 text-center text-slate-400">
                          No candidate submissions yet. Create an assessment and share its invite
                          code.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </main>

      {/* Assessment & Session Lifecycle Modals */}
      <ConfirmStopModal
        open={activeModal?.kind === "stop-assessment"}
        title="Stop Assessment?"
        description={
          activeModal?.kind === "stop-assessment"
            ? `Stop "${activeModal.assessment.title}" immediately? New candidates will no longer be able to join using invite code ${activeModal.assessment.invite_code}.`
            : ""
        }
        consequence="Any currently active candidate sessions for this assessment will be ended immediately. You can restart the assessment later with a new time limit."
        confirmLabel="Stop Assessment"
        loading={modalLoading}
        error={modalError}
        onCancel={closeModal}
        onConfirm={() => {
          if (activeModal?.kind === "stop-assessment") {
            return handleConfirmStopAssessment(activeModal.assessment);
          }
        }}
      />

      <RestartTimerModal
        open={activeModal?.kind === "restart-assessment"}
        title="Restart Assessment"
        subtitle={
          activeModal?.kind === "restart-assessment" ? activeModal.assessment.title : undefined
        }
        description="Set a new wall-clock time limit and re-activate this assessment for candidate joins."
        defaultMinutes={
          activeModal?.kind === "restart-assessment"
            ? activeModal.assessment.time_limit_minutes || 60
            : 60
        }
        showReopenToggle
        defaultReopenStopped
        confirmLabel="Restart Assessment"
        loading={modalLoading}
        error={modalError}
        onCancel={closeModal}
        onConfirm={(minutes, reopenStopped) => {
          if (activeModal?.kind === "restart-assessment") {
            return handleConfirmRestartAssessment(activeModal.assessment, minutes, reopenStopped);
          }
        }}
      />

      <ConfirmDeleteModal
        open={activeModal?.kind === "delete-assessment"}
        title="Delete Assessment?"
        description={
          activeModal?.kind === "delete-assessment"
            ? `Permanently delete "${activeModal.assessment.title}" and its staged workspace files.`
            : ""
        }
        consequence="This action cannot be undone. The invite code will immediately stop working."
        checkboxLabel="Also delete linked candidate submissions"
        checkboxDescription={
          activeModal?.kind === "delete-assessment" &&
          (activeModal.assessment.candidate_count ?? 0) > 0
            ? `Removes ${activeModal.assessment.candidate_count} linked candidate session${
                activeModal.assessment.candidate_count === 1 ? "" : "s"
              }, workspaces, and scorecards.`
            : "Removes any candidate sessions, traces, and scorecards associated with this assessment."
        }
        checkboxDefaultChecked
        confirmLabel="Delete Assessment"
        loading={modalLoading}
        error={modalError}
        onCancel={closeModal}
        onConfirm={(cascade) => {
          if (activeModal?.kind === "delete-assessment") {
            return handleConfirmDeleteAssessment(activeModal.assessment, cascade);
          }
        }}
      />

      <ConfirmStopModal
        open={activeModal?.kind === "stop-session"}
        title="Stop Candidate Session?"
        description={
          activeModal?.kind === "stop-session"
            ? `End the active session for ${activeModal.submission.candidate_name} (${activeModal.submission.assessment_title}) now?`
            : ""
        }
        consequence="The session timer will expire immediately. You can reopen it later using Restart."
        confirmLabel="Stop Session"
        loading={modalLoading}
        error={modalError}
        onCancel={closeModal}
        onConfirm={() => {
          if (activeModal?.kind === "stop-session") {
            return handleConfirmStopSession(activeModal.submission);
          }
        }}
      />

      <RestartTimerModal
        open={activeModal?.kind === "restart-session"}
        title="Restart Candidate Session"
        subtitle={
          activeModal?.kind === "restart-session"
            ? `${activeModal.submission.candidate_name} · ${activeModal.submission.assessment_title}`
            : undefined
        }
        description="Set a fresh time limit (in minutes) to reopen or extend this candidate's workspace."
        defaultMinutes={
          activeModal?.kind === "restart-session" ? activeModal.defaultMinutes : 60
        }
        showReopenToggle={false}
        confirmLabel="Restart Session"
        loading={modalLoading}
        error={modalError}
        onCancel={closeModal}
        onConfirm={(minutes) => {
          if (activeModal?.kind === "restart-session") {
            return handleConfirmRestartSession(activeModal.submission, minutes);
          }
        }}
      />

      <ConfirmDeleteModal
        open={activeModal?.kind === "delete-session"}
        title="Delete Candidate Submission?"
        description={
          activeModal?.kind === "delete-session"
            ? `Permanently delete the submission for ${activeModal.submission.candidate_name} (${activeModal.submission.assessment_title}).`
            : ""
        }
        consequence="This removes the candidate's workspace directory, action trace, code diff, and evaluation verdict permanently."
        confirmLabel="Delete Submission"
        loading={modalLoading}
        error={modalError}
        onCancel={closeModal}
        onConfirm={() => {
          if (activeModal?.kind === "delete-session") {
            return handleConfirmDeleteSession(activeModal.submission);
          }
        }}
      />
    </div>
  );
};
