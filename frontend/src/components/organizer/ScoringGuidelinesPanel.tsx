import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Award,
  BookOpenCheck,
  Briefcase,
  CheckCircle2,
  Compass,
  GraduationCap,
  Layers,
  Mic,
  RefreshCw,
  Scale,
  ShieldCheck,
  SlidersHorizontal
} from "lucide-react";
import { getScoringGuidelines } from "../../api/organizerApi";
import { formatDifficultyLabel } from "../../data/assessmentCatalog";
import { ScoringGuidelinesPayload, ScoringPresetDefinition } from "../../types/organizer";

function formatPct(weight: number): number {
  return Math.round((weight || 0) * 100);
}

const PresetMatrixCard: React.FC<{ preset: ScoringPresetDefinition }> = ({ preset }) => {
  const { rubric } = preset;
  const patchPct = formatPct(rubric.weight_patch_and_tests);
  const rootPct = formatPct(rubric.weight_root_cause);
  const aiPct = formatPct(rubric.weight_ai_collab);
  const voicePct = rubric.voice_viva_separate_score ? 0 : formatPct(rubric.weight_voice_viva);
  const total = Math.max(1, patchPct + rootPct + aiPct + voicePct);
  const isUniversity = preset.evaluation_context === "UNIVERSITY_EXAM";

  return (
    <article className="bg-white border border-[#e4e7ec] rounded-2xl p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex flex-col justify-between gap-4 print-break-inside-avoid">
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="space-y-1">
            <h4 className="text-sm font-semibold text-slate-900">{preset.label}</h4>
            {preset.target_levels.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5">
                {preset.target_levels.map((lvl) => (
                  <span
                    key={lvl}
                    className={`px-2 py-0.5 rounded-md text-[10px] font-semibold border ${
                      isUniversity
                        ? "bg-indigo-50/70 border-indigo-200/80 text-indigo-700"
                        : "bg-slate-100 border-[#e4e7ec] text-slate-700"
                    }`}
                  >
                    {formatDifficultyLabel(lvl)}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-col items-end gap-1 shrink-0">
            <span className="px-2.5 py-0.5 rounded-full bg-slate-900 text-white font-mono text-[11px] font-semibold">
              Pass ≥ {Math.round(rubric.pass_threshold)}%
            </span>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                rubric.require_must_pass_tests
                  ? "bg-amber-50 border-amber-200 text-amber-800"
                  : "bg-emerald-50 border-emerald-200 text-emerald-700"
              }`}
            >
              {rubric.require_must_pass_tests ? "Mandatory Tests Gate" : "Partial Credit Allowed"}
            </span>
          </div>
        </div>

        <p className="text-xs text-slate-600 leading-relaxed">{preset.description}</p>

        {/* Mini Stacked Weight Bar */}
        <div className="rounded-xl bg-slate-50/80 border border-[#e4e7ec] p-3 space-y-2">
          <div className="h-2 w-full rounded-full bg-slate-200/80 overflow-hidden flex">
            {patchPct > 0 && (
              <div
                className="bg-emerald-500 h-full"
                style={{ width: `${(patchPct / total) * 100}%` }}
              />
            )}
            {rootPct > 0 && (
              <div
                className="bg-indigo-500 h-full"
                style={{ width: `${(rootPct / total) * 100}%` }}
              />
            )}
            {aiPct > 0 && (
              <div
                className="bg-sky-500 h-full"
                style={{ width: `${(aiPct / total) * 100}%` }}
              />
            )}
            {voicePct > 0 && (
              <div
                className="bg-violet-500 h-full"
                style={{ width: `${(voicePct / total) * 100}%` }}
              />
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-600">
            <span>
              Patch <strong className="text-emerald-700">{patchPct}%</strong>
            </span>
            <span>
              Root Cause <strong className="text-indigo-700">{rootPct}%</strong>
            </span>
            <span>
              AI Collab <strong className="text-sky-700">{aiPct}%</strong>
            </span>
            <span>
              Voice{" "}
              <strong className="text-violet-700">
                {rubric.voice_viva_separate_score ? "Sep." : `${voicePct}%`}
              </strong>
            </span>
          </div>
        </div>
      </div>

      {/* Expectations Checklist */}
      {preset.expectations.length > 0 && (
        <div className="pt-3 border-t border-[#f2f4f7] space-y-1.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Calibration Expectations
          </div>
          <ul className="space-y-1 text-xs text-slate-600 leading-relaxed">
            {preset.expectations.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
};

export const ScoringGuidelinesPanel: React.FC = () => {
  const [data, setData] = useState<ScoringGuidelinesPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeContextTab, setActiveContextTab] = useState<"all" | "university" | "industry">(
    "all"
  );

  const loadGuidelines = async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await getScoringGuidelines();
      setData(payload);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load scoring guidelines from backend."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadGuidelines().catch(console.error);
  }, []);

  const universityPresets = useMemo(
    () => (data?.presets ?? []).filter((p) => p.evaluation_context === "UNIVERSITY_EXAM"),
    [data]
  );

  const industryPresets = useMemo(
    () => (data?.presets ?? []).filter((p) => p.evaluation_context === "INDUSTRY_HIRING"),
    [data]
  );

  if (loading && !data) {
    return (
      <div className="space-y-4">
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] animate-pulse space-y-3">
          <div className="h-4 w-56 rounded bg-slate-200" />
          <div className="h-3 w-full max-w-2xl rounded bg-slate-100" />
          <div className="h-3 w-full max-w-xl rounded bg-slate-100" />
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[0, 1, 2, 3].map((i) => (
            <div
              key={i}
              className="bg-white border border-[#e4e7ec] rounded-2xl p-6 h-44 animate-pulse space-y-3"
            >
              <div className="h-4 w-44 rounded bg-slate-200" />
              <div className="h-3 w-full rounded bg-slate-100" />
              <div className="h-3 w-3/4 rounded bg-slate-100" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="bg-white border border-rose-200 rounded-2xl p-6 space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        <div className="flex items-start gap-2.5 text-rose-700">
          <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h3 className="text-sm font-semibold">Unable to Load Scoring Guidelines</h3>
            <p className="text-xs text-rose-600 leading-relaxed">{error}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => loadGuidelines()}
          className="px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="space-y-6 pb-8">
      {/* Handbook Header Banner */}
      <section className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-[#f2f4f7]">
          <div className="flex items-start gap-3.5 min-w-0 flex-1">
            <div className="w-10 h-10 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center shrink-0">
              <BookOpenCheck className="w-5 h-5" />
            </div>
            <div className="space-y-1 min-w-0">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                CodeFlight Evaluation Standard
              </div>
              <h2 className="text-lg font-semibold tracking-tight text-slate-900">
                Scoring Guidelines &amp; Calibration Handbook
              </h2>
              <p className="text-xs text-slate-600 leading-relaxed max-w-3xl">{data.overview}</p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => loadGuidelines()}
            disabled={loading}
            className="px-3 py-1.5 rounded-xl border border-[#e4e7ec] bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 inline-flex items-center gap-1.5 transition shrink-0"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Sync Handbook
          </button>
        </div>

        {/* Section Quick-Jump Pills */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {[
            { href: "#scoring-philosophy", label: "1. Philosophy & Anti-Inflation" },
            { href: "#calibration-matrix", label: "2. Level Calibration Matrix" },
            { href: "#role-modifiers", label: "3. Role-Track Modifiers" },
            { href: "#voice-viva-policy", label: "4. Voice Viva Rubric & Caps" }
          ].map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="px-3 py-1.5 rounded-xl bg-slate-50 hover:bg-indigo-50 border border-[#e4e7ec] hover:border-indigo-200 text-slate-700 hover:text-indigo-700 font-medium transition"
            >
              {link.label}
            </a>
          ))}
        </div>
      </section>

      {/* Chapter 1: Scoring Philosophy & Anti-Inflation Safeguards */}
      <section
        id="scoring-philosophy"
        className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-4 print-break-inside-avoid"
      >
        <div className="flex items-start gap-3 pb-3 border-b border-[#f2f4f7]">
          <div className="w-8 h-8 rounded-xl bg-emerald-50 border border-emerald-100 text-emerald-700 flex items-center justify-center shrink-0">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700">
              Chapter 1 · Core Invariants
            </div>
            <h3 className="text-base font-semibold text-slate-900">
              Scoring Philosophy &amp; Anti-Inflation Safeguards
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Every point is earned from verifiable execution, diff precision, and diagnostic
              evidence — zero-work submissions never receive free baseline inflation.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {data.anti_inflation_rules.map((rule, idx) => (
            <div
              key={idx}
              className="rounded-xl bg-slate-50/70 border border-[#e4e7ec] p-4 flex items-start gap-3"
            >
              <span className="w-6 h-6 rounded-lg bg-slate-900 text-white font-mono text-[11px] font-bold flex items-center justify-center shrink-0 mt-0.5">
                {idx + 1}
              </span>
              <p className="text-xs text-slate-700 leading-relaxed">{rule}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Chapter 2: Level Calibration Matrix (University vs Industry) */}
      <section id="calibration-matrix" className="space-y-5">
        <div className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-8 h-8 rounded-xl bg-indigo-50 border border-indigo-100 text-indigo-600 flex items-center justify-center shrink-0">
              <Scale className="w-4 h-4" />
            </div>
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600">
                Chapter 2 · Cohort Calibration
              </div>
              <h3 className="text-base font-semibold text-slate-900">
                Level Calibration Matrix &amp; Grade / Hiring Bands
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Compare default weights, pass thresholds, and gate policies across University Exam
                cohorts (Years 1–4) and Industry Hiring levels (Junior → Staff+).
              </p>
            </div>
          </div>

          <div className="inline-flex items-center p-0.5 rounded-xl bg-slate-100 border border-[#e4e7ec] text-xs font-medium">
            {(
              [
                { id: "all", label: "All Cohorts" },
                { id: "university", label: `University (${universityPresets.length})` },
                { id: "industry", label: `Industry (${industryPresets.length})` }
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setActiveContextTab(opt.id)}
                className={`px-3 py-1.5 rounded-lg transition ${
                  activeContextTab === opt.id
                    ? "bg-white text-slate-900 font-semibold shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* University Exams Group */}
        {(activeContextTab === "all" || activeContextTab === "university") && (
          <div className="space-y-4">
            <div className="flex items-center gap-2 px-1">
              <GraduationCap className="w-4 h-4 text-indigo-600" />
              <h4 className="text-sm font-semibold text-slate-900">
                University Exams (Years 1–4 &amp; Capstone)
              </h4>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {universityPresets.map((preset) => (
                <PresetMatrixCard key={preset.preset_id} preset={preset} />
              ))}
            </div>

            {data.academic_bands.length > 0 && (
              <div className="bg-white border border-indigo-200/80 rounded-2xl p-5 space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                  <Award className="w-4 h-4 text-indigo-600" />
                  Academic Grading Bands (University Exam Context)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {data.academic_bands.map((b, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl bg-indigo-50/40 border border-indigo-100 p-3.5 space-y-1"
                    >
                      <div className="text-xs font-bold text-indigo-900">{b.band}</div>
                      <p className="text-[11px] text-slate-600 leading-relaxed">{b.rule}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Industry Hiring Group */}
        {(activeContextTab === "all" || activeContextTab === "industry") && (
          <div className="space-y-4">
            <div className="flex items-center gap-2 px-1">
              <Briefcase className="w-4 h-4 text-emerald-700" />
              <h4 className="text-sm font-semibold text-slate-900">
                Industry Hiring (Entry-Level Junior → Staff / Principal)
              </h4>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {industryPresets.map((preset) => (
                <PresetMatrixCard key={preset.preset_id} preset={preset} />
              ))}
            </div>

            {data.hiring_bands.length > 0 && (
              <div className="bg-white border border-emerald-200/80 rounded-2xl p-5 space-y-3 shadow-[0_1px_2px_rgba(16,24,40,0.04)] print-break-inside-avoid">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                  <Award className="w-4 h-4 text-emerald-600" />
                  Hiring Recommendation Bands (Industry Hiring Context)
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {data.hiring_bands.map((b, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl bg-emerald-50/40 border border-emerald-100 p-3.5 space-y-1"
                    >
                      <div className="text-xs font-mono font-bold text-emerald-900">{b.band}</div>
                      <p className="text-[11px] text-slate-600 leading-relaxed">{b.rule}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Chapter 3: Role-Track Emphasis Modifiers */}
      <section
        id="role-modifiers"
        className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-4 print-break-inside-avoid"
      >
        <div className="flex items-start gap-3 pb-3 border-b border-[#f2f4f7]">
          <div className="w-8 h-8 rounded-xl bg-sky-50 border border-sky-100 text-sky-700 flex items-center justify-center shrink-0">
            <Compass className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-sky-700">
              Chapter 3 · Domain Calibration
            </div>
            <h3 className="text-base font-semibold text-slate-900">
              Role-Track Emphasis Modifiers
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Each engineering track tunes judge evidence priorities so SDE, DevOps/SRE, Security,
              QA, MLOps, AIOps, and Academic cohorts are evaluated on realistic domain signals.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
          {data.role_modifiers.map((mod) => (
            <div
              key={mod.role_track}
              className="rounded-xl border border-[#e4e7ec] bg-slate-50/60 p-4 space-y-2 flex flex-col justify-between"
            >
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-900">{mod.label}</span>
                  <span className="px-2 py-0.5 rounded-md bg-white border border-[#e4e7ec] font-mono text-[10px] font-semibold text-slate-600 uppercase">
                    {mod.role_track}
                  </span>
                </div>
                <p className="text-[11px] text-slate-600 leading-relaxed">{mod.focus_summary}</p>
              </div>
              <div className="pt-2 border-t border-[#e4e7ec]/70 text-[11px] font-medium text-indigo-700 flex items-center gap-1.5">
                <SlidersHorizontal className="w-3 h-3 shrink-0" />
                <span>{mod.weight_emphasis}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Chapter 4: Independent Voice Viva Scoring & Follow-Up Policy */}
      <section
        id="voice-viva-policy"
        className="bg-white border border-[#e4e7ec] rounded-2xl p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5 print-break-inside-avoid"
      >
        <div className="flex items-start gap-3 pb-3 border-b border-[#f2f4f7]">
          <div className="w-8 h-8 rounded-xl bg-violet-50 border border-violet-100 text-violet-700 flex items-center justify-center shrink-0">
            <Mic className="w-4 h-4" />
          </div>
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-wider text-violet-700">
              Chapter 4 · Oral Code Defense
            </div>
            <h3 className="text-base font-semibold text-slate-900">
              Independent Voice Viva Scoring &amp; Follow-Up Policy
            </h3>
            <p className="text-xs text-slate-600 mt-1 leading-relaxed max-w-3xl">
              {data.voice_viva_guidelines.overview}
            </p>
          </div>
        </div>

        {/* 4 Oral Evaluation Dimensions */}
        {data.voice_viva_guidelines.dimensions.length > 0 && (
          <div className="space-y-2.5">
            <div className="text-xs font-semibold text-slate-800">
              4 Oral Defense Evaluation Dimensions
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {data.voice_viva_guidelines.dimensions.map((dim, idx) => (
                <div
                  key={idx}
                  className="rounded-xl bg-violet-50/35 border border-violet-200/70 p-4 space-y-1"
                >
                  <div className="text-xs font-semibold text-violet-900">{dim.name}</div>
                  <p className="text-[11px] text-slate-600 leading-relaxed">{dim.description}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Probing Depth Modes */}
        {data.voice_viva_guidelines.depth_modes.length > 0 && (
          <div className="space-y-2.5">
            <div className="text-xs font-semibold text-slate-800 inline-flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5 text-violet-600" />
              Probing Depth Modes &amp; Strict Follow-Up Caps
            </div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
              {data.voice_viva_guidelines.depth_modes.map((dm) => (
                <div
                  key={dm.mode}
                  className="rounded-xl bg-slate-50/70 border border-[#e4e7ec] p-4 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900">{dm.label}</span>
                    <span className="px-2 py-0.5 rounded-full bg-violet-50 border border-violet-200 text-violet-700 font-mono text-[10px] font-semibold">
                      Rec: max {dm.recommended_max_followups} follow-up
                      {dm.recommended_max_followups === 1 ? "" : "s"}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-600 leading-relaxed">{dm.description}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Separate vs Blended Scoring Policy */}
        {data.voice_viva_guidelines.separation_policy && (
          <div className="rounded-xl bg-slate-900 text-slate-100 p-4 flex items-start gap-3">
            <div className="w-8 h-8 rounded-lg bg-white/10 text-violet-300 flex items-center justify-center shrink-0 mt-0.5">
              <Scale className="w-4 h-4" />
            </div>
            <div className="space-y-1">
              <div className="text-xs font-semibold text-white">
                Separate vs. Blended Voice Viva Policy
              </div>
              <p className="text-xs text-slate-300 leading-relaxed">
                {data.voice_viva_guidelines.separation_policy}
              </p>
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
