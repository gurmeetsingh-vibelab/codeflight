import React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  MessageSquareQuote,
  Mic,
  Sparkles,
  Volume2
} from "lucide-react";
import { voiceResponseAudioUrl } from "../../api/organizerApi";
import { VoiceVivaSummary } from "../../types/organizer";

interface Props {
  sessionId: string;
  summary: VoiceVivaSummary | null;
  loading?: boolean;
  error?: string | null;
  voiceVivaEnabled?: boolean;
}

function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.round(seconds || 0));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

function formatSubmittedAt(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit"
  });
}

function scoreTone(score: number | null): { text: string; bar: string; pill: string } {
  if (score === null) {
    return {
      text: "text-slate-400",
      bar: "bg-slate-200",
      pill: "bg-slate-50 border-slate-200 text-slate-500"
    };
  }
  if (score >= 80) {
    return {
      text: "text-emerald-700",
      bar: "bg-emerald-500",
      pill: "bg-emerald-50 border-emerald-200 text-emerald-700"
    };
  }
  if (score >= 60) {
    return {
      text: "text-indigo-700",
      bar: "bg-indigo-500",
      pill: "bg-indigo-50 border-indigo-200 text-indigo-700"
    };
  }
  return {
    text: "text-amber-700",
    bar: "bg-amber-500",
    pill: "bg-amber-50 border-amber-200 text-amber-800"
  };
}

export const VoiceVivaReportTab: React.FC<Props> = ({
  sessionId,
  summary,
  loading = false,
  error = null,
  voiceVivaEnabled
}) => {
  if (loading && !summary) {
    return (
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-8 text-xs text-slate-500 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        Loading Voice Viva recordings, transcripts, and evaluation scorecard...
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

  if (!summary || (summary.answered_count === 0 && summary.responses.length === 0)) {
    return (
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-10 text-center space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        <div className="w-11 h-11 rounded-2xl bg-violet-50 border border-violet-100 text-violet-500 flex items-center justify-center mx-auto">
          <Mic className="w-5 h-5" />
        </div>
        <div className="space-y-1 max-w-md mx-auto">
          <h3 className="text-sm font-semibold text-slate-900">
            No Voice Viva Responses Submitted
          </h3>
          <p className="text-xs text-slate-500 leading-relaxed">
            {voiceVivaEnabled === false
              ? "Voice Viva & Code-Explanation was not enabled for this assessment. Enable it in Assessment Settings to record and score spoken code walkthroughs."
              : "The candidate has not recorded or submitted any Voice Viva oral answers yet."}
          </p>
        </div>
      </div>
    );
  }

  const kpiCards: Array<{ label: string; score: number | null; highlight?: boolean }> = [
    { label: "Overall Voice Score", score: summary.avg_overall_score, highlight: true },
    { label: "Code Reading & Comprehension", score: summary.avg_code_comprehension },
    { label: "Root-Cause Clarity", score: summary.avg_root_cause_clarity },
    { label: "Architecture & Improvements", score: summary.avg_architecture_depth },
    { label: "Communication Clarity", score: summary.avg_communication_clarity }
  ];

  return (
    <div className="space-y-5">
      {/* Top 5 KPI Scorecard Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5 print-break-inside-avoid">
        {kpiCards.map((kpi) => {
          const rounded = kpi.score !== null ? Math.round(kpi.score) : null;
          const tone = scoreTone(rounded);
          return (
            <div
              key={kpi.label}
              className={`rounded-2xl p-4 border shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex flex-col justify-between gap-2.5 ${
                kpi.highlight
                  ? "bg-violet-50/40 border-violet-200/90"
                  : "bg-white border-[#e4e7ec]"
              }`}
            >
              <div className="text-[11px] font-medium text-slate-600 leading-snug">
                {kpi.label}
              </div>
              <div className="space-y-2">
                <div className="flex items-baseline gap-1">
                  <span className={`text-2xl font-bold tracking-tight font-mono ${tone.text}`}>
                    {rounded !== null ? rounded : "—"}
                  </span>
                  <span className="text-xs font-mono text-slate-400">/100</span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${tone.bar}`}
                    style={{
                      width: `${rounded !== null ? Math.max(0, Math.min(100, rounded)) : 0}%`
                    }}
                  />
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Plain-English Voice Interviewer Executive Summary */}
      <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 space-y-2.5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 inline-flex items-center gap-1.5">
            <Mic className="w-3.5 h-3.5 text-violet-600" />
            Voice Interviewer Executive Summary
          </span>
          <span className="px-2.5 py-0.5 rounded-full bg-violet-50 border border-violet-200 text-violet-700 text-[11px] font-semibold">
            Answered {summary.answered_count} of {summary.total_questions} questions
          </span>
        </div>
        <p className="text-sm text-slate-700 leading-relaxed">
          {summary.executive_summary ||
            "Candidate spoken code walkthroughs and architectural explanations were recorded and scored across comprehension, root cause, architecture, and communication clarity."}
        </p>
      </div>

      {/* Per-Question Response Cards */}
      <div className="space-y-4">
        {summary.responses.map((r) => {
          const overallRounded = Math.round(r.scores.overall_score);
          const overallTone = scoreTone(overallRounded);
          const dimensionPills = [
            { label: "Code Reading", value: Math.round(r.scores.code_comprehension_score) },
            { label: "Root Cause", value: Math.round(r.scores.root_cause_clarity_score) },
            { label: "Architecture", value: Math.round(r.scores.architecture_depth_score) },
            { label: "Communication", value: Math.round(r.scores.communication_clarity_score) }
          ];

          return (
            <article
              key={r.response_id}
              className="bg-white border border-[#e4e7ec] rounded-2xl p-6 space-y-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid"
            >
              {/* Card Header */}
              <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-[#f2f4f7]">
                <div className="space-y-1.5 flex-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-2.5 py-0.5 rounded-lg bg-violet-50 border border-violet-200 text-violet-700 font-mono text-[11px] font-semibold">
                      Question {r.question_index + 1}
                    </span>
                    <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-mono text-[11px] inline-flex items-center gap-1">
                      <Clock className="w-3 h-3 text-slate-400" />
                      {formatDuration(r.duration_seconds)}
                    </span>
                    <span className="text-[11px] text-slate-400">
                      Submitted {formatSubmittedAt(r.submitted_at)}
                    </span>
                  </div>
                  <h3 className="text-sm font-semibold text-slate-900 leading-relaxed">
                    {r.question_text}
                  </h3>
                </div>

                <div
                  className={`px-3 py-1.5 rounded-xl border font-mono text-xs font-bold shrink-0 ${overallTone.pill}`}
                >
                  {overallRounded}/100
                </div>
              </div>

              {/* Built-in HTML5 Audio Player */}
              {r.has_audio && (
                <div className="p-3.5 rounded-xl bg-slate-50/80 border border-[#e4e7ec] space-y-2 no-print">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <span className="font-semibold text-slate-700 inline-flex items-center gap-1.5">
                      <Volume2 className="w-3.5 h-3.5 text-violet-600" />
                      Candidate Audio Recording
                    </span>
                    <span className="font-mono text-slate-400">
                      {r.audio_mime_type || "audio/webm"} · {formatDuration(r.duration_seconds)}
                    </span>
                  </div>
                  <audio
                    controls
                    preload="metadata"
                    src={voiceResponseAudioUrl(sessionId, r.response_id)}
                    className="w-full h-10"
                  >
                    Your browser does not support audio playback.
                  </audio>
                </div>
              )}

              {/* Verbatim Spoken Transcript */}
              <div className="space-y-1.5">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 inline-flex items-center gap-1.5">
                  <MessageSquareQuote className="w-3.5 h-3.5 text-slate-400" />
                  Verbatim Spoken Transcript
                </div>
                <blockquote className="p-4 rounded-xl bg-slate-50/70 border border-[#e4e7ec] text-xs text-slate-700 leading-relaxed whitespace-pre-wrap">
                  {r.transcript ? `"${r.transcript}"` : "No transcript text recorded."}
                </blockquote>
              </div>

              {/* 4 Compact Dimension Score Pills */}
              <div className="flex flex-wrap items-center gap-2">
                {dimensionPills.map((dim) => {
                  const tone = scoreTone(dim.value);
                  return (
                    <span
                      key={dim.label}
                      className={`px-2.5 py-1 rounded-lg border text-[11px] font-medium inline-flex items-center gap-1.5 ${tone.pill}`}
                    >
                      <span>{dim.label}</span>
                      <span className="font-mono font-bold">{dim.value}/100</span>
                    </span>
                  );
                })}
              </div>

              {/* Strengths & Gaps Grid */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl bg-emerald-50/40 border border-emerald-200/70 p-4 space-y-2">
                  <div className="text-xs font-semibold text-emerald-800 inline-flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    Strengths
                  </div>
                  {r.strengths.length > 0 ? (
                    <ul className="space-y-1.5 text-xs text-slate-700 leading-relaxed">
                      {r.strengths.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2">
                          <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-400">No specific strengths listed.</p>
                  )}
                </div>

                <div className="rounded-xl bg-amber-50/40 border border-amber-200/70 p-4 space-y-2">
                  <div className="text-xs font-semibold text-amber-800 inline-flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
                    Gaps &amp; Probing Points
                  </div>
                  {r.gaps_and_followups.length > 0 ? (
                    <ul className="space-y-1.5 text-xs text-slate-700 leading-relaxed">
                      {r.gaps_and_followups.map((item, idx) => (
                        <li key={idx} className="flex items-start gap-2">
                          <span className="mt-1.5 w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs text-slate-400">No notable gaps flagged.</p>
                  )}
                </div>
              </div>

              {/* Follow-Up Question Asked */}
              {r.ai_follow_up_question && (
                <div className="p-4 rounded-xl bg-violet-50/50 border border-violet-200/80 space-y-1">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-violet-700 inline-flex items-center gap-1.5">
                    <Sparkles className="w-3.5 h-3.5 text-violet-600" />
                    Follow-Up Question Asked
                  </div>
                  <p className="text-xs text-slate-800 leading-relaxed">
                    {r.ai_follow_up_question}
                  </p>
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
};
