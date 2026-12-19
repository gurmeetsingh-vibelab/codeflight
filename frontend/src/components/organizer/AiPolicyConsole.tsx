import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Eye,
  EyeOff,
  FileCode2,
  FileText,
  KeyRound,
  Lock,
  RotateCcw,
  Save,
  Sparkles,
  Terminal
} from "lucide-react";
import { updateAssessmentPolicy } from "../../api/organizerApi";
import {
  AssessmentItem,
  ScoringRubricConfig,
  VoiceVivaDepth
} from "../../types/organizer";
import { BriefLibraryTab, BriefTemplateLibraryModal } from "./BriefTemplateLibraryModal";
import {
  buildDefaultScoringRubric,
  ScoringRubricConfigPanel
} from "./ScoringRubricConfigPanel";
import { TemplateLibraryModal, TemplateLibraryTab } from "./TemplateLibraryModal";
import { VivaQuestionConfig } from "./VivaQuestionConfig";

interface Props {
  assessment: AssessmentItem;
  onBack: () => void;
  onAssessmentUpdated: (updated: AssessmentItem) => void;
  onOpenScoringGuidelines?: () => void;
}

const MODEL_SUGGESTIONS = [
  "gemini-3.5-flash",
  "gemini-3.5-flash-lite",
  "gemini-3.8-flash",
  "gemini-4-neon"
];

const INSTRUCTION_PRESETS: Array<{
  id: string;
  label: string;
  badge: string;
  instructions: string;
}> = [
  {
    id: "socratic",
    label: "Socratic Advisor — No Full Solutions",
    badge: "Recommended",
    instructions:
      "Act as a Socratic engineering advisor. Ask targeted diagnostic questions, highlight architectural trade-offs, and guide the candidate to form and verify hypotheses. Never paste complete drop-in code fixes or reveal the exact solution."
  },
  {
    id: "architecture-docs",
    label: "Architecture & Docs Helper Only",
    badge: "Reference",
    instructions:
      "Serve strictly as a technical reference for language APIs, standard libraries, concurrency primitives, and system design patterns. Do not diagnose the candidate's task bugs directly or author implementation patches."
  },
  {
    id: "minimal-hints",
    label: "Strict Minimal Hints",
    badge: "Exam Strict",
    instructions:
      "Provide concise, high-level conceptual nudges only after the candidate states a clear root-cause hypothesis or debugging observation. Refuse requests to write code, refactor files, or summarize the codebase."
  }
];

export const AiPolicyConsole: React.FC<Props> = ({
  assessment,
  onBack,
  onAssessmentUpdated,
  onOpenScoringGuidelines
}) => {
  const activeAssessment = assessment;

  const [aiHarnessEnabled, setAiHarnessEnabled] = useState(true);
  const [sandboxGeminiEnabled, setSandboxGeminiEnabled] = useState(true);
  const [geminiModel, setGeminiModel] = useState("gemini-2.5-flash");
  const [promptBudget, setPromptBudget] = useState<string>("15");
  const [chatInstructions, setChatInstructions] = useState("");
  const [chatSkillMd, setChatSkillMd] = useState("");
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [libraryTab, setLibraryTab] = useState<TemplateLibraryTab>("bundles");
  const [briefLibraryOpen, setBriefLibraryOpen] = useState(false);
  const [briefLibraryTab, setBriefLibraryTab] = useState<BriefLibraryTab>("problems");
  const [problemStatementMd, setProblemStatementMd] = useState("");
  const [assessmentGuidelinesMd, setAssessmentGuidelinesMd] = useState("");
  const [candidateApiKey, setCandidateApiKey] = useState("");
  const [showApiKey, setShowApiKey] = useState(false);

  // Live Observation & Voice Viva
  const [screenObserverEnabled, setScreenObserverEnabled] = useState(false);
  const [screenCaptureIntervalSeconds, setScreenCaptureIntervalSeconds] = useState(30);
  const [voiceVivaEnabled, setVoiceVivaEnabled] = useState(false);
  const [voiceVivaQuestions, setVoiceVivaQuestions] = useState<string[]>([]);
  const [voiceVivaDepth, setVoiceVivaDepth] = useState<VoiceVivaDepth>("STANDARD");
  const [voiceVivaMaxFollowups, setVoiceVivaMaxFollowups] = useState<number>(1);
  const [scoringRubric, setScoringRubric] = useState<ScoringRubricConfig>(() =>
    assessment.scoring_rubric
      ? { ...assessment.scoring_rubric }
      : buildDefaultScoringRubric(assessment.difficulty, assessment.role_track, {
          voiceVivaEnabled: assessment.voice_viva_enabled ?? false,
          aiHarnessEnabled: assessment.ai_harness_enabled ?? true
        })
  );

  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const hydrateFromAssessment = (a: AssessmentItem) => {
    setAiHarnessEnabled(a.ai_harness_enabled ?? true);
    setSandboxGeminiEnabled(a.sandbox_gemini_api_enabled ?? true);
    setGeminiModel(a.candidate_gemini_model || "gemini-2.5-flash");
    setPromptBudget(
      a.ai_prompt_budget !== null && a.ai_prompt_budget !== undefined
        ? String(a.ai_prompt_budget)
        : ""
    );
    setChatInstructions(a.candidate_chat_instructions ?? "");
    setChatSkillMd(a.candidate_chat_skill_md ?? "");
    setProblemStatementMd(a.problem_statement_md ?? "");
    setAssessmentGuidelinesMd(a.assessment_guidelines_md ?? "");
    setCandidateApiKey(a.candidate_api_key ?? "");
    setScreenObserverEnabled(a.screen_observer_enabled ?? false);
    setScreenCaptureIntervalSeconds(a.screen_capture_interval_seconds ?? 30);
    setVoiceVivaEnabled(a.voice_viva_enabled ?? false);
    setVoiceVivaQuestions(a.voice_viva_questions ? [...a.voice_viva_questions] : []);
    setVoiceVivaDepth(a.voice_viva_depth ?? "STANDARD");
    setVoiceVivaMaxFollowups(a.voice_viva_max_followups ?? 1);
    setScoringRubric(
      a.scoring_rubric
        ? { ...a.scoring_rubric }
        : buildDefaultScoringRubric(a.difficulty, a.role_track, {
            voiceVivaEnabled: a.voice_viva_enabled ?? false,
            aiHarnessEnabled: a.ai_harness_enabled ?? true
          })
    );
    setShowApiKey(false);
    setError(null);
    setSaveMessage(null);
  };

  useEffect(() => {
    if (activeAssessment) {
      hydrateFromAssessment(activeAssessment);
    }
  }, [activeAssessment?.assessment_id]);

  const isDirty = useMemo(() => {
    if (!activeAssessment) return false;
    const savedBudget =
      activeAssessment.ai_prompt_budget !== null &&
      activeAssessment.ai_prompt_budget !== undefined
        ? String(activeAssessment.ai_prompt_budget)
        : "";

    const savedQuestions = activeAssessment.voice_viva_questions ?? [];
    const questionsChanged =
      voiceVivaQuestions.length !== savedQuestions.length ||
      voiceVivaQuestions.some((q, i) => q !== savedQuestions[i]);

    const savedRubric =
      activeAssessment.scoring_rubric ??
      buildDefaultScoringRubric(activeAssessment.difficulty, activeAssessment.role_track, {
        voiceVivaEnabled: activeAssessment.voice_viva_enabled ?? false,
        aiHarnessEnabled: activeAssessment.ai_harness_enabled ?? true
      });
    const rubricChanged =
      scoringRubric.preset_id !== savedRubric.preset_id ||
      scoringRubric.evaluation_context !== savedRubric.evaluation_context ||
      Math.abs(scoringRubric.weight_patch_and_tests - savedRubric.weight_patch_and_tests) > 0.001 ||
      Math.abs(scoringRubric.weight_root_cause - savedRubric.weight_root_cause) > 0.001 ||
      Math.abs(scoringRubric.weight_ai_collab - savedRubric.weight_ai_collab) > 0.001 ||
      Math.abs(scoringRubric.weight_voice_viva - savedRubric.weight_voice_viva) > 0.001 ||
      scoringRubric.voice_viva_separate_score !== savedRubric.voice_viva_separate_score ||
      Math.round(scoringRubric.pass_threshold) !== Math.round(savedRubric.pass_threshold) ||
      scoringRubric.require_must_pass_tests !== savedRubric.require_must_pass_tests;

    return (
      aiHarnessEnabled !== (activeAssessment.ai_harness_enabled ?? true) ||
      sandboxGeminiEnabled !== (activeAssessment.sandbox_gemini_api_enabled ?? true) ||
      geminiModel !== (activeAssessment.candidate_gemini_model || "gemini-2.5-flash") ||
      promptBudget !== savedBudget ||
      chatInstructions !== (activeAssessment.candidate_chat_instructions ?? "") ||
      chatSkillMd !== (activeAssessment.candidate_chat_skill_md ?? "") ||
      problemStatementMd !== (activeAssessment.problem_statement_md ?? "") ||
      assessmentGuidelinesMd !== (activeAssessment.assessment_guidelines_md ?? "") ||
      candidateApiKey !== (activeAssessment.candidate_api_key ?? "") ||
      screenObserverEnabled !== (activeAssessment.screen_observer_enabled ?? false) ||
      screenCaptureIntervalSeconds !== (activeAssessment.screen_capture_interval_seconds ?? 30) ||
      voiceVivaEnabled !== (activeAssessment.voice_viva_enabled ?? false) ||
      voiceVivaDepth !== (activeAssessment.voice_viva_depth ?? "STANDARD") ||
      voiceVivaMaxFollowups !== (activeAssessment.voice_viva_max_followups ?? 1) ||
      questionsChanged ||
      rubricChanged
    );
  }, [
    activeAssessment,
    aiHarnessEnabled,
    sandboxGeminiEnabled,
    geminiModel,
    promptBudget,
    chatInstructions,
    chatSkillMd,
    problemStatementMd,
    assessmentGuidelinesMd,
    candidateApiKey,
    screenObserverEnabled,
    screenCaptureIntervalSeconds,
    voiceVivaEnabled,
    voiceVivaQuestions,
    voiceVivaDepth,
    voiceVivaMaxFollowups,
    scoringRubric
  ]);

  const applyPreset = (preset: (typeof INSTRUCTION_PRESETS)[number]) => {
    setChatInstructions(preset.instructions);
    setSaveMessage(null);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeAssessment) return;
    setSaving(true);
    setError(null);
    setSaveMessage(null);

    try {
      const parsedBudget =
        promptBudget.trim() === "" ? null : Math.max(1, Math.min(200, Number(promptBudget)));
      if (parsedBudget !== null && Number.isNaN(parsedBudget)) {
        throw new Error("Prompt budget must be a valid number between 1 and 200.");
      }

      const totalRubricWeight =
        scoringRubric.weight_patch_and_tests +
        scoringRubric.weight_root_cause +
        scoringRubric.weight_ai_collab +
        (scoringRubric.voice_viva_separate_score ? 0 : scoringRubric.weight_voice_viva);
      if (totalRubricWeight <= 0) {
        throw new Error(
          "Scoring rubric weights cannot all be 0%. Normalize weights or apply a recommended preset."
        );
      }

      const updated = await updateAssessmentPolicy(activeAssessment.assessment_id, {
        ai_harness_enabled: aiHarnessEnabled,
        sandbox_gemini_api_enabled: sandboxGeminiEnabled,
        candidate_gemini_model: geminiModel.trim() || "gemini-2.5-flash",
        ai_prompt_budget: parsedBudget,
        candidate_chat_instructions: chatInstructions.trim(),
        candidate_chat_skill_md: chatSkillMd.trim(),
        problem_statement_md: problemStatementMd.trim(),
        assessment_guidelines_md: assessmentGuidelinesMd.trim(),
        candidate_api_key: candidateApiKey.trim() || null,
        screen_observer_enabled: screenObserverEnabled,
        screen_capture_interval_seconds: screenCaptureIntervalSeconds,
        voice_viva_enabled: voiceVivaEnabled,
        voice_viva_questions: voiceVivaQuestions.map((q) => q.trim()).filter(Boolean),
        voice_viva_depth: voiceVivaDepth,
        voice_viva_max_followups: voiceVivaMaxFollowups,
        scoring_rubric: scoringRubric
      });

      onAssessmentUpdated(updated);
      hydrateFromAssessment(updated);
      setSaveMessage(
        `Settings saved at ${new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit"
        })}. New candidate sessions will use these settings immediately.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save assessment settings.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-4xl space-y-5">
      <button
        type="button"
        onClick={onBack}
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900 transition"
      >
        <ArrowLeft className="w-3.5 h-3.5" /> Back to Assessments
      </button>

      <form onSubmit={handleSave} className="space-y-5">
        {/* Header Card */}
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-1 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold text-slate-900 truncate">
                  {activeAssessment.title}
                </h2>
                <span className="px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 font-mono text-[11px] uppercase font-semibold">
                  {activeAssessment.role_track}
                </span>
                <span className="px-2 py-0.5 rounded-md bg-indigo-50 text-indigo-700 font-mono text-[11px] font-semibold">
                  {activeAssessment.invite_code}
                </span>
              </div>
              <p className="text-xs text-slate-500">
                {activeAssessment.organization_name} · Assessment Content, AI Assistant &amp; API
                Settings
              </p>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {isDirty && (
                <span className="px-2.5 py-1 rounded-full bg-amber-50 border border-amber-200 text-amber-700 text-[11px] font-medium">
                  Unsaved changes
                </span>
              )}
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
              >
                <Save className="w-3.5 h-3.5" />
                {saving ? "Saving..." : "Save Settings"}
              </button>
            </div>
          </div>

          {/* Privacy notice */}
          <div className="p-3.5 rounded-xl bg-slate-50 border border-[#e4e7ec] flex items-start gap-3">
            <div className="w-7 h-7 rounded-lg bg-white border border-[#e4e7ec] text-indigo-600 flex items-center justify-center shrink-0 mt-0.5 shadow-sm">
              <Lock className="w-3.5 h-3.5" />
            </div>
            <div className="text-xs text-slate-600 leading-relaxed">
              <span className="font-semibold text-slate-900">Private Configuration:</span> System
              instructions, skill files, model selection, and API settings are enforced privately
              and never exposed to candidates.
            </div>
          </div>

          {saveMessage && (
            <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
              <span>{saveMessage}</span>
            </div>
          )}

          {error && (
            <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs">
              {error}
            </div>
          )}
        </div>

        {/* Section 1: AI Chat Assistant & Model */}
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
          <div className="flex items-center justify-between gap-4 pb-4 border-b border-[#f2f4f7]">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center">
                <Sparkles className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-900">AI Chat Assistant</h3>
                <p className="text-xs text-slate-500">
                  Allow candidates to chat with an AI assistant guided by your instructions and
                  skill file.
                </p>
              </div>
            </div>

            {/* Tactile Toggle */}
            <button
              type="button"
              role="switch"
              aria-checked={aiHarnessEnabled}
              onClick={() => setAiHarnessEnabled((v) => !v)}
              className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500/30 ${
                aiHarnessEnabled ? "bg-indigo-600" : "bg-slate-200"
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${
                  aiHarnessEnabled ? "translate-x-5" : "translate-x-0"
                }`}
              />
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">
                AI Prompt Budget
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={200}
                  value={promptBudget}
                  onChange={(e) => setPromptBudget(e.target.value)}
                  placeholder="Unlimited"
                  className="saas-input w-full px-3.5 py-2 rounded-xl text-sm font-mono"
                />
                <div className="flex items-center gap-1 shrink-0">
                  {[10, 15, 30].map((val) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => setPromptBudget(String(val))}
                      className={`px-2 py-1.5 rounded-lg border text-[11px] font-mono font-medium transition ${
                        promptBudget === String(val)
                          ? "bg-slate-900 text-white border-slate-900"
                          : "bg-white text-slate-600 border-[#e4e7ec] hover:bg-slate-50"
                      }`}
                    >
                      {val}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => setPromptBudget("")}
                    className={`px-2.5 py-1.5 rounded-lg border text-[11px] font-medium transition ${
                      promptBudget.trim() === ""
                        ? "bg-slate-900 text-white border-slate-900"
                        : "bg-white text-slate-600 border-[#e4e7ec] hover:bg-slate-50"
                    }`}
                  >
                    Unlimited
                  </button>
                </div>
              </div>
              <p className="text-[11px] text-slate-500 mt-1">
                Enforced per session (1–200). Leave empty for no fixed prompt cap.
              </p>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1.5">Model</label>
              <input
                type="text"
                list="policy-gemini-model-suggestions"
                value={geminiModel}
                onChange={(e) => setGeminiModel(e.target.value)}
                placeholder="e.g. gemini-2.5-flash"
                className="saas-input w-full px-3.5 py-2 rounded-xl text-xs font-mono"
              />
              <datalist id="policy-gemini-model-suggestions">
                {MODEL_SUGGESTIONS.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
              <p className="text-[11px] text-slate-500 mt-1">
                Choose a suggested model or type any Gemini model name.
              </p>
            </div>
          </div>
        </div>

        {/* Section 2: System Instructions & Skill File */}
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">System Instructions</h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Applied privately on the server; never shown to candidates.
                </p>
              </div>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setLibraryTab("bundles");
                    setLibraryOpen(true);
                  }}
                  className="px-3 py-1.5 rounded-lg border border-indigo-200 bg-indigo-50/70 hover:bg-indigo-100/70 text-indigo-700 text-xs font-semibold inline-flex items-center gap-1.5 transition"
                >
                  <BookOpen className="w-3.5 h-3.5" />
                  Template Library
                </button>
                <span className="text-[11px] font-mono text-slate-400">
                  {chatInstructions.length} / 3000 chars
                </span>
              </div>
            </div>

            {/* Quick-apply Presets */}
            <div className="space-y-2">
              <div className="text-[11px] font-medium text-slate-500">Quick-Apply Presets:</div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {INSTRUCTION_PRESETS.map((preset) => {
                  const isActive = chatInstructions.trim() === preset.instructions.trim();
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => applyPreset(preset)}
                      className={`p-3 rounded-xl border text-left transition flex flex-col justify-between gap-1.5 ${
                        isActive
                          ? "bg-indigo-50/70 border-indigo-300 ring-1 ring-indigo-200"
                          : "bg-slate-50/60 border-[#e4e7ec] hover:border-slate-300 hover:bg-white"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="text-[10px] font-semibold uppercase tracking-wide text-indigo-600">
                          {preset.badge}
                        </span>
                        {isActive && <CheckCircle2 className="w-3.5 h-3.5 text-indigo-600" />}
                      </div>
                      <div className="text-xs font-semibold text-slate-900 leading-snug">
                        {preset.label}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <textarea
              rows={5}
              maxLength={3000}
              value={chatInstructions}
              onChange={(e) => setChatInstructions(e.target.value)}
              placeholder="Write custom system instructions for the candidate AI assistant..."
              className="saas-input w-full px-4 py-3 rounded-xl text-xs leading-relaxed text-slate-800"
            />
          </div>

          <div className="pt-5 border-t border-[#f2f4f7] space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <FileCode2 className="w-4 h-4 text-indigo-600" />
                <div>
                  <h3 className="text-sm font-semibold text-slate-900 inline-flex items-center gap-2">
                    Assistant Skill File
                    <span className="px-1.5 py-0.5 rounded bg-slate-100 border border-[#e4e7ec] font-mono text-[10px] font-medium text-slate-600">
                      SKILL.md
                    </span>
                  </h3>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Structured Markdown skill instructions, domain context, and behavioral
                    boundaries.
                  </p>
                </div>
              </div>
              <span className="text-[11px] font-mono text-slate-400">
                {chatSkillMd.length} / 10000 chars
              </span>
            </div>

            <textarea
              rows={7}
              maxLength={10000}
              value={chatSkillMd}
              onChange={(e) => setChatSkillMd(e.target.value)}
              placeholder={`# Assistant Skill Guidelines\n\n## Capabilities\n- Discuss architecture trade-offs and diagnostic steps\n\n## Guardrails\n- Do not provide complete drop-in code patches`}
              className="saas-input w-full px-4 py-3 rounded-xl text-xs font-mono leading-relaxed text-slate-800"
            />
          </div>
        </div>

        {/* Section 3: Problem Statement & Assessment Guidelines */}
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#f2f4f7]">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-xl bg-slate-100 border border-[#e4e7ec] text-slate-700 flex items-center justify-center">
                <FileText className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-900">
                  Problem Statement &amp; Assessment Guidelines
                </h3>
                <p className="text-xs text-slate-500">
                  Customize the Markdown content shown in the candidate&apos;s Problem and
                  Instructions tabs.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                setBriefLibraryTab("bundles");
                setBriefLibraryOpen(true);
              }}
              className="px-3 py-1.5 rounded-xl border border-indigo-200 bg-indigo-50/70 hover:bg-indigo-100/70 text-indigo-700 text-xs font-semibold inline-flex items-center gap-1.5 transition"
            >
              <BookOpen className="w-3.5 h-3.5" />
              Brief &amp; Guidelines Library
            </button>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-slate-900">Problem Statement</label>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setBriefLibraryTab("problems");
                    setBriefLibraryOpen(true);
                  }}
                  className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1"
                >
                  <BookOpen className="w-3 h-3" />
                  Browse Problems
                </button>
                <span className="text-[11px] font-mono text-slate-400">
                  {problemStatementMd.length} / 10000 chars
                </span>
              </div>
            </div>
            <p className="text-[11px] text-slate-500">
              Write the full problem statement for candidates, or leave blank to auto-generate from
              the selected scenario.
            </p>
            <textarea
              rows={6}
              maxLength={10000}
              value={problemStatementMd}
              onChange={(e) => setProblemStatementMd(e.target.value)}
              placeholder="Write the full Markdown problem statement for candidates..."
              className="saas-input w-full px-4 py-3 rounded-xl text-xs font-mono leading-relaxed text-slate-800"
            />
          </div>

          <div className="space-y-2 pt-3 border-t border-[#f2f4f7]">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-semibold text-slate-900">Assessment Guidelines</label>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    setBriefLibraryTab("guidelines");
                    setBriefLibraryOpen(true);
                  }}
                  className="text-[11px] font-semibold text-indigo-600 hover:text-indigo-800 inline-flex items-center gap-1"
                >
                  <BookOpen className="w-3 h-3" />
                  Browse Guidelines
                </button>
                <span className="text-[11px] font-mono text-slate-400">
                  {assessmentGuidelinesMd.length} / 10000 chars
                </span>
              </div>
            </div>
            <p className="text-[11px] text-slate-500">
              Write instructions, expectations, and rules shown in the candidate&apos;s Instructions
              tab.
            </p>
            <textarea
              rows={5}
              maxLength={10000}
              value={assessmentGuidelinesMd}
              onChange={(e) => setAssessmentGuidelinesMd(e.target.value)}
              placeholder="Write instructions, expectations, and rules for candidates..."
              className="saas-input w-full px-4 py-3 rounded-xl text-xs font-mono leading-relaxed text-slate-800"
            />
          </div>
        </div>

        {/* Section 4: Provide Gemini API Key */}
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
          <div className="flex items-center justify-between gap-4 pb-4 border-b border-[#f2f4f7]">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-xl bg-emerald-50 border border-emerald-100 text-emerald-700 flex items-center justify-center">
                <KeyRound className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-semibold text-slate-900">Provide Gemini API Key</h3>
                <p className="text-xs text-slate-500">
                  Give candidates access to your Gemini API key for custom scripts or workflows
                  inside their workspace.
                </p>
              </div>
            </div>

            <button
              type="button"
              role="switch"
              aria-checked={sandboxGeminiEnabled}
              onClick={() => setSandboxGeminiEnabled((v) => !v)}
              className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors focus:outline-none focus:ring-2 focus:ring-indigo-500/30 ${
                sandboxGeminiEnabled ? "bg-indigo-600" : "bg-slate-200"
              }`}
            >
              <span
                className={`pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${
                  sandboxGeminiEnabled ? "translate-x-5" : "translate-x-0"
                }`}
              />
            </button>
          </div>

          <div className={`space-y-3 ${!sandboxGeminiEnabled ? "opacity-55" : ""}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="text-xs font-medium text-slate-700">Gemini API Key</label>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  candidateApiKey.trim()
                    ? "bg-indigo-50 text-indigo-700 border-indigo-200"
                    : "bg-slate-50 text-slate-600 border-[#e4e7ec]"
                }`}
              >
                {candidateApiKey.trim() ? "Key Configured" : "Optional"}
              </span>
            </div>

            <div className="relative flex items-center gap-2">
              <div className="relative flex-1">
                <input
                  type={showApiKey ? "text" : "password"}
                  disabled={!sandboxGeminiEnabled}
                  value={candidateApiKey}
                  onChange={(e) => setCandidateApiKey(e.target.value)}
                  autoComplete="off"
                  placeholder="Paste your Gemini API key..."
                  className="saas-input w-full pl-3.5 pr-10 py-2.5 rounded-xl text-xs font-mono disabled:bg-slate-50 disabled:text-slate-400"
                />
                <button
                  type="button"
                  disabled={!sandboxGeminiEnabled}
                  onClick={() => setShowApiKey((v) => !v)}
                  title={showApiKey ? "Hide API key" : "Reveal API key"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 rounded-md text-slate-400 hover:text-slate-700 disabled:opacity-40"
                >
                  {showApiKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
              {candidateApiKey && sandboxGeminiEnabled && (
                <button
                  type="button"
                  onClick={() => setCandidateApiKey("")}
                  className="px-3 py-2.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 text-xs font-medium text-slate-600 shrink-0"
                >
                  Clear
                </button>
              )}
            </div>

            <div className="p-3 rounded-xl bg-slate-50 border border-[#e4e7ec] text-[11px] text-slate-600 flex items-start gap-2.5 leading-relaxed">
              <Terminal className="w-3.5 h-3.5 text-slate-400 shrink-0 mt-0.5" />
              <div>
                When enabled, your API key is exported in the candidate terminal as{" "}
                <code className="px-1 py-0.5 rounded bg-white border border-[#e4e7ec] text-slate-800">
                  CANDIDATE_GEMINI_API_KEY
                </code>{" "}
                for optional scripts or workflows.
              </div>
            </div>
          </div>
        </div>

        {/* Section 5: Live Observation & Voice Viva */}
        <VivaQuestionConfig
          screenObserverEnabled={screenObserverEnabled}
          onScreenObserverEnabledChange={setScreenObserverEnabled}
          screenCaptureIntervalSeconds={screenCaptureIntervalSeconds}
          onScreenCaptureIntervalSecondsChange={setScreenCaptureIntervalSeconds}
          voiceVivaEnabled={voiceVivaEnabled}
          onVoiceVivaEnabledChange={setVoiceVivaEnabled}
          voiceVivaQuestions={voiceVivaQuestions}
          onVoiceVivaQuestionsChange={setVoiceVivaQuestions}
          voiceVivaDepth={voiceVivaDepth}
          onVoiceVivaDepthChange={setVoiceVivaDepth}
          voiceVivaMaxFollowups={voiceVivaMaxFollowups}
          onVoiceVivaMaxFollowupsChange={setVoiceVivaMaxFollowups}
        />

        {/* Section 6: Scoring Profile & Weightages */}
        <ScoringRubricConfigPanel
          difficulty={activeAssessment.difficulty}
          roleTrack={activeAssessment.role_track}
          voiceVivaEnabled={voiceVivaEnabled}
          aiHarnessEnabled={aiHarnessEnabled}
          value={scoringRubric}
          onChange={setScoringRubric}
          onOpenGuidelines={onOpenScoringGuidelines}
        />

        {/* Footer Save Bar */}
        <div className="flex items-center justify-between pt-1">
          <button
            type="button"
            disabled={!isDirty || saving}
            onClick={() => hydrateFromAssessment(activeAssessment)}
            className="px-3.5 py-2 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 disabled:opacity-40 text-xs font-semibold text-slate-700 inline-flex items-center gap-1.5 transition"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Reset Changes
          </button>

          <button
            type="submit"
            disabled={saving}
            className="px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-50 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-sm"
          >
            <Save className="w-3.5 h-3.5" />
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </form>

      <TemplateLibraryModal
        open={libraryOpen}
        initialTab={libraryTab}
        onClose={() => setLibraryOpen(false)}
        onApplyInstructions={(content, name) => {
          setChatInstructions(content);
          setSaveMessage(`Loaded "${name}" — click Save Settings to apply.`);
        }}
        onApplySkillMd={(content, name) => {
          setChatSkillMd(content);
          setSaveMessage(`Loaded "${name}" skill file — click Save Settings to apply.`);
        }}
        onApplyBundle={(instructions, skillMd, name) => {
          setChatInstructions(instructions);
          setChatSkillMd(skillMd);
          setSaveMessage(`Loaded "${name}" preset — click Save Settings to apply.`);
        }}
      />

      <BriefTemplateLibraryModal
        open={briefLibraryOpen}
        initialTab={briefLibraryTab}
        onClose={() => setBriefLibraryOpen(false)}
        onApplyProblem={(content, name) => {
          setProblemStatementMd(content);
          setSaveMessage(`Loaded "${name}" problem statement — click Save Settings to apply.`);
        }}
        onApplyGuidelines={(content, name) => {
          setAssessmentGuidelinesMd(content);
          setSaveMessage(`Loaded "${name}" guidelines — click Save Settings to apply.`);
        }}
        onApplyBundle={(problemMd, guidelinesMd, name) => {
          setProblemStatementMd(problemMd);
          setAssessmentGuidelinesMd(guidelinesMd);
          setSaveMessage(`Loaded "${name}" brief pack — click Save Settings to apply.`);
        }}
      />
    </div>
  );
};
