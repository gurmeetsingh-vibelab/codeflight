import React, { useMemo, useState } from "react";
import {
  AlertCircle,
  BookOpenCheck,
  Briefcase,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  GraduationCap,
  Mic,
  Scale,
  ShieldCheck,
  Sparkles,
  Wand2
} from "lucide-react";
import { formatDifficultyLabel, formatTrackLabel } from "../../data/assessmentCatalog";
import { EvaluationContext, ScoringRubricConfig } from "../../types/organizer";

export interface ScoringRubricConfigPanelProps {
  stepLabel?: string;
  difficulty: string;
  roleTrack: string;
  voiceVivaEnabled: boolean;
  aiHarnessEnabled: boolean;
  value: ScoringRubricConfig;
  onChange: (next: ScoringRubricConfig) => void;
  onOpenGuidelines?: () => void;
}

interface PresetDescriptor {
  presetId: string;
  label: string;
  evaluationContext: EvaluationContext;
  weightPatch: number;
  weightRootCause: number;
  weightAiCollab: number;
  passThreshold: number;
  requireMustPassTests: boolean;
  summary: string;
}

const ACADEMIC_LEVELS = new Set([
  "academic_foundations",
  "academic_core",
  "academic_upper",
  "academic_capstone",
  "freshman",
  "sophomore",
  "junior_undergrad",
  "senior_undergrad"
]);

const ACADEMIC_TRACKS = new Set([
  "cs_foundations",
  "dsa_algorithms",
  "systems_os",
  "dbms_sql",
  "software_capstone"
]);

export function inferEvaluationContext(difficulty: string, roleTrack: string): EvaluationContext {
  const normDiff = (difficulty || "").toLowerCase();
  const normTrack = (roleTrack || "").toLowerCase();
  if (
    normDiff.startsWith("academic_") ||
    ACADEMIC_LEVELS.has(normDiff) ||
    ACADEMIC_TRACKS.has(normTrack)
  ) {
    return "UNIVERSITY_EXAM";
  }
  return "INDUSTRY_HIRING";
}

function getBasePresetDescriptor(
  difficulty: string,
  roleTrack: string,
  contextOverride?: EvaluationContext
): PresetDescriptor {
  const normDiff = (difficulty || "senior").toLowerCase();
  const inferred = inferEvaluationContext(normDiff, roleTrack);
  const ctx = contextOverride ?? inferred;

  if (ctx === "UNIVERSITY_EXAM") {
    if (normDiff === "academic_foundations" || normDiff === "freshman") {
      return {
        presetId: "university_year1",
        label: "University · Year 1 Foundations",
        evaluationContext: "UNIVERSITY_EXAM",
        weightPatch: 0.45,
        weightRootCause: 0.35,
        weightAiCollab: 0.2,
        passThreshold: 58,
        requireMustPassTests: false,
        summary: "Partial-credit friendly grading focused on core programming logic and basic debugging."
      };
    }
    if (normDiff === "academic_core" || normDiff === "sophomore") {
      return {
        presetId: "university_year2",
        label: "University · Year 2 Core Systems",
        evaluationContext: "UNIVERSITY_EXAM",
        weightPatch: 0.45,
        weightRootCause: 0.35,
        weightAiCollab: 0.2,
        passThreshold: 62,
        requireMustPassTests: false,
        summary: "Balanced data structures & OOP rubric with partial credit for sound methodology."
      };
    }
    if (normDiff === "academic_capstone" || normDiff === "senior_undergrad") {
      return {
        presetId: "university_upper",
        label: "University · Year 4 Capstone",
        evaluationContext: "UNIVERSITY_EXAM",
        weightPatch: 0.4,
        weightRootCause: 0.35,
        weightAiCollab: 0.25,
        passThreshold: 68,
        requireMustPassTests: true,
        summary: "Capstone & graduate readiness rubric requiring mandatory verification tests."
      };
    }
    return {
      presetId: "university_upper",
      label: "University · Year 3 Upper Division",
      evaluationContext: "UNIVERSITY_EXAM",
      weightPatch: 0.4,
      weightRootCause: 0.35,
      weightAiCollab: 0.25,
      passThreshold: 65,
      requireMustPassTests: true,
      summary: "Upper-division systems & lab calibration balancing correctness and diagnostic rigor."
    };
  }

  if (normDiff === "junior") {
    return {
      presetId: "industry_junior",
      label: "Industry · Junior Engineer",
      evaluationContext: "INDUSTRY_HIRING",
      weightPatch: 0.4,
      weightRootCause: 0.35,
      weightAiCollab: 0.25,
      passThreshold: 68,
      requireMustPassTests: true,
      summary: "Clean bug resolution, test verification, and disciplined AI guidance."
    };
  }
  if (normDiff === "mid") {
    return {
      presetId: "industry_mid",
      label: "Industry · Mid-Level Engineer",
      evaluationContext: "INDUSTRY_HIRING",
      weightPatch: 0.35,
      weightRootCause: 0.35,
      weightAiCollab: 0.3,
      passThreshold: 70,
      requireMustPassTests: true,
      summary: "Independent root-cause isolation, regression safety, and strong AI oversight."
    };
  }
  if (normDiff === "staff") {
    return {
      presetId: "industry_staff",
      label: "Industry · Staff / Principal Engineer",
      evaluationContext: "INDUSTRY_HIRING",
      weightPatch: 0.35,
      weightRootCause: 0.4,
      weightAiCollab: 0.25,
      passThreshold: 78,
      requireMustPassTests: true,
      summary: "High-bar systems judgment, minimal-blast-radius fixes, and architectural precision."
    };
  }
  return {
    presetId: "industry_senior",
    label: "Industry · Senior Engineer",
    evaluationContext: "INDUSTRY_HIRING",
    weightPatch: 0.35,
    weightRootCause: 0.35,
    weightAiCollab: 0.3,
    passThreshold: 72,
    requireMustPassTests: true,
    summary: "Production-grade root-cause diagnosis, verification discipline, and AI stewardship."
  };
}

function getRoleEmphasisNote(roleTrack: string): string {
  switch ((roleTrack || "").toLowerCase()) {
    case "qa":
      return "QA emphasis: heightened focus on edge-case test hardening and regression proof.";
    case "security":
      return "AppSec emphasis: strict remediation precision, exploit prevention, and root-cause clarity.";
    case "devops":
    case "aiops":
      return "Reliability emphasis: diagnostic workflow, telemetry verification, and safe recovery.";
    case "mlops":
    case "data_engineering":
      return "Pipeline emphasis: data integrity, schema/flow diagnostics, and end-to-end verification.";
    case "frontend":
    case "fullstack":
      return "Product systems emphasis: clean state flow, UI/API contract safety, and test coverage.";
    case "cs_foundations":
    case "dsa_algorithms":
      return "Core CS emphasis: algorithmic correctness, edge cases, and clear conceptual understanding.";
    case "systems_os":
    case "dbms_sql":
      return "Systems lab emphasis: concurrency, memory/ACID invariants, and methodical debugging.";
    default:
      return "Systems engineering emphasis: clean targeted patch, root-cause rigor, and test verification.";
  }
}

function normalizePercentages(raw: [number, number, number, number]): [number, number, number, number] {
  const safe = raw.map((n) => Math.max(0, Math.round(n))) as [number, number, number, number];
  const sum = safe[0] + safe[1] + safe[2] + safe[3];
  if (sum <= 0) {
    return [40, 35, 25, 0];
  }
  const scaled = safe.map((v) => Math.floor((v / sum) * 100)) as [number, number, number, number];
  let remainder = 100 - (scaled[0] + scaled[1] + scaled[2] + scaled[3]);
  const order = [0, 1, 2, 3].sort((a, b) => {
    const fracA = (safe[a] / sum) * 100 - scaled[a];
    const fracB = (safe[b] / sum) * 100 - scaled[b];
    if (fracB !== fracA) return fracB - fracA;
    return safe[b] - safe[a];
  });
  let idx = 0;
  while (remainder > 0 && idx < order.length) {
    const target = order[idx];
    if (safe[target] > 0) {
      scaled[target] += 1;
      remainder -= 1;
    }
    idx += 1;
  }
  return scaled;
}

const ROLE_WEIGHT_DELTAS: Record<string, [number, number, number]> = {
  sde: [0, 0, 0],
  frontend: [0.02, -0.02, 0],
  fullstack: [0, 0, 0],
  data_engineering: [0.03, 0.02, -0.05],
  devops: [0, 0.05, -0.05],
  security: [0, 0.05, -0.05],
  qa: [0.07, -0.02, -0.05],
  mlops: [0.03, 0.02, -0.05],
  aiops: [0, 0.05, -0.05],
  greenfield: [0.05, -0.02, -0.03],
  cs_foundations: [0.03, 0.02, -0.05],
  dsa_algorithms: [0.05, 0, -0.05],
  systems_os: [0.02, 0.03, -0.05],
  dbms_sql: [0.03, 0.02, -0.05],
  software_capstone: [0.02, 0.03, -0.05]
};

export function buildDefaultScoringRubric(
  difficulty: string,
  roleTrack: string,
  options?: {
    voiceVivaEnabled?: boolean;
    aiHarnessEnabled?: boolean;
    evaluationContext?: EvaluationContext;
    blendVoiceViva?: boolean;
  }
): ScoringRubricConfig {
  const desc = getBasePresetDescriptor(difficulty, roleTrack, options?.evaluationContext);
  const normRole = (roleTrack || "sde").toLowerCase();
  const [dp, dr, da] = ROLE_WEIGHT_DELTAS[normRole] ?? [0, 0, 0];

  const rawPatch = Math.max(0.15, desc.weightPatch + dp);
  const rawRoot = Math.max(0.15, desc.weightRootCause + dr);
  const rawAi =
    options?.aiHarnessEnabled === false ? 0 : Math.max(0.1, desc.weightAiCollab + da);

  const techSumRaw = rawPatch + rawRoot + rawAi;
  let patchPct = Math.round((rawPatch / techSumRaw) * 100);
  let rootPct = Math.round((rawRoot / techSumRaw) * 100);
  let aiPct = Math.max(0, 100 - patchPct - rootPct);
  let voicePct = 0;

  const blendVoice = Boolean(options?.blendVoiceViva);
  if (blendVoice) {
    voicePct = 15;
    const techTarget = 100 - voicePct;
    const [p, r, a] = normalizePercentages([patchPct, rootPct, aiPct, 0]);
    const techSum = Math.max(1, p + r + a);
    patchPct = Math.round((p / techSum) * techTarget);
    rootPct = Math.round((r / techSum) * techTarget);
    aiPct = Math.max(0, techTarget - patchPct - rootPct);
  }

  return {
    preset_id: desc.presetId,
    evaluation_context: desc.evaluationContext,
    weight_patch_and_tests: Number((patchPct / 100).toFixed(2)),
    weight_root_cause: Number((rootPct / 100).toFixed(2)),
    weight_ai_collab: Number((aiPct / 100).toFixed(2)),
    weight_voice_viva: Number((voicePct / 100).toFixed(2)),
    voice_viva_separate_score: !blendVoice,
    pass_threshold: desc.passThreshold,
    require_must_pass_tests: desc.requireMustPassTests
  };
}

export const ScoringRubricConfigPanel: React.FC<ScoringRubricConfigPanelProps> = ({
  stepLabel,
  difficulty,
  roleTrack,
  voiceVivaEnabled,
  aiHarnessEnabled,
  value,
  onChange,
  onOpenGuidelines
}) => {
  const [inlineGuideOpen, setInlineGuideOpen] = useState(false);

  const recommendedDescriptor = useMemo(
    () => getBasePresetDescriptor(difficulty, roleTrack, value.evaluation_context),
    [difficulty, roleTrack, value.evaluation_context]
  );

  const recommendedRubric = useMemo(
    () =>
      buildDefaultScoringRubric(difficulty, roleTrack, {
        voiceVivaEnabled,
        aiHarnessEnabled,
        evaluationContext: value.evaluation_context,
        blendVoiceViva: !value.voice_viva_separate_score && value.weight_voice_viva > 0
      }),
    [
      difficulty,
      roleTrack,
      voiceVivaEnabled,
      aiHarnessEnabled,
      value.evaluation_context,
      value.voice_viva_separate_score,
      value.weight_voice_viva
    ]
  );

  const patchPct = Math.round((value.weight_patch_and_tests ?? 0) * 100);
  const rootPct = Math.round((value.weight_root_cause ?? 0) * 100);
  const aiPct = Math.round((value.weight_ai_collab ?? 0) * 100);
  const voicePct = value.voice_viva_separate_score
    ? 0
    : Math.round((value.weight_voice_viva ?? 0) * 100);

  const totalPct = patchPct + rootPct + aiPct + voicePct;
  const isSumExact = totalPct === 100;
  const isZeroTotal = totalPct === 0;

  const isCustomized =
    value.preset_id === "custom" ||
    Math.abs(value.weight_patch_and_tests - recommendedRubric.weight_patch_and_tests) > 0.005 ||
    Math.abs(value.weight_root_cause - recommendedRubric.weight_root_cause) > 0.005 ||
    Math.abs(value.weight_ai_collab - recommendedRubric.weight_ai_collab) > 0.005 ||
    Math.abs(value.weight_voice_viva - recommendedRubric.weight_voice_viva) > 0.005 ||
    Math.round(value.pass_threshold) !== Math.round(recommendedRubric.pass_threshold) ||
    value.require_must_pass_tests !== recommendedRubric.require_must_pass_tests;

  const handleApplyRecommended = (ctxOverride?: EvaluationContext) => {
    const next = buildDefaultScoringRubric(difficulty, roleTrack, {
      voiceVivaEnabled,
      aiHarnessEnabled,
      evaluationContext: ctxOverride ?? value.evaluation_context,
      blendVoiceViva: false
    });
    onChange(next);
  };

  const handleContextSwitch = (ctx: EvaluationContext) => {
    if (ctx === value.evaluation_context) return;
    if (!isCustomized) {
      handleApplyRecommended(ctx);
      return;
    }
    const nextDesc = getBasePresetDescriptor(difficulty, roleTrack, ctx);
    onChange({
      ...value,
      evaluation_context: ctx,
      preset_id: "custom",
      pass_threshold: nextDesc.passThreshold,
      require_must_pass_tests: nextDesc.requireMustPassTests
    });
  };

  const handleWeightChange = (
    field: "weight_patch_and_tests" | "weight_root_cause" | "weight_ai_collab" | "weight_voice_viva",
    rawPct: number
  ) => {
    const clamped = Math.max(0, Math.min(100, Number.isFinite(rawPct) ? Math.round(rawPct) : 0));
    const fraction = Number((clamped / 100).toFixed(2));
    onChange({
      ...value,
      preset_id: "custom",
      [field]: fraction,
      ...(field === "weight_voice_viva" ? { voice_viva_separate_score: clamped === 0 } : {})
    });
  };

  const handleVoiceScoringMode = (separate: boolean) => {
    if (separate) {
      // Redistribute any blended voice weight back across the 3 technical pillars cleanly to 100%
      const [p, r, a] = normalizePercentages([
        patchPct || 40,
        rootPct || 35,
        aiPct || 25,
        0
      ]);
      onChange({
        ...value,
        preset_id: "custom",
        weight_patch_and_tests: Number((p / 100).toFixed(2)),
        weight_root_cause: Number((r / 100).toFixed(2)),
        weight_ai_collab: Number((a / 100).toFixed(2)),
        weight_voice_viva: 0,
        voice_viva_separate_score: true
      });
    } else {
      // Blend Voice Viva at 15% (or keep existing non-zero weight) and scale remaining 3 to 85%
      const targetVoice = voicePct > 0 ? Math.min(50, voicePct) : 15;
      const remaining = 100 - targetVoice;
      const [pNorm, rNorm, aNorm] = normalizePercentages([
        patchPct || 40,
        rootPct || 35,
        aiPct || 25,
        0
      ]);
      const pScaled = Math.round((pNorm / 100) * remaining);
      const rScaled = Math.round((rNorm / 100) * remaining);
      const aScaled = Math.max(0, remaining - pScaled - rScaled);
      onChange({
        ...value,
        preset_id: "custom",
        weight_patch_and_tests: Number((pScaled / 100).toFixed(2)),
        weight_root_cause: Number((rScaled / 100).toFixed(2)),
        weight_ai_collab: Number((aScaled / 100).toFixed(2)),
        weight_voice_viva: Number((targetVoice / 100).toFixed(2)),
        voice_viva_separate_score: false
      });
    }
  };

  const handleNormalize = () => {
    if (isZeroTotal) {
      handleApplyRecommended();
      return;
    }
    const [p, r, a, v] = normalizePercentages([
      patchPct,
      rootPct,
      aiPct,
      value.voice_viva_separate_score ? 0 : voicePct
    ]);
    onChange({
      ...value,
      preset_id: "custom",
      weight_patch_and_tests: Number((p / 100).toFixed(2)),
      weight_root_cause: Number((r / 100).toFixed(2)),
      weight_ai_collab: Number((a / 100).toFixed(2)),
      weight_voice_viva: Number((v / 100).toFixed(2)),
      voice_viva_separate_score: v === 0
    });
  };

  const barScale = totalPct > 0 ? totalPct : 100;

  const weightRows: Array<{
    key: "weight_patch_and_tests" | "weight_root_cause" | "weight_ai_collab";
    label: string;
    subtitle: string;
    pct: number;
    dotClass: string;
    accentClass: string;
  }> = [
    {
      key: "weight_patch_and_tests",
      label: "Patch & Verification Tests",
      subtitle: "Hidden test execution, targeted diff precision, and regression safety.",
      pct: patchPct,
      dotClass: "bg-emerald-500",
      accentClass: "accent-emerald-600"
    },
    {
      key: "weight_root_cause",
      label: "Diagnostic & Root Cause",
      subtitle: "Codebase exploration order, hypothesis formation, and verification rigor.",
      pct: rootPct,
      dotClass: "bg-indigo-500",
      accentClass: "accent-indigo-600"
    },
    {
      key: "weight_ai_collab",
      label: "AI Collaboration & Oversight",
      subtitle: aiHarnessEnabled
        ? "Prompt specificity, hypothesis-first questioning, and review of AI suggestions."
        : "AI Chat is disabled — evaluates independent craftsmanship and solo verification.",
      pct: aiPct,
      dotClass: "bg-sky-500",
      accentClass: "accent-sky-600"
    }
  ];

  return (
    <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
      {/* Header */}
      <div className="pb-4 border-b border-[#f2f4f7] flex flex-wrap items-start justify-between gap-3">
        <div>
          {stepLabel && (
            <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
              {stepLabel}
            </div>
          )}
          <h2 className="text-base font-semibold text-slate-900 mt-0.5 flex items-center gap-2">
            <Scale className="w-4 h-4 text-indigo-600" />
            Scoring Profile &amp; Weightages
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Calibrate university exam vs. industry hiring bands, composite weightages, pass bar, and
            Voice Viva separation.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            if (onOpenGuidelines) {
              onOpenGuidelines();
            } else {
              setInlineGuideOpen((v) => !v);
            }
          }}
          className="px-3.5 py-2 rounded-xl border border-indigo-200 bg-indigo-50/70 hover:bg-indigo-100/70 text-indigo-700 text-xs font-semibold inline-flex items-center gap-1.5 transition shrink-0"
        >
          <BookOpenCheck className="w-3.5 h-3.5" />
          <span>Read Full Scoring Guidelines</span>
          {!onOpenGuidelines &&
            (inlineGuideOpen ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            ))}
        </button>
      </div>

      {/* Evaluation Context Switcher */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <button
          type="button"
          onClick={() => handleContextSwitch("UNIVERSITY_EXAM")}
          className={`p-3.5 rounded-xl border text-left transition flex items-start gap-3 ${
            value.evaluation_context === "UNIVERSITY_EXAM"
              ? "bg-slate-900 border-slate-900 text-white shadow-sm"
              : "bg-slate-50/60 border-[#e4e7ec] text-slate-700 hover:bg-white hover:border-slate-300"
          }`}
        >
          <span
            className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 mt-0.5 ${
              value.evaluation_context === "UNIVERSITY_EXAM"
                ? "bg-white/15 text-indigo-200"
                : "bg-white border border-[#e4e7ec] text-indigo-600"
            }`}
          >
            <GraduationCap className="w-4 h-4" />
          </span>
          <div className="min-w-0">
            <div className="text-xs font-semibold">University Exam</div>
            <div
              className={`text-[11px] mt-0.5 leading-snug ${
                value.evaluation_context === "UNIVERSITY_EXAM" ? "text-slate-300" : "text-slate-500"
              }`}
            >
              Academic bands (A–C / Needs Review) &amp; optional partial credit for Years 1–4.
            </div>
          </div>
        </button>

        <button
          type="button"
          onClick={() => handleContextSwitch("INDUSTRY_HIRING")}
          className={`p-3.5 rounded-xl border text-left transition flex items-start gap-3 ${
            value.evaluation_context === "INDUSTRY_HIRING"
              ? "bg-slate-900 border-slate-900 text-white shadow-sm"
              : "bg-slate-50/60 border-[#e4e7ec] text-slate-700 hover:bg-white hover:border-slate-300"
          }`}
        >
          <span
            className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 mt-0.5 ${
              value.evaluation_context === "INDUSTRY_HIRING"
                ? "bg-white/15 text-emerald-200"
                : "bg-white border border-[#e4e7ec] text-emerald-700"
            }`}
          >
            <Briefcase className="w-4 h-4" />
          </span>
          <div className="min-w-0">
            <div className="text-xs font-semibold">Industry Hiring</div>
            <div
              className={`text-[11px] mt-0.5 leading-snug ${
                value.evaluation_context === "INDUSTRY_HIRING" ? "text-slate-300" : "text-slate-500"
              }`}
            >
              Hiring recommendations (Strong Hire → No Hire) calibrated for Junior to Staff+.
            </div>
          </div>
        </button>
      </div>

      {/* Level & Role Auto-Preset Bar */}
      <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/40 p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-900">
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
              {recommendedDescriptor.label}
            </span>
            <span className="px-2 py-0.5 rounded-md bg-white border border-indigo-200/70 text-[10px] font-semibold text-indigo-700">
              {formatTrackLabel(roleTrack)}
            </span>
            {difficulty && (
              <span className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] text-[10px] font-medium text-slate-600">
                {formatDifficultyLabel(difficulty)}
              </span>
            )}
            {isCustomized ? (
              <span className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 text-[10px] font-semibold">
                Custom Weights
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10px] font-semibold inline-flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" /> Recommended Active
              </span>
            )}
          </div>
          <p className="text-[11px] text-slate-600 leading-relaxed">
            {recommendedDescriptor.summary} {getRoleEmphasisNote(roleTrack)}
          </p>
        </div>

        <button
          type="button"
          onClick={() => handleApplyRecommended()}
          className="px-3.5 py-2 rounded-xl bg-white hover:bg-slate-50 border border-indigo-200 text-indigo-700 text-xs font-semibold inline-flex items-center gap-1.5 transition shadow-xs shrink-0"
        >
          <Wand2 className="w-3.5 h-3.5" />
          Apply Recommended Preset
        </button>
      </div>

      {/* Live 100% Stacked Weightage Bar */}
      <div className="rounded-xl border border-[#e4e7ec] bg-slate-50/60 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-semibold text-slate-800">
            Composite Evaluation Weightage Distribution
          </div>
          <div className="flex items-center gap-2">
            {isZeroTotal ? (
              <span className="px-2.5 py-0.5 rounded-full bg-rose-50 border border-rose-200 text-rose-700 font-mono text-[11px] font-semibold inline-flex items-center gap-1">
                <AlertCircle className="w-3 h-3" /> Total: 0%
              </span>
            ) : isSumExact ? (
              <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 font-mono text-[11px] font-semibold inline-flex items-center gap-1">
                <CheckCircle2 className="w-3 h-3" /> Total: 100%
              </span>
            ) : (
              <span className="px-2.5 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 font-mono text-[11px] font-semibold inline-flex items-center gap-1">
                <AlertCircle className="w-3 h-3" /> Total: {totalPct}%
              </span>
            )}
            {!isSumExact && (
              <button
                type="button"
                onClick={handleNormalize}
                className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-semibold transition shadow-xs"
              >
                Normalize to 100%
              </button>
            )}
          </div>
        </div>

        <div className="h-3 w-full rounded-full bg-slate-200/80 overflow-hidden flex">
          {patchPct > 0 && (
            <div
              className="bg-emerald-500 h-full transition-all duration-200"
              style={{ width: `${(patchPct / barScale) * 100}%` }}
              title={`Patch & Verification Tests: ${patchPct}%`}
            />
          )}
          {rootPct > 0 && (
            <div
              className="bg-indigo-500 h-full transition-all duration-200"
              style={{ width: `${(rootPct / barScale) * 100}%` }}
              title={`Diagnostic & Root Cause: ${rootPct}%`}
            />
          )}
          {aiPct > 0 && (
            <div
              className="bg-sky-500 h-full transition-all duration-200"
              style={{ width: `${(aiPct / barScale) * 100}%` }}
              title={`AI Collaboration & Oversight: ${aiPct}%`}
            />
          )}
          {voicePct > 0 && (
            <div
              className="bg-violet-500 h-full transition-all duration-200"
              style={{ width: `${(voicePct / barScale) * 100}%` }}
              title={`Voice Viva (Oral Defense): ${voicePct}%`}
            />
          )}
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
            Patch &amp; Tests <strong className="font-mono text-slate-900">{patchPct}%</strong>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-indigo-500" />
            Root Cause <strong className="font-mono text-slate-900">{rootPct}%</strong>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-sky-500" />
            AI Collab <strong className="font-mono text-slate-900">{aiPct}%</strong>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-violet-500" />
            Voice Viva{" "}
            <strong className="font-mono text-slate-900">
              {value.voice_viva_separate_score ? "Separate (0%)" : `${voicePct}%`}
            </strong>
          </span>
        </div>
      </div>

      {/* 4 Weightage Controls */}
      <div className="space-y-3">
        {weightRows.map((row) => (
          <div
            key={row.key}
            className="rounded-xl border border-[#e4e7ec] bg-white p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          >
            <div className="min-w-0 flex-1 space-y-0.5">
              <div className="flex items-center gap-2">
                <span className={`w-2.5 h-2.5 rounded-full shrink-0 ${row.dotClass}`} />
                <span className="text-xs font-semibold text-slate-900">{row.label}</span>
              </div>
              <p className="text-[11px] text-slate-500 leading-snug pl-[18px]">{row.subtitle}</p>
            </div>

            <div className="flex items-center gap-3 shrink-0 sm:w-64">
              <input
                type="range"
                min={0}
                max={100}
                step={5}
                value={row.pct}
                aria-label={`${row.label} weight slider`}
                onChange={(e) => handleWeightChange(row.key, Number(e.target.value))}
                className={`flex-1 h-1.5 bg-slate-200 rounded-lg cursor-pointer ${row.accentClass}`}
              />
              <div className="relative w-20 shrink-0">
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={row.pct}
                  aria-label={`${row.label} weight percentage`}
                  onChange={(e) => handleWeightChange(row.key, Number(e.target.value))}
                  className="saas-input w-full pl-2.5 pr-6 py-1.5 rounded-lg text-xs font-mono font-semibold text-right"
                />
                <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-mono text-slate-400">
                  %
                </span>
              </div>
            </div>
          </div>
        ))}

        {/* Row 4: Voice Viva Separate vs Blended Control */}
        <div className="rounded-xl border border-violet-200/80 bg-violet-50/25 p-4 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-0.5 min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-violet-500 shrink-0" />
                <span className="text-xs font-semibold text-slate-900 inline-flex items-center gap-1.5">
                  <Mic className="w-3.5 h-3.5 text-violet-600" />
                  Voice Viva (Oral Defense)
                </span>
                {!voiceVivaEnabled && (
                  <span className="px-2 py-0.5 rounded-full bg-white border border-[#e4e7ec] text-[10px] font-medium text-slate-500">
                    Voice Viva currently off
                  </span>
                )}
              </div>
              <p className="text-[11px] text-slate-600 leading-snug">
                Choose whether spoken code-explanation scores appear as an independent scorecard
                badge or blend directly into the composite verdict.
              </p>
            </div>

            {/* Separate vs Blended Segmented Toggle */}
            <div className="inline-flex items-center p-0.5 rounded-xl bg-white border border-[#e4e7ec] text-[11px] font-medium shrink-0">
              <button
                type="button"
                onClick={() => handleVoiceScoringMode(true)}
                className={`px-3 py-1.5 rounded-lg transition ${
                  value.voice_viva_separate_score
                    ? "bg-slate-900 text-white font-semibold shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Keep Voice Viva Score Separate
              </button>
              <button
                type="button"
                onClick={() => handleVoiceScoringMode(false)}
                className={`px-3 py-1.5 rounded-lg transition ${
                  !value.voice_viva_separate_score
                    ? "bg-violet-600 text-white font-semibold shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Include Voice Viva in Composite Score
              </button>
            </div>
          </div>

          {!value.voice_viva_separate_score ? (
            <div className="pt-2 border-t border-violet-200/60 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <span className="text-[11px] text-violet-800 font-medium">
                Blended Oral Defense Weight (recommended 15%–20%):
              </span>
              <div className="flex items-center gap-3 shrink-0 sm:w-64">
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={voicePct}
                  aria-label="Voice Viva weight slider"
                  onChange={(e) => handleWeightChange("weight_voice_viva", Number(e.target.value))}
                  className="flex-1 h-1.5 bg-violet-200 rounded-lg cursor-pointer accent-violet-600"
                />
                <div className="relative w-20 shrink-0">
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={voicePct}
                    aria-label="Voice Viva weight percentage"
                    onChange={(e) =>
                      handleWeightChange("weight_voice_viva", Number(e.target.value))
                    }
                    className="saas-input w-full pl-2.5 pr-6 py-1.5 rounded-lg text-xs font-mono font-semibold text-right bg-white"
                  />
                  <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-mono text-slate-400">
                    %
                  </span>
                </div>
              </div>
            </div>
          ) : (
            <div className="pt-2 border-t border-violet-200/60 flex items-center justify-between gap-2 text-[11px] text-slate-600">
              <span>
                Voice Viva contributes <strong className="font-mono text-slate-900">0%</strong> to
                the technical composite score and is reported cleanly as its own standalone oral
                defense badge.
              </span>
            </div>
          )}
        </div>
      </div>

      {/* Pass Threshold & Hard Gate / Partial Credit */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
        <div className="rounded-xl border border-[#e4e7ec] bg-slate-50/50 p-4 space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <label className="text-xs font-semibold text-slate-900">Pass Threshold</label>
            <span className="font-mono text-xs font-bold text-indigo-700 bg-indigo-50 border border-indigo-100 px-2 py-0.5 rounded-md">
              ≥ {Math.round(value.pass_threshold)}%
            </span>
          </div>
          <div className="flex items-center gap-3">
            <input
              type="range"
              min={30}
              max={95}
              step={1}
              value={Math.round(value.pass_threshold)}
              aria-label="Pass threshold slider"
              onChange={(e) =>
                onChange({
                  ...value,
                  preset_id: "custom",
                  pass_threshold: Math.max(30, Math.min(95, Number(e.target.value)))
                })
              }
              className="flex-1 h-1.5 bg-slate-200 rounded-lg cursor-pointer accent-indigo-600"
            />
            <div className="relative w-20 shrink-0">
              <input
                type="number"
                min={30}
                max={95}
                value={Math.round(value.pass_threshold)}
                aria-label="Pass threshold percentage"
                onChange={(e) => {
                  const n = Number(e.target.value);
                  if (!Number.isNaN(n)) {
                    onChange({
                      ...value,
                      preset_id: "custom",
                      pass_threshold: Math.max(30, Math.min(95, Math.round(n)))
                    });
                  }
                }}
                className="saas-input w-full pl-2.5 pr-6 py-1.5 rounded-lg text-xs font-mono font-semibold text-right bg-white"
              />
              <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-mono text-slate-400">
                %
              </span>
            </div>
          </div>
          <p className="text-[11px] text-slate-500 leading-relaxed">
            {value.evaluation_context === "UNIVERSITY_EXAM"
              ? "Typical university cutoffs: 58% (Year 1), 62% (Year 2), 65%–68% (Upper-Div / Capstone)."
              : "Typical hiring bars: 68% (Junior), 70% (Mid), 72% (Senior), 78% (Staff+)."}
          </p>
        </div>

        <label className="rounded-xl border border-[#e4e7ec] bg-slate-50/50 hover:border-slate-300 p-4 flex items-start gap-3 cursor-pointer transition">
          <input
            type="checkbox"
            checked={value.require_must_pass_tests}
            onChange={(e) =>
              onChange({
                ...value,
                preset_id: "custom",
                require_must_pass_tests: e.target.checked
              })
            }
            className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
          />
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-slate-900">
                Require all mandatory hidden tests to pass
              </span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  value.require_must_pass_tests
                    ? "bg-slate-900 text-white border-slate-900"
                    : "bg-emerald-50 text-emerald-700 border-emerald-200"
                }`}
              >
                {value.require_must_pass_tests ? "Hard Gate" : "Partial Credit"}
              </span>
            </div>
            <p className="text-[11px] text-slate-500 leading-relaxed">
              {value.require_must_pass_tests
                ? "Strict gate: failing any mandatory hidden test prevents a Pass verdict regardless of composite score."
                : "Partial-credit mode: ideal for University Year 1–2 exams where strong reasoning and partial test passes earn credit."}
            </p>
          </div>
        </label>
      </div>

      {/* Inline Collapsible Guide Preview (fallback when onOpenGuidelines is not wired) */}
      {!onOpenGuidelines && inlineGuideOpen && (
        <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/30 p-4 space-y-2.5 text-xs text-slate-700">
          <div className="font-semibold text-slate-900 inline-flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4 text-indigo-600" />
            Anti-Inflation &amp; Calibration Quick Reference
          </div>
          <ul className="list-disc pl-5 space-y-1 text-[11px] leading-relaxed text-slate-600">
            <li>
              Zero-work or blank submissions score near <strong>0/100</strong> — no free baseline
              points are granted for unused AI chat or untouched files.
            </li>
            <li>
              Diff precision strictly evaluates edits against affected target files; modifying only
              unrelated files receives zero target-precision credit.
            </li>
            <li>
              Weights are normalized proportionally to <strong>100%</strong> at evaluation time and
              printed transparently on every Candidate Evaluation Report.
            </li>
          </ul>
        </div>
      )}
    </section>
  );
};
