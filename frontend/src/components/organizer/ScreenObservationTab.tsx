import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Camera,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  FileCode2,
  Maximize2,
  Monitor,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X
} from "lucide-react";
import { screenFrameImageUrl } from "../../api/organizerApi";
import {
  ScreenFocusState,
  ScreenFrameObservation,
  ScreenObservationSummary
} from "../../types/organizer";

interface Props {
  sessionId: string;
  summary: ScreenObservationSummary | null;
  loading?: boolean;
  error?: string | null;
  screenObserverEnabled?: boolean;
}

type ObservationFilter = "all" | "keyframes" | "flagged";

const FOCUS_STATE_STYLE: Record<
  ScreenFocusState,
  { label: string; badge: string; dot: string }
> = {
  ON_TASK: {
    label: "On Task",
    badge: "bg-emerald-50 border-emerald-200 text-emerald-700",
    dot: "bg-emerald-500"
  },
  DOCUMENTATION: {
    label: "Documentation",
    badge: "bg-sky-50 border-sky-200 text-sky-700",
    dot: "bg-sky-500"
  },
  IDLE: {
    label: "Idle",
    badge: "bg-amber-50 border-amber-200 text-amber-700",
    dot: "bg-amber-500"
  },
  OFF_TASK: {
    label: "Off Task",
    badge: "bg-amber-50 border-amber-300 text-amber-800",
    dot: "bg-amber-600"
  },
  EXTERNAL_AI_DETECTED: {
    label: "External AI Signal",
    badge: "bg-rose-50 border-rose-200 text-rose-700",
    dot: "bg-rose-500"
  }
};

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  });
}

function formatSourceLabel(source: string): string {
  switch (source) {
    case "SCREEN_CAPTURE":
      return "Screen Keyframe";
    case "VISIBILITY_EVENT":
      return "Tab Focus";
    case "WORKSPACE_SNAPSHOT":
      return "Workspace Snapshot";
    default:
      return source;
  }
}

export const ScreenObservationTab: React.FC<Props> = ({
  sessionId,
  summary,
  loading = false,
  error = null,
  screenObserverEnabled
}) => {
  const [filter, setFilter] = useState<ObservationFilter>("all");
  const [lightboxObsId, setLightboxObsId] = useState<string | null>(null);

  const observations = summary?.observations ?? [];

  const filteredObservations = useMemo(() => {
    if (filter === "keyframes") {
      return observations.filter((o) => o.has_frame_image);
    }
    if (filter === "flagged") {
      return observations.filter(
        (o) =>
          o.integrity_flags.length > 0 ||
          o.focus_state === "OFF_TASK" ||
          o.focus_state === "EXTERNAL_AI_DETECTED"
      );
    }
    return observations;
  }, [observations, filter]);

  const keyframeObservations = useMemo(
    () => observations.filter((o) => o.has_frame_image),
    [observations]
  );

  const lightboxIndex = useMemo(
    () => keyframeObservations.findIndex((o) => o.observation_id === lightboxObsId),
    [keyframeObservations, lightboxObsId]
  );

  const activeLightboxObs: ScreenFrameObservation | null =
    lightboxIndex >= 0 ? keyframeObservations[lightboxIndex] : null;

  useEffect(() => {
    if (!lightboxObsId) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setLightboxObsId(null);
      } else if (e.key === "ArrowLeft" && lightboxIndex > 0) {
        setLightboxObsId(keyframeObservations[lightboxIndex - 1].observation_id);
      } else if (
        e.key === "ArrowRight" &&
        lightboxIndex >= 0 &&
        lightboxIndex < keyframeObservations.length - 1
      ) {
        setLightboxObsId(keyframeObservations[lightboxIndex + 1].observation_id);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [lightboxObsId, lightboxIndex, keyframeObservations]);

  if (loading && !summary) {
    return (
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-8 text-xs text-slate-500 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        Loading continuous screen observation timeline...
      </div>
    );
  }

  if (error && !summary) {
    return (
      <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 text-rose-700 text-xs">
        {error}
      </div>
    );
  }

  if (!summary || summary.total_observations === 0) {
    return (
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-10 text-center space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        <div className="w-11 h-11 rounded-2xl bg-slate-50 border border-[#e4e7ec] text-slate-400 flex items-center justify-center mx-auto">
          <Monitor className="w-5 h-5" />
        </div>
        <div className="space-y-1 max-w-md mx-auto">
          <h3 className="text-sm font-semibold text-slate-900">
            No Screen Observations Recorded
          </h3>
          <p className="text-xs text-slate-500 leading-relaxed">
            {screenObserverEnabled === false
              ? "Continuous Screen Observer was not enabled for this assessment. Enable it in Assessment Settings to capture consented keyframes and focus telemetry."
              : "No screen keyframes or tab-focus events have been captured for this session yet."}
          </p>
        </div>
      </div>
    );
  }

  const onTaskPct = Math.round(summary.on_task_pct);
  const flaggedCount = observations.filter(
    (o) =>
      o.integrity_flags.length > 0 ||
      o.focus_state === "OFF_TASK" ||
      o.focus_state === "EXTERNAL_AI_DETECTED"
  ).length;

  const filterPills: Array<{ id: ObservationFilter; label: string; count: number }> = [
    { id: "all", label: "All", count: observations.length },
    { id: "keyframes", label: "Keyframes Only", count: summary.frame_count },
    { id: "flagged", label: "Flagged Signals", count: flaggedCount }
  ];

  return (
    <div className="space-y-4">
      {/* Top 4 KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 print-break-inside-avoid">
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-2 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="text-xs font-medium text-slate-500 flex items-center gap-1.5">
            <Eye className="w-3.5 h-3.5 text-emerald-600" />
            On-Task Focus %
          </div>
          <div className="flex items-baseline gap-2">
            <span
              className={`text-2xl font-bold tracking-tight font-mono ${
                onTaskPct >= 80
                  ? "text-emerald-700"
                  : onTaskPct >= 50
                  ? "text-amber-700"
                  : "text-rose-700"
              }`}
            >
              {onTaskPct}%
            </span>
            <span className="text-[11px] text-slate-400">of {summary.total_observations} checks</span>
          </div>
          <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
            <div
              className={`h-full rounded-full ${
                onTaskPct >= 80
                  ? "bg-emerald-500"
                  : onTaskPct >= 50
                  ? "bg-amber-500"
                  : "bg-rose-500"
              }`}
              style={{ width: `${Math.max(0, Math.min(100, onTaskPct))}%` }}
            />
          </div>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-1.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="text-xs font-medium text-slate-500 flex items-center gap-1.5">
            <Camera className="w-3.5 h-3.5 text-sky-600" />
            Captured Keyframes
          </div>
          <div className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
            {summary.frame_count}
          </div>
          <div className="text-[11px] text-slate-500">
            Stored strictly in Plane A · Click any thumbnail to inspect
          </div>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-1.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="text-xs font-medium text-slate-500 flex items-center gap-1.5">
            <Monitor className="w-3.5 h-3.5 text-amber-600" />
            Off-Task / Tab Switches
          </div>
          <div className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
            {summary.off_task_count}
          </div>
          <div className="text-[11px] text-slate-500">
            {summary.off_task_count === 0
              ? "Candidate stayed focused in workspace"
              : "Context switches or away-from-tab signals"}
          </div>
        </div>

        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-5 space-y-1.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
          <div className="text-xs font-medium text-slate-500 flex items-center gap-1.5">
            {summary.integrity_flag_count === 0 ? (
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
            ) : (
              <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
            )}
            Review Signals (Flags)
          </div>
          <div
            className={`text-2xl font-bold tracking-tight font-mono ${
              summary.integrity_flag_count === 0 ? "text-emerald-700" : "text-rose-700"
            }`}
          >
            {summary.integrity_flag_count}
          </div>
          <div className="text-[11px] text-slate-500">
            {summary.integrity_flag_count === 0
              ? "No integrity review flags raised"
              : "Neutral signals highlighted for organizer review"}
          </div>
        </div>
      </div>

      {/* Observer Narrative Summary Card */}
      {summary.narrative_summary && (
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 inline-flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
              Observer Narrative Summary
            </span>
            {Object.keys(summary.focus_breakdown).length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                {Object.entries(summary.focus_breakdown).map(([stateKey, count]) => {
                  const style =
                    FOCUS_STATE_STYLE[stateKey as ScreenFocusState] ?? {
                      label: stateKey,
                      badge: "bg-slate-50 border-slate-200 text-slate-600",
                      dot: "bg-slate-400"
                    };
                  return (
                    <span
                      key={stateKey}
                      className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold inline-flex items-center gap-1 ${style.badge}`}
                    >
                      <span className={`w-1.5 h-1.5 rounded-full ${style.dot}`} />
                      {style.label}: {count}
                    </span>
                  );
                })}
              </div>
            )}
          </div>
          <p className="text-sm text-slate-700 leading-relaxed">{summary.narrative_summary}</p>
        </div>
      )}

      {/* Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5 no-print">
        {filterPills.map((pill) => {
          const active = filter === pill.id;
          return (
            <button
              key={pill.id}
              type="button"
              onClick={() => setFilter(pill.id)}
              className={`px-3 py-1.5 rounded-xl border text-xs font-medium transition ${
                active
                  ? "bg-slate-900 text-white border-slate-900 shadow-sm"
                  : "bg-white text-slate-600 border-[#e4e7ec] hover:border-slate-300"
              }`}
            >
              {pill.label}{" "}
              <span
                className={`ml-1 font-mono text-[10px] ${
                  active ? "text-slate-300" : "text-slate-400"
                }`}
              >
                {pill.count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Chronological Observation Cards */}
      {filteredObservations.length === 0 ? (
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-8 text-center text-xs text-slate-400">
          No observations match the selected filter.
        </div>
      ) : (
        <div className="space-y-3">
          {filteredObservations.map((obs) => {
            const style = FOCUS_STATE_STYLE[obs.focus_state] ?? FOCUS_STATE_STYLE.ON_TASK;
            const thumbUrl = obs.has_frame_image
              ? screenFrameImageUrl(sessionId, obs.observation_id)
              : null;

            return (
              <div
                key={obs.observation_id}
                className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex flex-col md:flex-row gap-4 justify-between print-break-inside-avoid"
              >
                <div className="space-y-2.5 flex-1 min-w-0">
                  {/* Top metadata row */}
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      title={obs.captured_at}
                      className="inline-flex items-center gap-1 text-[11px] font-mono text-slate-500"
                    >
                      <Clock className="w-3 h-3 text-slate-400" />
                      {formatTimestamp(obs.captured_at)}
                    </span>

                    <span
                      className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold inline-flex items-center gap-1.5 ${style.badge}`}
                    >
                      <span className={`w-1.5 h-1.5 rounded-full ${style.dot}`} />
                      {obs.focus_state}
                    </span>

                    <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-600 text-[10px] font-medium">
                      {formatSourceLabel(obs.source)}
                    </span>

                    {obs.active_file && (
                      <span className="px-2 py-0.5 rounded-md bg-indigo-50/70 border border-indigo-100 text-indigo-700 font-mono text-[11px] inline-flex items-center gap-1 max-w-full truncate">
                        <FileCode2 className="w-3 h-3 shrink-0" />
                        <span className="truncate">{obs.active_file}</span>
                      </span>
                    )}

                    {obs.confidence > 0 && (
                      <span className="text-[10px] font-mono text-slate-400">
                        {Math.round(obs.confidence * 100)}% conf
                      </span>
                    )}
                  </div>

                  {/* Plain-English activity summary */}
                  <p className="text-xs text-slate-800 leading-relaxed">{obs.activity_summary}</p>

                  {/* Workspace comprehension signal */}
                  {obs.workspace_comprehension_signal && (
                    <div className="px-3 py-2 rounded-xl bg-slate-50 border border-[#e4e7ec]/80 text-[11px] text-slate-600 leading-relaxed">
                      <span className="font-semibold text-slate-800">Workspace Signal: </span>
                      {obs.workspace_comprehension_signal}
                    </div>
                  )}

                  {/* Integrity flags */}
                  {obs.integrity_flags.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-0.5">
                      {obs.integrity_flags.map((flag, idx) => (
                        <span
                          key={idx}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-[11px] font-medium"
                        >
                          <AlertTriangle className="w-3 h-3 text-amber-600 shrink-0" />
                          {flag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                {/* Clickable Screen Frame Thumbnail */}
                {thumbUrl && (
                  <button
                    type="button"
                    onClick={() => setLightboxObsId(obs.observation_id)}
                    className="group relative w-full md:w-52 h-32 rounded-xl overflow-hidden border border-[#e4e7ec] bg-slate-100 shrink-0 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
                    title="Click to inspect full-size keyframe"
                  >
                    <img
                      src={thumbUrl}
                      alt={`Screen keyframe captured at ${formatTimestamp(obs.captured_at)}`}
                      loading="lazy"
                      className="w-full h-full object-cover transition duration-200 group-hover:scale-[1.02]"
                    />
                    <span className="absolute inset-0 bg-slate-900/0 group-hover:bg-slate-900/25 transition flex items-center justify-center">
                      <span className="opacity-0 group-hover:opacity-100 transition px-2.5 py-1 rounded-lg bg-white/95 text-slate-900 text-[11px] font-semibold shadow-sm inline-flex items-center gap-1">
                        <Maximize2 className="w-3 h-3" />
                        Inspect Frame
                      </span>
                    </span>
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Full-Size Keyframe Lightbox Modal */}
      {activeLightboxObs && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Screen keyframe inspection"
          onClick={() => setLightboxObsId(null)}
          className="fixed inset-0 z-50 bg-slate-900/75 backdrop-blur-[2px] flex items-center justify-center p-4 sm:p-6 no-print"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="bg-white border border-[#e4e7ec] rounded-2xl shadow-2xl max-w-5xl w-full max-h-[90vh] flex flex-col overflow-hidden"
          >
            {/* Modal Header */}
            <div className="px-5 py-3.5 border-b border-[#f2f4f7] flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <span className="text-xs font-semibold text-slate-900">
                  Captured Keyframe {lightboxIndex + 1} of {keyframeObservations.length}
                </span>
                <span className="text-[11px] font-mono text-slate-500">
                  {formatTimestamp(activeLightboxObs.captured_at)}
                </span>
                <span
                  className={`px-2 py-0.5 rounded-full border text-[10px] font-semibold ${
                    (FOCUS_STATE_STYLE[activeLightboxObs.focus_state] ?? FOCUS_STATE_STYLE.ON_TASK)
                      .badge
                  }`}
                >
                  {activeLightboxObs.focus_state}
                </span>
                {activeLightboxObs.active_file && (
                  <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-mono text-[10px]">
                    {activeLightboxObs.active_file}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                {keyframeObservations.length > 1 && (
                  <>
                    <button
                      type="button"
                      disabled={lightboxIndex <= 0}
                      onClick={() =>
                        setLightboxObsId(keyframeObservations[lightboxIndex - 1].observation_id)
                      }
                      className="p-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-35 text-slate-700"
                      title="Previous keyframe"
                    >
                      <ChevronLeft className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      disabled={lightboxIndex >= keyframeObservations.length - 1}
                      onClick={() =>
                        setLightboxObsId(keyframeObservations[lightboxIndex + 1].observation_id)
                      }
                      className="p-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-35 text-slate-700"
                      title="Next keyframe"
                    >
                      <ChevronRight className="w-4 h-4" />
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => setLightboxObsId(null)}
                  className="p-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 text-slate-700"
                  title="Close preview (Esc)"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Full-size Image */}
            <div className="bg-slate-950/95 flex-1 overflow-auto flex items-center justify-center p-4">
              <img
                src={screenFrameImageUrl(sessionId, activeLightboxObs.observation_id)}
                alt={`Full-size screen keyframe at ${activeLightboxObs.captured_at}`}
                className="max-w-full max-h-[65vh] object-contain rounded-lg shadow-lg"
              />
            </div>

            {/* Caption Footer */}
            <div className="px-5 py-4 bg-white border-t border-[#f2f4f7] space-y-2">
              <p className="text-xs text-slate-800 leading-relaxed">
                {activeLightboxObs.activity_summary}
              </p>
              {activeLightboxObs.workspace_comprehension_signal && (
                <p className="text-[11px] text-slate-500">
                  <span className="font-semibold text-slate-700">Workspace Signal: </span>
                  {activeLightboxObs.workspace_comprehension_signal}
                </p>
              )}
              {activeLightboxObs.integrity_flags.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {activeLightboxObs.integrity_flags.map((flag, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-amber-50 border border-amber-200 text-amber-900 text-[11px]"
                    >
                      <AlertTriangle className="w-3 h-3 text-amber-600 shrink-0" />
                      {flag}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
