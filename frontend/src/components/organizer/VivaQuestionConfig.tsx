import React, { useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  Layers,
  MessageSquareMore,
  Mic,
  Monitor,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2
} from "lucide-react";
import { VoiceVivaDepth } from "../../types/organizer";

export interface VivaQuestionConfigProps {
  stepLabel?: string;
  screenObserverEnabled: boolean;
  onScreenObserverEnabledChange: (enabled: boolean) => void;
  screenCaptureIntervalSeconds: number;
  onScreenCaptureIntervalSecondsChange: (seconds: number) => void;
  voiceVivaEnabled: boolean;
  onVoiceVivaEnabledChange: (enabled: boolean) => void;
  voiceVivaQuestions: string[];
  onVoiceVivaQuestionsChange: (questions: string[]) => void;
  voiceVivaDepth?: VoiceVivaDepth;
  onVoiceVivaDepthChange?: (depth: VoiceVivaDepth) => void;
  voiceVivaMaxFollowups?: number;
  onVoiceVivaMaxFollowupsChange?: (maxFollowups: number) => void;
}

const CAPTURE_INTERVAL_OPTIONS = [15, 30, 45, 60] as const;

const VOICE_DEPTH_OPTIONS: Array<{
  id: VoiceVivaDepth;
  label: string;
  description: string;
}> = [
  {
    id: "CONCISE",
    label: "Concise",
    description: "Quick conceptual check"
  },
  {
    id: "STANDARD",
    label: "Standard",
    description: "Code walkthrough & root cause"
  },
  {
    id: "DEEP_DIVE",
    label: "Deep Dive",
    description: "Architecture, scaling & edge cases"
  }
];

const FOLLOWUP_LIMIT_OPTIONS: Array<{
  value: number;
  label: string;
  hint: string;
}> = [
  { value: 0, label: "0 · None", hint: "Strict single answer" },
  { value: 1, label: "1 · Max 1", hint: "One clarifying follow-up" },
  { value: 2, label: "2 · Max 2", hint: "Up to two probes" },
  { value: 3, label: "3 · Max 3", hint: "Deep multi-turn defense" }
];

const VIVA_QUESTION_BANK: Array<{ id: string; tag: string; text: string }> = [
  {
    id: "walkthrough",
    tag: "Code Reading",
    text: "Read through the main module you worked on and explain step-by-step how data flows through it."
  },
  {
    id: "root-cause",
    tag: "Root Cause",
    text: "Explain the root cause of the issue in your own words — why did it fail at runtime and how does your fix prevent regressions?"
  },
  {
    id: "architecture",
    tag: "Architecture",
    text: "Walk through the overall architecture of this codebase. What design patterns or trade-offs do you notice?"
  },
  {
    id: "scale",
    tag: "Scale & Next Steps",
    text: "If this system had to scale 10x in production, what improvements, tests, or safeguards would you prioritize next?"
  },
  {
    id: "edge-cases",
    tag: "Reliability & Edge Cases",
    text: "Which edge cases or security/reliability failure modes did you consider while validating your solution?"
  }
];

export const VivaQuestionConfig: React.FC<VivaQuestionConfigProps> = ({
  stepLabel,
  screenObserverEnabled,
  onScreenObserverEnabledChange,
  screenCaptureIntervalSeconds,
  onScreenCaptureIntervalSecondsChange,
  voiceVivaEnabled,
  onVoiceVivaEnabledChange,
  voiceVivaQuestions,
  onVoiceVivaQuestionsChange,
  voiceVivaDepth = "STANDARD",
  onVoiceVivaDepthChange,
  voiceVivaMaxFollowups = 1,
  onVoiceVivaMaxFollowupsChange
}) => {
  const [customQuestion, setCustomQuestion] = useState("");

  const isPresetSelected = (text: string) =>
    voiceVivaQuestions.some((q) => q.trim().toLowerCase() === text.trim().toLowerCase());

  const handleToggleBankQuestion = (text: string) => {
    if (isPresetSelected(text)) return;
    onVoiceVivaQuestionsChange([...voiceVivaQuestions, text]);
  };

  const handleAddCustomQuestion = () => {
    const trimmed = customQuestion.trim();
    if (!trimmed) return;
    if (!isPresetSelected(trimmed)) {
      onVoiceVivaQuestionsChange([...voiceVivaQuestions, trimmed]);
    }
    setCustomQuestion("");
  };

  const handleEditQuestion = (index: number, nextValue: string) => {
    const next = [...voiceVivaQuestions];
    next[index] = nextValue;
    onVoiceVivaQuestionsChange(next);
  };

  const handleMoveQuestion = (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= voiceVivaQuestions.length) return;
    const next = [...voiceVivaQuestions];
    const [moved] = next.splice(index, 1);
    next.splice(target, 0, moved);
    onVoiceVivaQuestionsChange(next);
  };

  const handleRemoveQuestion = (index: number) => {
    onVoiceVivaQuestionsChange(voiceVivaQuestions.filter((_, i) => i !== index));
  };

  const hasCustomInterval = !CAPTURE_INTERVAL_OPTIONS.includes(
    screenCaptureIntervalSeconds as (typeof CAPTURE_INTERVAL_OPTIONS)[number]
  );

  return (
    <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
      <div className="pb-4 border-b border-[#f2f4f7] flex flex-wrap items-start justify-between gap-3">
        <div>
          {stepLabel && (
            <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
              {stepLabel}
            </div>
          )}
          <h2 className="text-base font-semibold text-slate-900 mt-0.5">
            Live Observation &amp; Voice Viva
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Optionally enable consented screen observation and oral code-explanation interviews
            analyzed privately on the server.
          </p>
        </div>
        <span className="px-2.5 py-1 rounded-full bg-slate-50 border border-[#e4e7ec] text-[11px] font-medium text-slate-600 inline-flex items-center gap-1.5">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
          Plane A Isolated
        </span>
      </div>

      {/* Sub-card 1: Continuous Screen Observer */}
      <div className="rounded-xl border border-[#e4e7ec] bg-slate-50/50 p-4 space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-start gap-3 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-sky-50 border border-sky-100 text-sky-700 flex items-center justify-center shrink-0 mt-0.5">
              <Monitor className="w-4 h-4" />
            </div>
            <div className="space-y-0.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-slate-900">
                  Continuous Screen Observer
                </h3>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                    screenObserverEnabled
                      ? "bg-emerald-50 border-emerald-200 text-emerald-700"
                      : "bg-white border-[#e4e7ec] text-slate-500"
                  }`}
                >
                  {screenObserverEnabled ? "Enabled" : "Off"}
                </span>
              </div>
              <p className="text-xs text-slate-500 leading-relaxed">
                Periodically captures consented screen keyframes and tab-focus telemetry for
                multimodal activity analysis.
              </p>
            </div>
          </div>

          <button
            type="button"
            role="switch"
            aria-label="Enable Continuous Screen Observer"
            aria-checked={screenObserverEnabled}
            onClick={() => onScreenObserverEnabledChange(!screenObserverEnabled)}
            className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500/30 ${
              screenObserverEnabled ? "bg-indigo-600" : "bg-slate-200"
            }`}
          >
            <span
              className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${
                screenObserverEnabled ? "translate-x-5" : "translate-x-0"
              }`}
            />
          </button>
        </div>

        <div
          className={`pt-3 border-t border-[#e4e7ec]/70 flex flex-wrap items-center justify-between gap-3 transition ${
            screenObserverEnabled ? "" : "opacity-55 pointer-events-none"
          }`}
        >
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-700">
            <Clock className="w-3.5 h-3.5 text-slate-400" />
            <span>Keyframe Capture Interval</span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {CAPTURE_INTERVAL_OPTIONS.map((sec) => {
              const active = screenCaptureIntervalSeconds === sec;
              return (
                <button
                  key={sec}
                  type="button"
                  disabled={!screenObserverEnabled}
                  onClick={() => onScreenCaptureIntervalSecondsChange(sec)}
                  className={`px-3 py-1.5 rounded-lg border text-xs font-mono font-semibold transition ${
                    active
                      ? "bg-slate-900 text-white border-slate-900 shadow-xs"
                      : "bg-white text-slate-600 border-[#e4e7ec] hover:bg-slate-50 hover:border-slate-300"
                  }`}
                >
                  {sec}s
                </button>
              );
            })}
            {hasCustomInterval && (
              <span className="px-2.5 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50 text-indigo-700 text-xs font-mono font-semibold">
                {screenCaptureIntervalSeconds}s (Custom)
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Sub-card 2: Voice Viva & Code-Explanation Interviewer */}
      <div className="rounded-xl border border-[#e4e7ec] bg-slate-50/50 p-4 space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-start gap-3 min-w-0">
            <div className="w-8 h-8 rounded-xl bg-violet-50 border border-violet-100 text-violet-700 flex items-center justify-center shrink-0 mt-0.5">
              <Mic className="w-4 h-4" />
            </div>
            <div className="space-y-0.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-slate-900">
                  Voice Viva &amp; Code-Explanation
                </h3>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                    voiceVivaEnabled
                      ? "bg-violet-50 border-violet-200 text-violet-700"
                      : "bg-white border-[#e4e7ec] text-slate-500"
                  }`}
                >
                  {voiceVivaEnabled ? "Enabled" : "Off"}
                </span>
              </div>
              <p className="text-xs text-slate-500 leading-relaxed">
                Asks candidates to read code aloud, explain root causes, walk through architecture,
                and propose improvements — recorded and analyzed automatically.
              </p>
            </div>
          </div>

          <button
            type="button"
            role="switch"
            aria-label="Enable Voice Viva and Code-Explanation"
            aria-checked={voiceVivaEnabled}
            onClick={() => onVoiceVivaEnabledChange(!voiceVivaEnabled)}
            className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-violet-500/30 ${
              voiceVivaEnabled ? "bg-violet-600" : "bg-slate-200"
            }`}
          >
            <span
              className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${
                voiceVivaEnabled ? "translate-x-5" : "translate-x-0"
              }`}
            />
          </button>
        </div>

        {voiceVivaEnabled && (
          <div className="pt-4 border-t border-[#e4e7ec]/80 space-y-5">
            {/* Probing Depth & Follow-Up Limits */}
            <div className="grid grid-cols-1 gap-4 rounded-xl bg-white border border-[#e4e7ec] p-4 shadow-[0_1px_1px_rgba(16,24,40,0.02)]">
              {/* Interview Depth */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-800 inline-flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5 text-violet-600" />
                    Interview Depth
                  </span>
                  <span className="text-[11px] text-slate-400">
                    Calibrates oral probing intensity &amp; rubric expectations
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  {VOICE_DEPTH_OPTIONS.map((opt) => {
                    const active = voiceVivaDepth === opt.id;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => onVoiceVivaDepthChange?.(opt.id)}
                        className={`px-3.5 py-2.5 rounded-xl border text-left transition ${
                          active
                            ? "bg-slate-900 border-slate-900 text-white shadow-sm"
                            : "bg-slate-50/60 border-[#e4e7ec] text-slate-700 hover:bg-white hover:border-violet-300"
                        }`}
                      >
                        <div className="text-xs font-semibold leading-tight">{opt.label}</div>
                        <div
                          className={`text-[11px] mt-0.5 leading-snug ${
                            active ? "text-slate-300" : "text-slate-500"
                          }`}
                        >
                          {opt.description}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Follow-Up Question Limit */}
              <div className="pt-3 border-t border-[#f2f4f7] space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-800 inline-flex items-center gap-1.5">
                    <MessageSquareMore className="w-3.5 h-3.5 text-violet-600" />
                    Follow-Up Question Limit
                  </span>
                  <span className="text-[11px] font-mono text-violet-700 bg-violet-50 border border-violet-100 px-2 py-0.5 rounded-full font-medium">
                    {voiceVivaMaxFollowups === 0
                      ? "Strict single answer"
                      : `Up to ${voiceVivaMaxFollowups} follow-up${
                          voiceVivaMaxFollowups === 1 ? "" : "s"
                        } / question`}
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {FOLLOWUP_LIMIT_OPTIONS.map((opt) => {
                    const active = voiceVivaMaxFollowups === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => onVoiceVivaMaxFollowupsChange?.(opt.value)}
                        title={opt.hint}
                        className={`px-3 py-2 rounded-xl border text-left transition ${
                          active
                            ? "bg-slate-900 border-slate-900 text-white shadow-xs"
                            : "bg-slate-50/60 border-[#e4e7ec] text-slate-700 hover:bg-white hover:border-violet-300"
                        }`}
                      >
                        <div className="text-xs font-mono font-semibold">{opt.label}</div>
                        <div
                          className={`text-[10px] mt-0.5 truncate ${
                            active ? "text-slate-300" : "text-slate-400"
                          }`}
                        >
                          {opt.hint}
                        </div>
                      </button>
                    );
                  })}
                </div>

                <p className="text-[11px] text-slate-500">
                  The Voice Agent stops probing automatically once this limit is reached per
                  question.
                </p>
              </div>
            </div>

            {/* Curated Question Bank */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-800 inline-flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-violet-600" />
                  One-Click Engineering Viva Question Bank
                </span>
                <span className="text-[11px] text-slate-400">
                  Click any prompt to add it to this assessment
                </span>
              </div>

              <div className="flex flex-wrap gap-2">
                {VIVA_QUESTION_BANK.map((preset) => {
                  const added = isPresetSelected(preset.text);
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      disabled={added}
                      onClick={() => handleToggleBankQuestion(preset.text)}
                      title={preset.text}
                      className={`px-3 py-2 rounded-xl border text-left transition max-w-full flex items-start gap-2 ${
                        added
                          ? "bg-violet-50/80 border-violet-200 text-violet-800 cursor-default"
                          : "bg-white border-[#e4e7ec] text-slate-700 hover:border-violet-300 hover:bg-violet-50/40"
                      }`}
                    >
                      <span
                        className={`mt-0.5 w-4 h-4 rounded-full flex items-center justify-center shrink-0 ${
                          added
                            ? "bg-violet-600 text-white"
                            : "bg-slate-100 text-slate-500"
                        }`}
                      >
                        {added ? <Check className="w-2.5 h-2.5" /> : <Plus className="w-2.5 h-2.5" />}
                      </span>
                      <span className="text-[11px] leading-snug">
                        <span className="font-semibold text-slate-900 mr-1.5">
                          {preset.tag}:
                        </span>
                        <span className="text-slate-600">{preset.text}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Selected Oral Questions List */}
            <div className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <label className="text-xs font-semibold text-slate-800">
                  Selected Oral Questions ({voiceVivaQuestions.length})
                </label>
                {voiceVivaQuestions.length > 0 && (
                  <button
                    type="button"
                    onClick={() => onVoiceVivaQuestionsChange([])}
                    className="text-[11px] font-medium text-slate-500 hover:text-rose-600 transition"
                  >
                    Clear all
                  </button>
                )}
              </div>

              {voiceVivaQuestions.length > 0 ? (
                <div className="space-y-2">
                  {voiceVivaQuestions.map((question, idx) => (
                    <div
                      key={idx}
                      className="bg-white border border-[#e4e7ec] rounded-xl p-2.5 flex items-start gap-2.5 shadow-[0_1px_1px_rgba(16,24,40,0.02)]"
                    >
                      <span className="px-2 py-1 rounded-lg bg-violet-50 border border-violet-100 text-violet-700 font-mono text-[11px] font-semibold shrink-0 mt-0.5">
                        Q{idx + 1}
                      </span>
                      <textarea
                        rows={2}
                        value={question}
                        onChange={(e) => handleEditQuestion(idx, e.target.value)}
                        aria-label={`Oral question ${idx + 1}`}
                        className="flex-1 text-xs text-slate-800 bg-transparent border border-transparent focus:border-[#d0d5dd] focus:bg-slate-50/40 rounded-lg px-2 py-1 leading-relaxed resize-none focus:outline-none"
                      />
                      <div className="flex items-center gap-1 shrink-0 pt-0.5">
                        <button
                          type="button"
                          disabled={idx === 0}
                          onClick={() => handleMoveQuestion(idx, -1)}
                          title="Move up"
                          className="p-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-35 text-slate-600 transition"
                        >
                          <ChevronUp className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={idx === voiceVivaQuestions.length - 1}
                          onClick={() => handleMoveQuestion(idx, 1)}
                          title="Move down"
                          className="p-1.5 rounded-lg border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-35 text-slate-600 transition"
                        >
                          <ChevronDown className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRemoveQuestion(idx)}
                          title="Remove question"
                          className="p-1.5 rounded-lg border border-rose-200 bg-white hover:bg-rose-50 text-rose-600 transition"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="px-3.5 py-3 rounded-xl bg-white border border-dashed border-[#d0d5dd] text-xs text-slate-500">
                  No custom oral questions added yet. Track-tailored default oral questions will be
                  generated automatically.
                </div>
              )}

              {/* Add Custom Oral Question */}
              <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2 pt-1">
                <input
                  type="text"
                  value={customQuestion}
                  onChange={(e) => setCustomQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      handleAddCustomQuestion();
                    }
                  }}
                  placeholder="Add Custom Oral Question (e.g., Explain your locking strategy and concurrency guarantees...)"
                  className="saas-input flex-1 px-3.5 py-2 rounded-xl text-xs bg-white"
                />
                <button
                  type="button"
                  disabled={!customQuestion.trim()}
                  onClick={handleAddCustomQuestion}
                  className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-40 text-white text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition shrink-0"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Question
                </button>
              </div>

              <p className="text-[11px] text-slate-500">
                Leave empty to automatically use 4 track-tailored default oral questions.
              </p>
            </div>
          </div>
        )}
      </div>
    </section>
  );
};
