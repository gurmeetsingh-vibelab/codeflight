"""Level-calibrated, role-aware scoring rubric, breakdown, and guidelines schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import StrictModel

EvaluationContext = Literal["UNIVERSITY_EXAM", "INDUSTRY_HIRING"]
VoiceVivaDepth = Literal["CONCISE", "STANDARD", "DEEP_DIVE"]


class ScoringRubricConfig(StrictModel):
    """Organizer-customizable per-assessment/session scoring weights and pass gates."""

    preset_id: str = Field(default="auto", max_length=64)
    evaluation_context: EvaluationContext = "INDUSTRY_HIRING"
    weight_patch_and_tests: float = Field(default=0.40, ge=0.0, le=1.0)
    weight_root_cause: float = Field(default=0.35, ge=0.0, le=1.0)
    weight_ai_collab: float = Field(default=0.25, ge=0.0, le=1.0)
    weight_voice_viva: float = Field(default=0.0, ge=0.0, le=1.0)
    voice_viva_separate_score: bool = True
    pass_threshold: float = Field(default=70.0, ge=30.0, le=95.0)
    require_must_pass_tests: bool = True

    @model_validator(mode="after")
    def validate_weights(self) -> ScoringRubricConfig:
        self.preset_id = self.preset_id.strip() or "auto"
        total = (
            self.weight_patch_and_tests
            + self.weight_root_cause
            + self.weight_ai_collab
            + self.weight_voice_viva
        )
        if total <= 0.0:
            raise ValueError(
                "Sum of scoring weights (patch_and_tests, root_cause, ai_collab, voice_viva) "
                "must be greater than 0.0"
            )
        return self


class ScoringBreakdown(StrictModel):
    """Transparent scoring provenance attached to JuryVerdict."""

    preset_id: str
    calibration_label: str
    evaluation_context: EvaluationContext
    applied_weights: dict[str, float]
    pass_threshold: float
    require_must_pass_tests: bool
    academic_band: str | None = None
    voice_viva_score: float | None = None
    voice_viva_blended: bool = False
    role_focus_notes: list[str] = Field(default_factory=list)


class ScoringPresetDefinition(StrictModel):
    """Documented calibration preset for a University year or Industry seniority tier."""

    preset_id: str
    label: str
    evaluation_context: EvaluationContext
    target_levels: list[str] = Field(default_factory=list)
    description: str
    rubric: ScoringRubricConfig
    expectations: list[str] = Field(default_factory=list)


class RoleModifierGuideline(StrictModel):
    """Documented role-track calibration modifier."""

    role_track: str
    label: str
    focus_summary: str
    weight_emphasis: str


class VoiceVivaDimensionGuideline(StrictModel):
    """Single oral viva evaluation dimension description."""

    name: str
    description: str


class VoiceVivaDepthGuideline(StrictModel):
    """Probing depth configuration guideline for the Voice Viva interviewer."""

    mode: VoiceVivaDepth
    label: str
    recommended_max_followups: int = Field(ge=0, le=3)
    description: str


class VoiceVivaGuidelines(StrictModel):
    """Structured Voice Viva rubric, probing depth modes, and score separation policy."""

    overview: str
    dimensions: list[VoiceVivaDimensionGuideline] = Field(default_factory=list)
    depth_modes: list[VoiceVivaDepthGuideline] = Field(default_factory=list)
    separation_policy: str


class ScoreBandRule(StrictModel):
    """Academic grade band or hiring recommendation cutoff rule."""

    band: str
    rule: str


class ScoringGuidelinesResponse(StrictModel):
    """Structured handbook payload returned by GET /api/v1/organizer/scoring-guidelines."""

    overview: str
    anti_inflation_rules: list[str] = Field(default_factory=list)
    presets: list[ScoringPresetDefinition] = Field(default_factory=list)
    role_modifiers: list[RoleModifierGuideline] = Field(default_factory=list)
    voice_viva_guidelines: VoiceVivaGuidelines
    academic_bands: list[ScoreBandRule] = Field(default_factory=list)
    hiring_bands: list[ScoreBandRule] = Field(default_factory=list)
