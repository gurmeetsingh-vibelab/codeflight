"""Level-calibrated (University Years 1-4 & Industry Junior->Staff) and Role-Aware scoring profiles."""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.scoring import (
    EvaluationContext,
    RoleModifierGuideline,
    ScoreBandRule,
    ScoringGuidelinesResponse,
    ScoringPresetDefinition,
    ScoringRubricConfig,
    VoiceVivaDepthGuideline,
    VoiceVivaDimensionGuideline,
    VoiceVivaGuidelines,
)
from app.schemas.session import SessionConfig
from app.schemas.verdict import HiringRecommendation

_DIFFICULTY_ALIASES: dict[str, str] = {
    "academic_foundations": "academic_foundations",
    "freshman": "academic_foundations",
    "year1": "academic_foundations",
    "year_1": "academic_foundations",
    "intro": "academic_foundations",
    "academic_core": "academic_core",
    "sophomore": "academic_core",
    "year2": "academic_core",
    "year_2": "academic_core",
    "academic_upper": "academic_upper",
    "junior_undergrad": "academic_upper",
    "year3": "academic_upper",
    "year_3": "academic_upper",
    "academic_capstone": "academic_capstone",
    "senior_undergrad": "academic_capstone",
    "year4": "academic_capstone",
    "year_4": "academic_capstone",
    "capstone": "academic_capstone",
    "junior": "junior",
    "mid": "mid",
    "senior": "senior",
    "staff": "staff",
    "principal": "staff",
}

_ROLE_ALIASES: dict[str, str] = {
    "sde": "sde",
    "frontend": "frontend",
    "fullstack": "fullstack",
    "data_engineering": "data_engineering",
    "devops": "devops",
    "sre": "devops",
    "security": "security",
    "qa": "qa",
    "mlops": "mlops",
    "aiops": "aiops",
    "greenfield": "greenfield",
    "cs_foundations": "cs_foundations",
    "academic_intro": "cs_foundations",
    "dsa_algorithms": "dsa_algorithms",
    "academic_dsa": "dsa_algorithms",
    "systems_os": "systems_os",
    "academic_systems": "systems_os",
    "dbms_sql": "dbms_sql",
    "software_capstone": "software_capstone",
}

_ROLE_DISPLAY_NAMES: dict[str, str] = {
    "sde": "Software Engineering (SDE)",
    "frontend": "Frontend Engineering",
    "fullstack": "Full-Stack Engineering",
    "data_engineering": "Data Engineering",
    "devops": "DevOps & SRE",
    "security": "Security Engineering",
    "qa": "QA & Test Engineering",
    "mlops": "MLOps Engineering",
    "aiops": "AIOps & Observability",
    "greenfield": "Greenfield Systems Build",
    "cs_foundations": "CS Foundations",
    "dsa_algorithms": "Data Structures & Algorithms",
    "systems_os": "Operating Systems & Concurrency",
    "dbms_sql": "Database Systems & SQL",
    "software_capstone": "Software Engineering Capstone",
}


@dataclass(frozen=True)
class _LevelSpec:
    preset_id: str
    label: str
    evaluation_context: EvaluationContext
    tier: str
    weight_patch: float
    weight_root: float
    weight_ai: float
    pass_threshold: float
    require_must_pass_tests: bool


_LEVEL_SPECS: dict[str, _LevelSpec] = {
    "academic_foundations": _LevelSpec(
        preset_id="university_year1",
        label="University · Year 1 Foundations",
        evaluation_context="UNIVERSITY_EXAM",
        tier="early_undergrad",
        weight_patch=0.45,
        weight_root=0.35,
        weight_ai=0.20,
        pass_threshold=58.0,
        require_must_pass_tests=False,
    ),
    "academic_core": _LevelSpec(
        preset_id="university_year2",
        label="University · Year 2 Core Systems",
        evaluation_context="UNIVERSITY_EXAM",
        tier="early_undergrad",
        weight_patch=0.45,
        weight_root=0.35,
        weight_ai=0.20,
        pass_threshold=62.0,
        require_must_pass_tests=False,
    ),
    "academic_upper": _LevelSpec(
        preset_id="university_upper",
        label="University · Year 3 Upper Division",
        evaluation_context="UNIVERSITY_EXAM",
        tier="upper_undergrad",
        weight_patch=0.40,
        weight_root=0.35,
        weight_ai=0.25,
        pass_threshold=65.0,
        require_must_pass_tests=True,
    ),
    "academic_capstone": _LevelSpec(
        preset_id="university_upper",
        label="University · Year 4 Capstone",
        evaluation_context="UNIVERSITY_EXAM",
        tier="upper_undergrad",
        weight_patch=0.40,
        weight_root=0.35,
        weight_ai=0.25,
        pass_threshold=68.0,
        require_must_pass_tests=True,
    ),
    "junior": _LevelSpec(
        preset_id="industry_junior",
        label="Industry · Junior Engineer",
        evaluation_context="INDUSTRY_HIRING",
        tier="junior",
        weight_patch=0.40,
        weight_root=0.35,
        weight_ai=0.25,
        pass_threshold=68.0,
        require_must_pass_tests=True,
    ),
    "mid": _LevelSpec(
        preset_id="industry_mid",
        label="Industry · Mid-Level Engineer",
        evaluation_context="INDUSTRY_HIRING",
        tier="mid",
        weight_patch=0.35,
        weight_root=0.35,
        weight_ai=0.30,
        pass_threshold=70.0,
        require_must_pass_tests=True,
    ),
    "senior": _LevelSpec(
        preset_id="industry_senior",
        label="Industry · Senior Engineer",
        evaluation_context="INDUSTRY_HIRING",
        tier="senior",
        weight_patch=0.35,
        weight_root=0.35,
        weight_ai=0.30,
        pass_threshold=72.0,
        require_must_pass_tests=True,
    ),
    "staff": _LevelSpec(
        preset_id="industry_staff",
        label="Industry · Staff / Principal Engineer",
        evaluation_context="INDUSTRY_HIRING",
        tier="staff",
        weight_patch=0.35,
        weight_root=0.40,
        weight_ai=0.25,
        pass_threshold=78.0,
        require_must_pass_tests=True,
    ),
}

# (delta_patch, delta_root, delta_ai) modifiers applied per role track before renormalization
_ROLE_WEIGHT_DELTAS: dict[str, tuple[float, float, float]] = {
    "sde": (0.0, 0.0, 0.0),
    "frontend": (0.02, -0.02, 0.0),
    "fullstack": (0.0, 0.0, 0.0),
    "data_engineering": (0.03, 0.02, -0.05),
    "devops": (0.0, 0.05, -0.05),
    "security": (0.0, 0.05, -0.05),
    "qa": (0.07, -0.02, -0.05),
    "mlops": (0.03, 0.02, -0.05),
    "aiops": (0.0, 0.05, -0.05),
    "greenfield": (0.05, -0.02, -0.03),
    "cs_foundations": (0.03, 0.02, -0.05),
    "dsa_algorithms": (0.05, 0.0, -0.05),
    "systems_os": (0.02, 0.03, -0.05),
    "dbms_sql": (0.03, 0.02, -0.05),
    "software_capstone": (0.02, 0.03, -0.05),
}

_ROLE_FOCUS_NOTES: dict[str, list[str]] = {
    "sde": [
        "Balances deterministic hidden test correctness, root-cause reproduction discipline, and responsible AI oversight.",
        "Rewards concise, targeted patches over broad speculative refactors.",
    ],
    "frontend": [
        "Emphasizes UI state correctness, deterministic behavioral tests, and regression-free component edits.",
        "Evaluates targeted diff hygiene and verification before submission.",
    ],
    "fullstack": [
        "Evaluates end-to-end API/UI contract alignment, root-cause diagnosis across layers, and clean patch scoping.",
    ],
    "data_engineering": [
        "Prioritizes data transformation invariants, schema/pipeline integrity checks, and reproducible validation.",
    ],
    "devops": [
        "Heightens root-cause diagnostic rigor for infrastructure, config, and deployment pipeline triage.",
        "Penalizes blind config changes without reproducing the failure and verifying health checks.",
    ],
    "security": [
        "Prioritizes security root-cause isolation (auth, tenant boundaries, secret hygiene) and zero collateral blast radius.",
        "Requires strict patch precision and verification against adversarial/regression test cases.",
    ],
    "qa": [
        "Boosts patch & regression verification weight to reward comprehensive edge-case coverage and deterministic assertions.",
        "Checks that fixes lock in failing scenarios with repeatable test execution.",
    ],
    "mlops": [
        "Emphasizes feature/model pipeline invariants, training-serving skew prevention, and reproducible verification runs.",
    ],
    "aiops": [
        "Emphasizes incident triage discipline, telemetry/alert correlation root-cause clarity, and safe minimal remediations.",
    ],
    "greenfield": [
        "Allows larger structured feature diffs while maintaining strict test verification and architectural hygiene.",
    ],
    "cs_foundations": [
        "Calibrated for foundational code comprehension, step-by-step tracing, and independent problem solving.",
        "Rewards reading starter code and running tests with partial-credit support.",
    ],
    "dsa_algorithms": [
        "Prioritizes algorithmic correctness, edge-case boundary handling, and complexity-aware implementations.",
    ],
    "systems_os": [
        "Focuses on concurrency invariants, synchronization correctness, and systematic debugging before editing.",
    ],
    "dbms_sql": [
        "Emphasizes transactional consistency, query correctness, and schema/data invariant verification.",
    ],
    "software_capstone": [
        "Evaluates production-style engineering habits: modular design, diagnostic rigor, and test-backed verification.",
    ],
}


def normalize_difficulty(difficulty: str) -> str:
    """Normalize canonical and alias difficulty strings into a known level key."""
    key = (difficulty or "").strip().lower()
    return _DIFFICULTY_ALIASES.get(key, "senior")


def normalize_role_track(role_track: str) -> str:
    """Normalize canonical and alias role-track strings into a known track key."""
    key = (role_track or "").strip().lower()
    return _ROLE_ALIASES.get(key, "sde")


def difficulty_tier(difficulty: str) -> str:
    """Return coarse calibration tier: early_undergrad, upper_undergrad, junior, mid, senior, staff."""
    canonical = normalize_difficulty(difficulty)
    return _LEVEL_SPECS[canonical].tier


def _normalize_three_weights(w_patch: float, w_root: float, w_ai: float) -> tuple[float, float, float]:
    p = max(0.0, w_patch)
    r = max(0.0, w_root)
    a = max(0.0, w_ai)
    total = p + r + a
    if total <= 0.0:
        return 0.40, 0.35, 0.25
    rp = round(p / total, 2)
    rr = round(r / total, 2)
    ra = round(max(0.0, 1.0 - rp - rr), 2)
    return rp, rr, ra


def default_scoring_rubric_for(
    difficulty: str,
    role_track: str,
    *,
    voice_viva_enabled: bool = False,
    ai_harness_enabled: bool = True,
) -> ScoringRubricConfig:
    """Compute a realistic level-calibrated & role-aware default ScoringRubricConfig.

    Voice Viva defaults to separate scoring (`voice_viva_separate_score=True`, `weight_voice_viva=0.0`)
    so oral defense never distorts the 3-judge technical score unless an organizer explicitly blends it.
    """
    _ = voice_viva_enabled  # Retained in signature for organizer defaults; separate score by default.
    norm_diff = normalize_difficulty(difficulty)
    norm_role = normalize_role_track(role_track)
    spec = _LEVEL_SPECS[norm_diff]

    dp, dr, da = _ROLE_WEIGHT_DELTAS.get(norm_role, (0.0, 0.0, 0.0))
    w_patch = max(0.15, spec.weight_patch + dp)
    w_root = max(0.15, spec.weight_root + dr)
    w_ai = 0.0 if not ai_harness_enabled else max(0.10, spec.weight_ai + da)

    w_patch, w_root, w_ai = _normalize_three_weights(w_patch, w_root, w_ai)

    return ScoringRubricConfig(
        preset_id=spec.preset_id,
        evaluation_context=spec.evaluation_context,
        weight_patch_and_tests=w_patch,
        weight_root_cause=w_root,
        weight_ai_collab=w_ai,
        weight_voice_viva=0.0,
        voice_viva_separate_score=True,
        pass_threshold=spec.pass_threshold,
        require_must_pass_tests=spec.require_must_pass_tests,
    )


def resolve_scoring_rubric(session: SessionConfig) -> ScoringRubricConfig:
    """Resolve the effective ScoringRubricConfig for a session (custom override or calibrated default)."""
    if session.scoring_rubric is not None:
        return session.scoring_rubric
    return default_scoring_rubric_for(
        session.difficulty,
        session.role_track,
        voice_viva_enabled=session.voice_viva_enabled,
        ai_harness_enabled=session.ai_harness_enabled,
    )


def calibration_label_for(
    difficulty: str,
    role_track: str,
    evaluation_context: EvaluationContext | None = None,
) -> str:
    """Build a human-readable calibration badge label (e.g. 'Industry · Senior Engineer (Security)')."""
    norm_diff = normalize_difficulty(difficulty)
    norm_role = normalize_role_track(role_track)
    spec = _LEVEL_SPECS[norm_diff]
    role_label = _ROLE_DISPLAY_NAMES.get(norm_role, role_track.replace("_", " ").title())
    base_label = spec.label
    if evaluation_context == "UNIVERSITY_EXAM" and not base_label.startswith("University"):
        base_label = f"University · {base_label.split('·', 1)[-1].strip()}"
    elif evaluation_context == "INDUSTRY_HIRING" and not base_label.startswith("Industry"):
        base_label = f"Industry · {base_label.split('·', 1)[-1].strip()}"
    return f"{base_label} ({role_label})"


def role_focus_notes_for(role_track: str, difficulty: str) -> list[str]:
    """Return concise calibration notes tailored to the session's role track and level."""
    norm_role = normalize_role_track(role_track)
    norm_diff = normalize_difficulty(difficulty)
    spec = _LEVEL_SPECS[norm_diff]

    notes = list(_ROLE_FOCUS_NOTES.get(norm_role, _ROLE_FOCUS_NOTES["sde"]))
    if spec.tier == "early_undergrad":
        notes.append(
            "Early-undergrad calibration: partial credit enabled; softer penalty when formal hypothesis widget is omitted if code reading and test verification occurred."
        )
    elif spec.tier == "upper_undergrad":
        notes.append(
            "Upper-division calibration: requires mandatory hidden verification tests and disciplined debugging sequence."
        )
    elif spec.tier == "staff":
        notes.append(
            "Staff/Principal bar: enforces strict Reproduce -> Isolate -> Hypothesize -> Verify discipline and minimal blast radius."
        )
    elif spec.tier == "senior":
        notes.append(
            "Senior bar: requires grounded root-cause verification, targeted patches, and high-context AI collaboration."
        )
    return notes


def compute_academic_band(score: float, pass_threshold: float) -> str:
    """Map numeric exam score to a clear university academic performance band."""
    distinction_cutoff = max(85.0, pass_threshold + 20.0)
    merit_cutoff = max(72.0, pass_threshold + 10.0)
    borderline_cutoff = max(40.0, pass_threshold - 12.0)

    if score >= distinction_cutoff:
        return "A · Distinction"
    if score >= merit_cutoff:
        return "B · Merit"
    if score >= pass_threshold:
        return "C · Pass"
    if score >= borderline_cutoff:
        return "D · Borderline (Needs Review)"
    return "F · Unsatisfactory"


def compute_hiring_recommendation(
    score: float,
    passed: bool,
    pass_threshold: float,
) -> HiringRecommendation:
    """Map calibrated composite score and pass gate to a hiring recommendation."""
    if not passed:
        return "NO_HIRE"
    strong_cutoff = max(88.0, pass_threshold + 14.0)
    hire_cutoff = max(76.0, pass_threshold + 5.0)
    if score >= strong_cutoff:
        return "STRONG_HIRE"
    if score >= hire_cutoff:
        return "HIRE"
    return "LEAN_HIRE"


def build_scoring_guidelines() -> ScoringGuidelinesResponse:
    """Build the comprehensive Scoring Guidelines & Calibration Handbook payload."""
    presets = [
        ScoringPresetDefinition(
            preset_id="university_year1",
            label="University · Year 1 Foundations",
            evaluation_context="UNIVERSITY_EXAM",
            target_levels=["academic_foundations", "freshman"],
            description=(
                "Designed for CS1/CS2 introductory courses where partial credit, reading starter code, "
                "and learning basic debugging workflows matter more than production staff rigor."
            ),
            rubric=default_scoring_rubric_for("academic_foundations", "sde"),
            expectations=[
                "Partial credit enabled (mandatory hidden-test hard gate disabled by default).",
                "Pass threshold calibrated to 58.0% with academic letter bands (A–F).",
                "Softer penalty if the formal Hypothesis widget is skipped when files were read and tests run.",
                "Gentler lazy-prompt penalty to support guided learning while discouraging copy-paste delegation.",
            ],
        ),
        ScoringPresetDefinition(
            preset_id="university_year2",
            label="University · Year 2 Core Systems",
            evaluation_context="UNIVERSITY_EXAM",
            target_levels=["academic_core", "sophomore"],
            description=(
                "Calibrated for Data Structures, Algorithms, and Core Systems courses balancing "
                "implementation correctness with structured debugging habits."
            ),
            rubric=default_scoring_rubric_for("academic_core", "sde"),
            expectations=[
                "Partial credit remains enabled for multi-case algorithmic test suites.",
                "Pass threshold calibrated to 62.0% with clear A–F grade bands.",
                "Rewards inspecting affected modules and validating edge cases via unit tests.",
            ],
        ),
        ScoringPresetDefinition(
            preset_id="university_upper",
            label="University · Year 3–4 Upper Division & Capstone",
            evaluation_context="UNIVERSITY_EXAM",
            target_levels=["academic_upper", "academic_capstone", "junior_undergrad", "senior_undergrad"],
            description=(
                "Calibrated for Operating Systems, Databases, Security, and Senior Capstone courses "
                "bridging academic fundamentals to production engineering standards."
            ),
            rubric=default_scoring_rubric_for("academic_upper", "sde"),
            expectations=[
                "Mandatory hidden verification tests required to pass (`require_must_pass_tests=True`).",
                "Pass threshold calibrated to 65.0% (Year 3) / 68.0% (Year 4 Capstone).",
                "Expects explicit root-cause reasoning, clean diffs, and verified AI usage.",
            ],
        ),
        ScoringPresetDefinition(
            preset_id="industry_junior",
            label="Industry · Junior Engineer",
            evaluation_context="INDUSTRY_HIRING",
            target_levels=["junior"],
            description=(
                "Evaluates early-career engineers on reliable bug resolution, code reading prior to "
                "editing, test verification, and disciplined AI assistance."
            ),
            rubric=default_scoring_rubric_for("junior", "sde"),
            expectations=[
                "Pass threshold at 68.0% plus mandatory hidden verification tests.",
                "40% Patch & Tests, 35% Root-Cause Diagnostics, 25% AI Collaboration & Oversight.",
                "Rewards clean targeted patches and post-edit verification runs.",
            ],
        ),
        ScoringPresetDefinition(
            preset_id="industry_mid",
            label="Industry · Mid-Level Engineer",
            evaluation_context="INDUSTRY_HIRING",
            target_levels=["mid"],
            description=(
                "Balanced full-lifecycle hiring bar assessing autonomous debugging, regression safety, "
                "and high-context AI collaboration across realistic services."
            ),
            rubric=default_scoring_rubric_for("mid", "sde"),
            expectations=[
                "Pass threshold at 70.0% plus mandatory hidden verification tests.",
                "Balanced 35% Patch & Tests, 35% Root-Cause Diagnostics, 30% AI Collaboration.",
                "Expects hypothesis-first prompting and verification of every applied AI diff.",
            ],
        ),
        ScoringPresetDefinition(
            preset_id="industry_senior",
            label="Industry · Senior Engineer",
            evaluation_context="INDUSTRY_HIRING",
            target_levels=["senior"],
            description=(
                "High-bar senior production engineering evaluation demanding crisp root-cause isolation, "
                "minimal blast-radius patches, and disciplined engineering verification."
            ),
            rubric=default_scoring_rubric_for("senior", "sde"),
            expectations=[
                "Pass threshold at 72.0% plus mandatory hidden verification tests.",
                "Strict penalties for blind edits, unverified patches, or low-context 'fix this bug' prompts.",
                "Cross-references Stage-2 Code-Diff Review risks directly into Patch Quality.",
            ],
        ),
        ScoringPresetDefinition(
            preset_id="industry_staff",
            label="Industry · Staff / Principal Engineer",
            evaluation_context="INDUSTRY_HIRING",
            target_levels=["staff"],
            description=(
                "Executive technical bar prioritizing deep root-cause rigor, architectural safety, "
                "and minimal-risk production fixes."
            ),
            rubric=default_scoring_rubric_for("staff", "sde"),
            expectations=[
                "Pass threshold at 78.0% plus mandatory hidden verification tests.",
                "Heightened 40% Root-Cause Diagnostics weight alongside 35% Patch & 25% AI Control.",
                "Strictest oral architecture expectations and steepest penalty for lazy delegation.",
            ],
        ),
    ]

    role_modifiers = [
        RoleModifierGuideline(
            role_track="sde",
            label="Software Engineering (SDE)",
            focus_summary="Balanced production correctness, debugging sequence, diff minimalism, and AI oversight.",
            weight_emphasis="Balanced baseline (no tilt).",
        ),
        RoleModifierGuideline(
            role_track="security",
            label="Security Engineering",
            focus_summary="Emphasizes vulnerability root-cause isolation, auth/tenant boundaries, and zero collateral regressions.",
            weight_emphasis="+5% Root-Cause & Diagnostic Rigor (shifted from AI Collaboration).",
        ),
        RoleModifierGuideline(
            role_track="qa",
            label="QA & Test Engineering",
            focus_summary="Prioritizes deterministic regression coverage, verification completeness, and edge-case assertions.",
            weight_emphasis="+7% Patch & Verification Tests.",
        ),
        RoleModifierGuideline(
            role_track="devops",
            label="DevOps / SRE",
            focus_summary="Focuses on incident triage discipline, configuration safety, and reproducible health verification.",
            weight_emphasis="+5% Root-Cause & Diagnostic Rigor.",
        ),
        RoleModifierGuideline(
            role_track="aiops",
            label="AIOps & Observability",
            focus_summary="Highlights alert correlation diagnosis, telemetry stability, and safe minimal remediations.",
            weight_emphasis="+5% Root-Cause & Diagnostic Rigor.",
        ),
        RoleModifierGuideline(
            role_track="mlops",
            label="MLOps & Data Engineering",
            focus_summary="Focuses on pipeline invariants, skew prevention, data integrity checks, and reproducible tests.",
            weight_emphasis="+3% Patch & Tests, +2% Root-Cause Diagnostics.",
        ),
        RoleModifierGuideline(
            role_track="cs_foundations",
            label="Academic Tracks (CS Foundations, DSA, Systems, DBMS, Capstone)",
            focus_summary="Emphasizes independent code reading, algorithmic/systems correctness, and conceptual explanation.",
            weight_emphasis="+3–5% Patch/Root-Cause emphasis with reduced AI weight (0% AI weight when AI harness is disabled).",
        ),
    ]

    voice_guidelines = VoiceVivaGuidelines(
        overview=(
            "Voice Viva evaluates spoken engineering comprehension across four 0–100 rubric dimensions. "
            "Scoring is calibrated to the session's level (Year 1 vs Senior/Staff) and probing depth, "
            "with anti-inflation floors so empty, 1-word, or off-topic responses receive realistic low scores (5–22/100)."
        ),
        dimensions=[
            VoiceVivaDimensionGuideline(
                name="Code Comprehension (25%)",
                description="Accurate walkthrough of edited modules, functions, control flow, and data invariants.",
            ),
            VoiceVivaDimensionGuideline(
                name="Root-Cause Clarity (30%)",
                description="Clear causal explanation of the runtime trigger, failure mode, and regression prevention.",
            ),
            VoiceVivaDimensionGuideline(
                name="Architecture & Trade-Offs (25%)",
                description="Understanding of system boundaries, design trade-offs, scaling risks, and safeguards.",
            ),
            VoiceVivaDimensionGuideline(
                name="Communication Clarity (20%)",
                description="Structured, concise, multi-step engineering explanation grounded in concrete evidence.",
            ),
        ],
        depth_modes=[
            VoiceVivaDepthGuideline(
                mode="CONCISE",
                label="Concise",
                recommended_max_followups=0,
                description="Quick conceptual check verifying candidate ownership and basic understanding with minimal probing.",
            ),
            VoiceVivaDepthGuideline(
                mode="STANDARD",
                label="Standard",
                recommended_max_followups=1,
                description="Balanced walkthrough covering code behavior, root cause, and one targeted follow-up probe.",
            ),
            VoiceVivaDepthGuideline(
                mode="DEEP_DIVE",
                label="Deep Dive",
                recommended_max_followups=2,
                description="Rigorous senior/staff-style probing into failure modes, concurrency edge cases, and 10x scaling trade-offs.",
            ),
        ],
        separation_policy=(
            "By default (`voice_viva_separate_score=True`, `weight_voice_viva=0%`), Voice Viva is reported as an "
            "independent standalone oral defense score (`scoring_breakdown.voice_viva_score`) without distorting the "
            "3-Judge technical score. Organizers can optionally allocate 10%–30% (`weight_voice_viva > 0`) to blend "
            "oral defense directly into the composite score once at least one oral response is recorded."
        ),
    )

    academic_bands = [
        ScoreBandRule(band="A · Distinction", rule="Score >= max(85%, pass_threshold + 20%)"),
        ScoreBandRule(band="B · Merit", rule="Score >= max(72%, pass_threshold + 10%)"),
        ScoreBandRule(band="C · Pass", rule="Score >= pass_threshold"),
        ScoreBandRule(band="D · Borderline (Needs Review)", rule="Score >= max(40%, pass_threshold - 12%)"),
        ScoreBandRule(band="F · Unsatisfactory", rule="Score < max(40%, pass_threshold - 12%)"),
    ]

    hiring_bands = [
        ScoreBandRule(band="STRONG_HIRE", rule="Passed gate AND score >= max(88%, pass_threshold + 14%)"),
        ScoreBandRule(band="HIRE", rule="Passed gate AND score >= max(76%, pass_threshold + 5%)"),
        ScoreBandRule(band="LEAN_HIRE", rule="Passed gate AND score >= pass_threshold"),
        ScoreBandRule(band="NO_HIRE", rule="Failed pass threshold OR failed mandatory hidden verification tests"),
    ]

    return ScoringGuidelinesResponse(
        overview=(
            "CodeFlight Enterprise evaluates every submission using an anti-inflation, level-calibrated, "
            "and role-aware 4-stage Google ADK Jury pipeline. Every point must be earned from real "
            "Plane A verification results, workspace diffs, and verified trajectory telemetry."
        ),
        anti_inflation_rules=[
            "Zero-work / blank submissions with 0 events, 0 edits, and failing hidden tests score 0.0/100 across all three judges (no free baseline points).",
            "Patch target precision compares candidate-modified files strictly against Plane A GroundTruth affected files — touching only unrelated files (e.g., README.md) scores 0.0 target precision.",
            "Solo engineers (0 AI prompts) earn AI-Collaboration & Oversight points strictly from demonstrated independent activity (code reading, edits, hypothesis, test verification, and hidden-test outcomes), never an automatic 85.0 handout.",
            "Diff minimalism scales realistically by task type (concise <=80 lines for bug fixes; up to 350 lines for greenfield/feature builds) and scores 0.0 when no code was changed on failing tasks.",
            "Voice Viva oral scoring penalizes empty, 1-word, or off-topic transcripts to realistic 5–22/100 lows and enforces hard server-side follow-up caps (0–3).",
        ],
        presets=presets,
        role_modifiers=role_modifiers,
        voice_viva_guidelines=voice_guidelines,
        academic_bands=academic_bands,
        hiring_bands=hiring_bands,
    )
