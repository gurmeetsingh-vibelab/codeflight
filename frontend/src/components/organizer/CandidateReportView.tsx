import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  Award,
  Briefcase,
  CheckCircle2,
  XCircle,
  Sparkles,
  User,
  Terminal,
  FileDiff,
  Download,
  GraduationCap,
  Printer,
  Scale,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  Layers,
  ThumbsUp,
  Trash2,
  Monitor,
  Mic
} from "lucide-react";
import {
  deleteSession,
  exportGovernanceReportUrl,
  getOrganizerReport,
  getScreenObservations,
  getVoiceVivaSummary
} from "../../api/organizerApi";
import {
  OrganizerReport,
  ScreenObservationSummary,
  TimelineEvent,
  VoiceVivaSummary
} from "../../types/organizer";
import { ConfirmDeleteModal } from "./LifecycleModals";
import { ScreenObservationTab } from "./ScreenObservationTab";
import { VoiceVivaReportTab } from "./VoiceVivaReportTab";

interface Props {
  sessionId: string;
  onBack: () => void;
  onDeleted?: () => void;
}

type ReportTab = "trace" | "diff" | "code_diff" | "screen" | "voice" | "jury";
type TraceFilter = "all" | "files" | "edits" | "terminal" | "ai" | "hypotheses" | "multimodal";

function matchesTraceFilter(evt: TimelineEvent, filter: TraceFilter): boolean {
  if (filter === "all") return true;
  const type = evt.event_type.toUpperCase();
  if (filter === "files") {
    return (
      type.includes("FILE_READ") ||
      type.includes("FILE_CREATE") ||
      type.includes("FILE_DELETE") ||
      type.includes("FOLDER")
    );
  }
  if (filter === "edits") {
    return type.includes("EDIT") || type.includes("DIFF");
  }
  if (filter === "terminal") {
    return type.includes("TERMINAL") || type.includes("TEST");
  }
  if (filter === "ai") {
    return type.includes("AI_") || type.includes("AGENT") || evt.actor === "CUSTOM_AGENT_SCRIPT";
  }
  if (filter === "hypotheses") {
    return type.includes("HYPOTHESIS");
  }
  if (filter === "multimodal") {
    return type === "SCREEN_OBSERVATION" || type === "VOICE_RESPONSE";
  }
  return true;
}

function renderTraceEventBadge(evt: TimelineEvent): React.ReactNode {
  const type = evt.event_type.toUpperCase();
  if (type === "SCREEN_OBSERVATION") {
    const focus = typeof evt.payload.focus_state === "string" ? evt.payload.focus_state : "";
    const tone =
      focus === "EXTERNAL_AI_DETECTED"
        ? "bg-rose-50 border-rose-200 text-rose-700"
        : focus === "OFF_TASK" || focus === "IDLE"
        ? "bg-amber-50 border-amber-200 text-amber-800"
        : "bg-sky-50 border-sky-200 text-sky-700";
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border font-mono text-[11px] font-semibold ${tone}`}
      >
        <Monitor className="w-3 h-3 shrink-0" />
        SCREEN_OBSERVATION
      </span>
    );
  }
  if (type === "VOICE_RESPONSE") {
    return (
      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md border bg-violet-50 border-violet-200 text-violet-700 font-mono text-[11px] font-semibold">
        <Mic className="w-3 h-3 shrink-0" />
        VOICE_RESPONSE
      </span>
    );
  }
  return <span className="font-mono font-semibold text-slate-800">{evt.event_type}</span>;
}

function renderTraceDetails(evt: TimelineEvent): React.ReactNode {
  const type = evt.event_type.toUpperCase();
  if (type === "SCREEN_OBSERVATION") {
    const focus = typeof evt.payload.focus_state === "string" ? evt.payload.focus_state : null;
    const summary =
      typeof evt.payload.activity_summary === "string" ? evt.payload.activity_summary : "";
    const activeFile =
      typeof evt.payload.active_file === "string" ? evt.payload.active_file : null;
    const flags = Array.isArray(evt.payload.integrity_flags)
      ? (evt.payload.integrity_flags as string[])
      : [];
    return (
      <div className="space-y-1 font-sans">
        <div className="flex flex-wrap items-center gap-1.5">
          {focus && (
            <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-mono text-[10px] font-semibold">
              {focus}
            </span>
          )}
          {activeFile && (
            <span className="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 font-mono text-[10px]">
              {activeFile}
            </span>
          )}
          {Boolean(evt.payload.has_frame_image) && (
            <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 font-mono text-[10px]">
              keyframe
            </span>
          )}
          {flags.length > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-800 text-[10px] font-medium">
              {flags.length} flag{flags.length === 1 ? "" : "s"}
            </span>
          )}
        </div>
        {summary ? (
          <div className="text-xs text-slate-700 leading-relaxed">{summary}</div>
        ) : (
          <div className="font-mono text-[11px] text-slate-600 break-all">
            {JSON.stringify(evt.payload)}
          </div>
        )}
      </div>
    );
  }
  if (type === "VOICE_RESPONSE") {
    const qIdx =
      typeof evt.payload.question_index === "number" ? evt.payload.question_index + 1 : null;
    const qText = typeof evt.payload.question_text === "string" ? evt.payload.question_text : "";
    const excerpt =
      typeof evt.payload.transcript_excerpt === "string" ? evt.payload.transcript_excerpt : "";
    const score =
      typeof evt.payload.overall_score === "number"
        ? Math.round(evt.payload.overall_score)
        : null;
    return (
      <div className="space-y-1 font-sans">
        <div className="flex flex-wrap items-center gap-1.5">
          {qIdx !== null && (
            <span className="px-1.5 py-0.5 rounded bg-violet-50 border border-violet-200 text-violet-700 font-mono text-[10px] font-semibold">
              Q{qIdx}
            </span>
          )}
          {score !== null && (
            <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 font-mono text-[10px] font-semibold">
              {score}/100
            </span>
          )}
          {Boolean(evt.payload.has_audio) && (
            <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 font-mono text-[10px]">
              audio recorded
            </span>
          )}
          {qText && <span className="text-xs font-medium text-slate-800">{qText}</span>}
        </div>
        {excerpt && (
          <div className="text-[11px] text-slate-600 leading-relaxed">&ldquo;{excerpt}&rdquo;</div>
        )}
      </div>
    );
  }
  return <span className="font-mono text-[11px] text-slate-700 break-all">{JSON.stringify(evt.payload)}</span>;
}

const WEIGHT_META: Record<
  string,
  { label: string; dotClass: string; barClass: string; textClass: string }
> = {
  patch_and_tests: {
    label: "Patch & Tests",
    dotClass: "bg-emerald-500",
    barClass: "bg-emerald-500",
    textClass: "text-emerald-700"
  },
  root_cause: {
    label: "Root Cause",
    dotClass: "bg-indigo-500",
    barClass: "bg-indigo-500",
    textClass: "text-indigo-700"
  },
  ai_collab: {
    label: "AI Collab",
    dotClass: "bg-sky-500",
    barClass: "bg-sky-500",
    textClass: "text-sky-700"
  },
  voice_viva: {
    label: "Voice Viva",
    dotClass: "bg-violet-500",
    barClass: "bg-violet-500",
    textClass: "text-violet-700"
  }
};

function getWeightEntries(weights: Record<string, number> | undefined) {
  if (!weights) return [];
  const preferredOrder = ["patch_and_tests", "root_cause", "ai_collab", "voice_viva"];
  const keys = [
    ...preferredOrder.filter((k) => k in weights),
    ...Object.keys(weights).filter((k) => !preferredOrder.includes(k))
  ];
  return keys.map((key) => {
    const raw = weights[key] ?? 0;
    const pct = Math.round(raw <= 1 ? raw * 100 : raw);
    const meta = WEIGHT_META[key] ?? {
      label: key.replace(/_/g, " "),
      dotClass: "bg-slate-400",
      barClass: "bg-slate-400",
      textClass: "text-slate-700"
    };
    return { key, pct, ...meta };
  });
}

export const CandidateReportView: React.FC<Props> = ({ sessionId, onBack, onDeleted }) => {
  const [report, setReport] = useState<OrganizerReport | null>(null);
  const [tab, setTab] = useState<ReportTab>("trace");
  const [traceFilter, setTraceFilter] = useState<TraceFilter>("all");
  const [error, setError] = useState<string | null>(null);
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const [fetchedScreenSummary, setFetchedScreenSummary] =
    useState<ScreenObservationSummary | null>(null);
  const [screenLoading, setScreenLoading] = useState(false);
  const [screenError, setScreenError] = useState<string | null>(null);

  const [fetchedVoiceSummary, setFetchedVoiceSummary] = useState<VoiceVivaSummary | null>(null);
  const [voiceLoading, setVoiceLoading] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);

  useEffect(() => {
    setReport(null);
    setError(null);
    setFetchedScreenSummary(null);
    setFetchedVoiceSummary(null);
    setScreenError(null);
    setVoiceError(null);
    getOrganizerReport(sessionId)
      .then(setReport)
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load report"));
  }, [sessionId]);

  useEffect(() => {
    if (!report) return;
    let cancelled = false;

    if (!report.screen_observations) {
      setScreenLoading(true);
      setScreenError(null);
      getScreenObservations(sessionId)
        .then((data) => {
          if (!cancelled) setFetchedScreenSummary(data);
        })
        .catch((e) => {
          if (!cancelled) {
            setScreenError(
              e instanceof Error ? e.message : "Failed to load screen observations"
            );
          }
        })
        .finally(() => {
          if (!cancelled) setScreenLoading(false);
        });
    }

    if (!report.voice_viva) {
      setVoiceLoading(true);
      setVoiceError(null);
      getVoiceVivaSummary(sessionId)
        .then((data) => {
          if (!cancelled) setFetchedVoiceSummary(data);
        })
        .catch((e) => {
          if (!cancelled) {
            setVoiceError(e instanceof Error ? e.message : "Failed to load Voice Viva summary");
          }
        })
        .finally(() => {
          if (!cancelled) setVoiceLoading(false);
        });
    }

    return () => {
      cancelled = true;
    };
  }, [report, sessionId]);

  const timeline = report?.timeline ?? [];

  const filteredTimeline = useMemo(
    () => timeline.filter((evt) => matchesTraceFilter(evt, traceFilter)),
    [timeline, traceFilter]
  );

  const filterCounts = useMemo(() => {
    const keys: TraceFilter[] = [
      "all",
      "files",
      "edits",
      "terminal",
      "ai",
      "hypotheses",
      "multimodal"
    ];
    return keys.reduce<Record<TraceFilter, number>>((acc, key) => {
      acc[key] = timeline.filter((evt) => matchesTraceFilter(evt, key)).length;
      return acc;
    }, {} as Record<TraceFilter, number>);
  }, [timeline]);

  if (error) {
    return (
      <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-sm">
        {error}
      </div>
    );
  }
  if (!report) {
    return (
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-8 text-sm text-slate-500 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        Loading full candidate evaluation trace...
      </div>
    );
  }

  const {
    session,
    verdict,
    execution_metrics: exec,
    ai_collab_metrics: ai,
    final_diff,
    ground_truth
  } = report;

  const codeDiffReview = verdict?.code_diff_review ?? report.code_diff_review ?? null;
  const governanceAudit = verdict?.governance_audit ?? report.governance_audit ?? null;
  const scoringBreakdown = verdict?.scoring_breakdown ?? report.scoring_breakdown ?? null;
  const screenObservations = report.screen_observations ?? fetchedScreenSummary;
  const voiceViva = report.voice_viva ?? fetchedVoiceSummary;
  const appliedWeightEntries = getWeightEntries(scoringBreakdown?.applied_weights);
  const weightFormulaParts = appliedWeightEntries
    .filter((w) => w.pct > 0)
    .map((w) => `${w.label} ${w.pct}%`);

  const humanPct = Math.round(exec.human_authorship_ratio * 100);
  const aiPct = 100 - humanPct;
  const exportUrl = exportGovernanceReportUrl(sessionId);

  const traceFilterOptions: Array<{ id: TraceFilter; label: string }> = [
    { id: "all", label: "All" },
    { id: "files", label: "Files" },
    { id: "edits", label: "Edits" },
    { id: "terminal", label: "Terminal" },
    { id: "ai", label: "AI" },
    { id: "hypotheses", label: "Hypotheses" },
    { id: "multimodal", label: "Screen & Voice" }
  ];

  const handleConfirmDelete = async () => {
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteSession(sessionId);
      setDeleteModalOpen(false);
      if (onDeleted) {
        onDeleted();
      } else {
        onBack();
      }
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : "Failed to delete submission.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Top Action Strip (hidden on print) */}
      <div className="flex flex-wrap items-center justify-between gap-3 no-print">
        <button
          onClick={onBack}
          className="text-xs font-medium text-slate-600 hover:text-slate-900 flex items-center gap-1.5 transition"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to Candidate Reviews
        </button>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => window.print()}
            className="px-3.5 py-2 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 inline-flex items-center gap-1.5 transition shadow-[0_1px_2px_rgba(16,24,40,0.04)]"
          >
            <Printer className="w-3.5 h-3.5" /> Print Report
          </button>
          <a
            href={exportUrl}
            download={`codeflight-report-${sessionId}.json`}
            className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
          >
            <Download className="w-3.5 h-3.5" /> Export JSON Report
          </a>
          <button
            type="button"
            onClick={() => {
              setDeleteError(null);
              setDeleteModalOpen(true);
            }}
            className="px-3.5 py-2 rounded-xl border border-rose-200 bg-white hover:bg-rose-50 text-xs font-semibold text-rose-700 inline-flex items-center gap-1.5 transition shadow-[0_1px_2px_rgba(16,24,40,0.04)]"
          >
            <Trash2 className="w-3.5 h-3.5" /> Delete Submission
          </button>
        </div>
      </div>

      {/* Top Executive Scorecard Strip */}
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex flex-wrap items-center justify-between gap-4 print-break-inside-avoid">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              {session.candidate_name || session.candidate_id || "Candidate"}
            </h2>
            <span className="text-[11px] px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-mono uppercase font-semibold">
              {session.role_track}
            </span>
            {session.task_type && (
              <span className="text-[11px] px-2 py-0.5 rounded-md bg-indigo-50 border border-indigo-100 text-indigo-700 font-mono font-medium">
                {session.task_type}
              </span>
            )}
            {scoringBreakdown?.calibration_label && (
              <span
                className={`text-[11px] px-2.5 py-0.5 rounded-full border font-semibold inline-flex items-center gap-1 ${
                  scoringBreakdown.evaluation_context === "UNIVERSITY_EXAM"
                    ? "bg-indigo-50/70 border-indigo-200 text-indigo-700"
                    : "bg-slate-50 border-[#e4e7ec] text-slate-700"
                }`}
              >
                {scoringBreakdown.evaluation_context === "UNIVERSITY_EXAM" ? (
                  <GraduationCap className="w-3 h-3 text-indigo-600" />
                ) : (
                  <Briefcase className="w-3 h-3 text-slate-500" />
                )}
                {scoringBreakdown.calibration_label}
              </span>
            )}
            {scoringBreakdown?.academic_band && (
              <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 font-semibold inline-flex items-center gap-1">
                <Award className="w-3 h-3 text-emerald-600" />
                {scoringBreakdown.academic_band}
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500">
            {session.candidate_email || "—"} · {session.assessment_title || "Evaluation Session"}
          </p>
        </div>

        {verdict ? (
          <div className="flex flex-wrap items-center gap-3.5">
            {scoringBreakdown?.voice_viva_score !== null &&
              scoringBreakdown?.voice_viva_score !== undefined && (
                <button
                  type="button"
                  onClick={() => setTab("voice")}
                  title="Jump to Voice Viva recordings & rubric breakdown"
                  className="px-3 py-2 rounded-xl bg-violet-50/70 hover:bg-violet-100/70 border border-violet-200 text-left transition flex items-center gap-2.5"
                >
                  <span className="w-7 h-7 rounded-lg bg-white border border-violet-200 text-violet-600 flex items-center justify-center shrink-0">
                    <Mic className="w-3.5 h-3.5" />
                  </span>
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-wide text-violet-700 leading-none">
                      {scoringBreakdown.voice_viva_blended
                        ? "Voice Viva · Blended"
                        : "Voice Viva · Separate"}
                    </div>
                    <div className="text-sm font-bold font-mono text-violet-900 mt-0.5 leading-none">
                      {Math.round(scoringBreakdown.voice_viva_score)}
                      <span className="text-[11px] font-medium text-violet-500">/100</span>
                    </div>
                  </div>
                </button>
              )}
            <div className="text-right">
              <div className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
                {verdict.overall_score}
                <span className="text-sm font-medium text-slate-400">/100</span>
              </div>
              <div className="text-xs text-slate-500">
                Profile:{" "}
                <span className="font-medium text-slate-700">
                  {verdict.ai_collaboration_profile}
                </span>
                {scoringBreakdown && (
                  <span className="ml-2 font-mono text-[11px] text-slate-400">
                    · Pass ≥ {Math.round(scoringBreakdown.pass_threshold)}%
                  </span>
                )}
              </div>
            </div>
            <span
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 border ${
                verdict.passed
                  ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                  : "bg-rose-50 text-rose-700 border-rose-200"
              }`}
            >
              {verdict.passed ? (
                <CheckCircle2 className="w-4 h-4" />
              ) : (
                <XCircle className="w-4 h-4" />
              )}
              {verdict.recommendation}
            </span>
          </div>
        ) : (
          <span className="px-3 py-1 rounded-lg bg-amber-50 text-amber-700 border border-amber-200 text-xs font-semibold">
            {session.status}
          </span>
        )}
      </div>

      {/* Governance & Policy Compliance Banner */}
      {governanceAudit && (
        <div
          className={`rounded-2xl border p-4 space-y-2.5 print-break-inside-avoid ${
            governanceAudit.policy_compliant && governanceAudit.flags.length === 0
              ? "bg-emerald-50/50 border-emerald-200/80"
              : "bg-amber-50/60 border-amber-200"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
              {governanceAudit.policy_compliant && governanceAudit.flags.length === 0 ? (
                <ShieldCheck className="w-4 h-4 text-emerald-600" />
              ) : (
                <ShieldAlert className="w-4 h-4 text-amber-600" />
              )}
              <span>
                Governance & Policy Compliance:{" "}
                {governanceAudit.policy_compliant ? "Verified" : "Review Required"}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <span
                className={`px-2 py-0.5 rounded-md font-medium border ${
                  governanceAudit.eval_mode_enforced
                    ? "bg-white border-emerald-200 text-emerald-700"
                    : "bg-white border-rose-200 text-rose-700"
                }`}
              >
                EVAL_MODE: {governanceAudit.eval_mode_enforced ? "Enforced" : "Bypassed"}
              </span>
              <span
                className={`px-2 py-0.5 rounded-md font-medium border ${
                  governanceAudit.secret_isolation_verified
                    ? "bg-white border-emerald-200 text-emerald-700"
                    : "bg-white border-rose-200 text-rose-700"
                }`}
              >
                Server-Side Isolation:{" "}
                {governanceAudit.secret_isolation_verified ? "Verified" : "Alert"}
              </span>
              <span className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] text-slate-700 font-mono">
                {governanceAudit.total_events_traced} traced events
              </span>
              <span className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] text-slate-700 font-mono">
                {governanceAudit.custom_agent_calls} custom agent calls
              </span>
            </div>
          </div>

          {governanceAudit.flags.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {governanceAudit.flags.map((flag, i) => (
                <span
                  key={i}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-white border border-amber-300 text-amber-900 text-[11px]"
                >
                  <AlertTriangle className="w-3 h-3 text-amber-600 shrink-0" />
                  {flag}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Human vs. AI Authorship + AI Prompt Fluency + Verification Rigor */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4 print-break-inside-avoid">
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2.5 md:col-span-2 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="flex items-center justify-between text-xs font-semibold text-slate-700">
            <span className="flex items-center gap-1.5">
              <User className="w-3.5 h-3.5 text-slate-500" /> Manual vs. AI Code Authorship
            </span>
            <span className="font-mono text-[11px]">
              {humanPct}% Manual · {aiPct}% AI
            </span>
          </div>
          <div className="h-2.5 w-full rounded-full bg-slate-100 overflow-hidden flex">
            <div className="bg-slate-900 h-full" style={{ width: `${humanPct}%` }} />
            <div className="bg-indigo-500 h-full" style={{ width: `${aiPct}%` }} />
          </div>
          <div className="text-[11px] text-slate-500">
            {exec.manual_lines_changed} lines typed manually · {exec.ai_lines_changed} lines from AI
            · {exec.total_file_reads} file reads
          </div>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-1.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="text-xs font-medium text-slate-500 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5 text-indigo-600" /> AI Prompt Fluency
          </div>
          <div className="text-xl font-semibold tracking-tight text-slate-900">
            {ai.total_ai_prompts} <span className="text-xs font-normal text-slate-500">prompts</span>
          </div>
          <div className="text-[11px] text-slate-500">
            Hypothesis-first: {Math.round(ai.hypothesis_first_ratio * 100)}% · Lazy:{" "}
            {ai.lazy_prompt_count}
          </div>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-1.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="text-xs font-medium text-slate-500 flex items-center gap-1.5">
            <Terminal className="w-3.5 h-3.5 text-slate-600" /> Verification Rigor
          </div>
          <div className="text-xl font-semibold tracking-tight text-slate-900">
            {exec.total_test_runs} <span className="text-xs font-normal text-slate-500">test runs</span>
          </div>
          <div className="text-[11px] text-slate-500">
            {exec.total_terminal_cmds} CLI cmds · Custom agent:{" "}
            {exec.used_custom_agent_script ? "Yes" : "No"}
          </div>
        </div>
      </div>

      {/* Executive Section Tabs */}
      <div className="border-b border-[#e4e7ec] flex flex-wrap gap-6 text-xs font-semibold no-print">
        {(
          [
            { id: "trace", label: `Action Trace (${timeline.length})` },
            {
              id: "diff",
              label: `Final Diff & Hidden Tests (${final_diff.files_changed.length} files)`
            },
            { id: "code_diff", label: "Code-Diff Review" },
            { id: "screen", label: "Screen Observer" },
            { id: "voice", label: "Voice Viva" },
            { id: "jury", label: "3-Judge Evaluation" }
          ] as Array<{ id: ReportTab; label: string }>
        ).map((t) => {
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`pb-3 border-b-2 transition inline-flex items-center gap-1.5 ${
                active
                  ? "border-slate-900 text-slate-900"
                  : "border-transparent text-slate-500 hover:text-slate-800"
              }`}
            >
              {t.id === "screen" && <Monitor className="w-3.5 h-3.5 text-sky-600" />}
              {t.id === "voice" && <Mic className="w-3.5 h-3.5 text-violet-600" />}
              <span>{t.label}</span>
              {t.id === "screen" && screenObservations && (
                <span className="inline-flex items-center gap-1">
                  <span className="px-1.5 py-0.5 rounded-full bg-slate-100 text-slate-600 font-mono text-[10px]">
                    {screenObservations.frame_count}
                  </span>
                  {screenObservations.integrity_flag_count > 0 && (
                    <span className="px-1.5 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 font-mono text-[10px]">
                      {screenObservations.integrity_flag_count} flag
                      {screenObservations.integrity_flag_count === 1 ? "" : "s"}
                    </span>
                  )}
                </span>
              )}
              {t.id === "voice" && voiceViva && (
                <span className="inline-flex items-center gap-1">
                  <span className="px-1.5 py-0.5 rounded-full bg-violet-50 border border-violet-200 text-violet-700 font-mono text-[10px]">
                    {voiceViva.answered_count}/{voiceViva.total_questions}
                    {voiceViva.avg_overall_score !== null
                      ? ` · ${Math.round(voiceViva.avg_overall_score)}`
                      : ""}
                  </span>
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Tab: Continuous Screen Observer */}
      {tab === "screen" && (
        <ScreenObservationTab
          sessionId={sessionId}
          summary={screenObservations}
          loading={screenLoading}
          error={screenError}
          screenObserverEnabled={session.screen_observer_enabled}
        />
      )}

      {/* Tab: Voice Viva & Code Explanation */}
      {tab === "voice" && (
        <VoiceVivaReportTab
          sessionId={sessionId}
          summary={voiceViva}
          loading={voiceLoading}
          error={voiceError}
          voiceVivaEnabled={session.voice_viva_enabled}
        />
      )}

      {/* Tab 4: 3-Judge Evaluation */}
      {tab === "jury" && (
        <div className="space-y-4">
          {verdict ? (
            <>
              {/* Applied Scoring Profile & Weightage Formula Strip */}
              {scoringBreakdown && (
                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-4 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                  <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-[#f2f4f7]">
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600 inline-flex items-center gap-1.5">
                        <Scale className="w-3.5 h-3.5" />
                        Applied Scoring Profile &amp; Weightage Formula
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-slate-900">
                          {scoringBreakdown.calibration_label}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                            scoringBreakdown.evaluation_context === "UNIVERSITY_EXAM"
                              ? "bg-indigo-50 border-indigo-200 text-indigo-700"
                              : "bg-slate-100 border-[#e4e7ec] text-slate-700"
                          }`}
                        >
                          {scoringBreakdown.evaluation_context === "UNIVERSITY_EXAM"
                            ? "University Exam"
                            : "Industry Hiring"}
                        </span>
                        {scoringBreakdown.academic_band && (
                          <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-[10px] font-semibold">
                            {scoringBreakdown.academic_band}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span className="px-2.5 py-1 rounded-lg bg-slate-50 border border-[#e4e7ec] font-mono font-semibold text-slate-800">
                        Pass Threshold: ≥ {Math.round(scoringBreakdown.pass_threshold)}%
                      </span>
                      <span
                        className={`px-2.5 py-1 rounded-lg border font-semibold ${
                          scoringBreakdown.require_must_pass_tests
                            ? "bg-amber-50/70 border-amber-200 text-amber-800"
                            : "bg-emerald-50/70 border-emerald-200 text-emerald-700"
                        }`}
                      >
                        {scoringBreakdown.require_must_pass_tests
                          ? "Mandatory Tests Hard Gate"
                          : "Partial Credit Enabled"}
                      </span>
                    </div>
                  </div>

                  {/* Stacked Weight Bar + Formula */}
                  {appliedWeightEntries.length > 0 && (
                    <div className="rounded-xl bg-slate-50/70 border border-[#e4e7ec] p-3.5 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-mono text-[11px] font-semibold text-slate-800">
                          Composite Score = {weightFormulaParts.join(" + ") || "Normalized Rubric"}
                        </span>
                        {scoringBreakdown.voice_viva_score !== null &&
                          scoringBreakdown.voice_viva_score !== undefined && (
                            <span className="px-2 py-0.5 rounded-full bg-violet-50 border border-violet-200 text-violet-700 font-mono text-[11px] font-semibold inline-flex items-center gap-1">
                              <Mic className="w-3 h-3" />
                              Voice Viva: {Math.round(scoringBreakdown.voice_viva_score)}/100 (
                              {scoringBreakdown.voice_viva_blended
                                ? "Blended in composite"
                                : "Independent score"}
                              )
                            </span>
                          )}
                      </div>

                      <div className="h-2.5 w-full rounded-full bg-slate-200/80 overflow-hidden flex">
                        {appliedWeightEntries
                          .filter((w) => w.pct > 0)
                          .map((w) => (
                            <div
                              key={w.key}
                              className={`${w.barClass} h-full`}
                              style={{ width: `${w.pct}%` }}
                              title={`${w.label}: ${w.pct}%`}
                            />
                          ))}
                      </div>

                      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-600">
                        {appliedWeightEntries.map((w) => (
                          <span key={w.key} className="inline-flex items-center gap-1.5">
                            <span className={`w-2 h-2 rounded-full ${w.dotClass}`} />
                            <span>{w.label}</span>
                            <strong className={`font-mono ${w.textClass}`}>
                              {w.key === "voice_viva" && !scoringBreakdown.voice_viva_blended
                                ? "Separate (0%)"
                                : `${w.pct}%`}
                            </strong>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Role Focus Notes */}
                  {scoringBreakdown.role_focus_notes.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] font-semibold text-slate-500 mr-1">
                        Role Focus:
                      </span>
                      {scoringBreakdown.role_focus_notes.map((note, idx) => (
                        <span
                          key={idx}
                          className="px-2.5 py-1 rounded-lg bg-indigo-50/50 border border-indigo-100 text-[11px] text-slate-700"
                        >
                          {note}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}

              <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 text-sm text-slate-700 leading-relaxed shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-2">
                  Synthesizer Executive Summary
                </div>
                {verdict.synthesizer_summary}
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {verdict.deliberations.map((d) => (
                  <div
                    key={d.judge_id}
                    className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid"
                  >
                    <div className="flex items-center justify-between gap-2 pb-2.5 border-b border-[#f2f4f7]">
                      <div className="min-w-0">
                        <h3 className="font-semibold text-sm text-slate-900">{d.judge_name}</h3>
                        <span className="text-[10px] font-mono text-slate-400">
                          Weight: {Math.round(d.weight * 100)}%
                        </span>
                      </div>
                      <span className="text-sm font-mono font-bold text-indigo-600 shrink-0">
                        {d.score}/100
                      </span>
                    </div>
                    <ol className="list-decimal pl-4 text-xs text-slate-600 space-y-1.5 leading-relaxed">
                      {d.reasoning_trace.map((step, i) => (
                        <li key={i}>{step}</li>
                      ))}
                    </ol>
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 text-xs text-slate-500">
              Assessment has not been submitted yet — 3-Judge evaluation will appear upon
              submission.
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Antigravity Code-Diff Review */}
      {tab === "code_diff" && (
        <div className="space-y-4">
          {codeDiffReview ? (
            <>
              <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 space-y-2 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Antigravity Code-Diff Review Summary
                  </span>
                  <span className="px-2 py-0.5 rounded-md bg-indigo-50 border border-indigo-200/70 text-indigo-700 font-mono text-[10px] font-medium">
                    {codeDiffReview.reviewed_by}
                  </span>
                </div>
                <p className="text-sm text-slate-700 leading-relaxed">{codeDiffReview.summary}</p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                  <div className="text-xs font-semibold text-emerald-700 flex items-center gap-1.5">
                    <ThumbsUp className="w-3.5 h-3.5" /> Strengths
                  </div>
                  {codeDiffReview.strengths.length > 0 ? (
                    <ul className="list-disc pl-4 text-xs text-slate-700 space-y-1.5 leading-relaxed">
                      {codeDiffReview.strengths.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-400">No notable strengths recorded.</p>
                  )}
                </div>

                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                  <div className="text-xs font-semibold text-rose-700 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" /> Risks & Gaps
                  </div>
                  {codeDiffReview.risks.length > 0 ? (
                    <ul className="list-disc pl-4 text-xs text-slate-700 space-y-1.5 leading-relaxed">
                      {codeDiffReview.risks.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-400">No major risks flagged.</p>
                  )}
                </div>

                <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                  <div className="text-xs font-semibold text-indigo-700 flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5" /> Architectural Notes
                  </div>
                  {codeDiffReview.architectural_notes.length > 0 ? (
                    <ul className="list-disc pl-4 text-xs text-slate-700 space-y-1.5 leading-relaxed">
                      {codeDiffReview.architectural_notes.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-400">No architectural notes recorded.</p>
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 text-xs text-slate-500">
              Code-Diff Review will be generated by the Antigravity Code-Diff Agent once the
              candidate submits.
            </div>
          )}
        </div>
      )}

      {/* Tab 3: Filterable Action Trace */}
      {tab === "trace" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5 no-print">
            {traceFilterOptions.map((opt) => {
              const active = traceFilter === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setTraceFilter(opt.id)}
                  className={`px-3 py-1.5 rounded-xl border text-xs font-medium transition ${
                    active
                      ? "bg-slate-900 text-white border-slate-900 shadow-sm"
                      : "bg-white text-slate-600 border-[#e4e7ec] hover:border-slate-300"
                  }`}
                >
                  {opt.label}{" "}
                  <span
                    className={`ml-1 font-mono text-[10px] ${
                      active ? "text-slate-300" : "text-slate-400"
                    }`}
                  >
                    {filterCounts[opt.id] ?? 0}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="bg-white border border-[#e4e7ec] rounded-2xl overflow-hidden shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50/80 border-b border-[#e4e7ec] text-slate-500 uppercase text-[11px] tracking-wide">
                  <tr>
                    <th className="py-2.5 px-4 w-12 font-semibold">#</th>
                    <th className="py-2.5 px-4 w-44 font-semibold">Event</th>
                    <th className="py-2.5 px-4 w-40 font-semibold">Actor</th>
                    <th className="py-2.5 px-4 font-semibold">Details / Prompt / Command</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f4f7]">
                  {filteredTimeline.map((evt) => (
                    <tr key={evt.event_id} className="hover:bg-slate-50/70 transition-colors">
                      <td className="py-2.5 px-4 font-mono text-slate-400 align-top">{evt.seq}</td>
                      <td className="py-2.5 px-4 align-top">{renderTraceEventBadge(evt)}</td>
                      <td className="py-2.5 px-4 text-slate-600 font-mono text-[11px] align-top">
                        {evt.actor}
                      </td>
                      <td className="py-2.5 px-4 align-top">{renderTraceDetails(evt)}</td>
                    </tr>
                  ))}
                  {filteredTimeline.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-8 text-center text-slate-400">
                        No matching actions for this filter.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Tab 4: Final Diff & Hidden Verification Tests */}
      {tab === "diff" && (
        <div className="space-y-4">
          {verdict && (
            <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
              <div className="text-xs font-semibold text-slate-900">
                Hidden Verification Suite
              </div>
              {verdict.hidden_suite_results.map((r) => (
                <div
                  key={r.test_id}
                  className="p-3 rounded-xl bg-slate-50 border border-[#e4e7ec] space-y-1.5"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono font-medium text-slate-800">{r.test_id}</span>
                    <span
                      className={
                        r.passed
                          ? "text-emerald-600 font-semibold font-mono"
                          : "text-rose-600 font-semibold font-mono"
                      }
                    >
                      {r.passed ? "PASSED" : `FAILED (exit ${r.exit_code})`} · {r.duration_ms}ms
                    </span>
                  </div>
                  {!r.passed && r.output_excerpt && (
                    <pre className="p-2.5 rounded-lg bg-white border border-rose-100 text-[10px] font-mono text-rose-700 overflow-x-auto whitespace-pre-wrap">
                      {r.output_excerpt}
                    </pre>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
            <div className="text-xs font-semibold text-slate-900 flex items-center gap-1.5">
              <FileDiff className="w-4 h-4 text-slate-500" /> Candidate Final Git Diff (
              <span className="text-emerald-600 font-mono">+{final_diff.lines_added}</span> /{" "}
              <span className="text-rose-600 font-mono">-{final_diff.lines_removed}</span>)
            </div>
            <pre className="p-4 rounded-xl bg-slate-50 border border-[#e4e7ec] text-xs font-mono overflow-x-auto whitespace-pre-wrap text-slate-800 leading-relaxed">
              {final_diff.unified_diff || "No code modifications made."}
            </pre>
          </div>

          {ground_truth && (
            <div className="bg-slate-50 border border-[#e4e7ec] rounded-2xl p-5 space-y-1.5 text-xs print-break-inside-avoid">
              <div className="font-semibold text-slate-900">
                Platform Ground Truth (Organizer Only)
              </div>
              <p className="text-slate-700 leading-relaxed">{ground_truth.root_cause_summary}</p>
              <p className="text-slate-500 leading-relaxed">
                Canonical Fix: {ground_truth.canonical_fix_summary}
              </p>
            </div>
          )}
        </div>
      )}
      <ConfirmDeleteModal
        open={deleteModalOpen}
        title="Delete Candidate Submission?"
        description={`Permanently delete the submission for ${
          session.candidate_name || session.candidate_id || "this candidate"
        } (${session.assessment_title || "Evaluation Session"}).`}
        consequence="This removes the candidate workspace, action trace, code diff, and evaluation scorecard permanently and cannot be undone."
        confirmLabel="Delete Submission"
        loading={deleting}
        error={deleteError}
        onCancel={() => {
          setDeleteModalOpen(false);
          setDeleteError(null);
        }}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
};
