"""3-Judge Jury deliberation and synthesized verdict schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import OperatingMode, StrictModel, new_uuid, utc_now
from app.schemas.incident import GroundTruthIncident
from app.schemas.scoring import ScoringBreakdown

JudgeId = Literal["judge_root_cause", "judge_ai_collab", "judge_patch_quality"]
HiringRecommendation = Literal["STRONG_HIRE", "HIRE", "LEAN_HIRE", "NO_HIRE"]
AiCollabProfile = Literal[
    "HYPOTHESIS_DRIVEN",
    "COLLABORATIVE_VERIFIER",
    "PASSIVE_DELEGATOR",
    "SOLO_ENGINEER",
]


class EvidenceCitation(StrictModel):
    """Grounded evidence link referencing a real TrajectoryEvent or hidden test."""

    event_id: str
    timestamp: datetime | None = None
    quote_or_artifact: str = Field(min_length=3)
    assessment: Literal["POSITIVE", "NEUTRAL", "NEGATIVE"]


class HiddenTestResult(StrictModel):
    """Deterministic Plane A hidden verification suite outcome."""

    test_id: str
    passed: bool
    exit_code: int
    output_excerpt: str = Field(default="", max_length=4096)
    duration_ms: int = Field(ge=0)
    must_pass: bool = True


class JudgeDeliberation(StrictModel):
    """Structured output of a single ADK Jury Judge."""

    judge_id: JudgeId
    judge_name: str
    weight: float = Field(ge=0.0, le=1.0)
    score: float = Field(ge=0.0, le=100.0)
    sub_scores: dict[str, float]
    passed_criteria: list[str] = Field(default_factory=list)
    failed_criteria: list[str] = Field(default_factory=list)
    evidence_citations: list[EvidenceCitation] = Field(min_length=1)
    reasoning_trace: list[str] = Field(min_length=3)


class PrepDebrief(StrictModel):
    """Learning walkthrough unlocked ONLY after submission in PREP_MODE."""

    ground_truth: GroundTruthIncident
    optimal_path_comparison: list[str] = Field(min_length=1)
    coaching_recommendations: list[str] = Field(min_length=1)


class CodeDiffReview(StrictModel):
    """Structured code-diff and answer review from the Antigravity Code-Diff Agent."""

    summary: str
    strengths: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    architectural_notes: list[str] = Field(default_factory=list)
    reviewed_by: str = "antigravity_code_diff_agent"


class GovernanceAudit(StrictModel):
    """Enterprise governance & compliance audit attached to JuryVerdict."""

    policy_compliant: bool = True
    eval_mode_enforced: bool = True
    secret_isolation_verified: bool = True
    total_events_traced: int = Field(default=0, ge=0)
    custom_agent_calls: int = Field(default=0, ge=0)
    flags: list[str] = Field(default_factory=list)


class JuryVerdict(StrictModel):
    """Final synthesized evaluation verdict from the Google ADK Jury pipeline."""

    verdict_id: str = Field(default_factory=new_uuid)
    session_id: str
    mode: OperatingMode
    overall_score: float = Field(ge=0.0, le=100.0)
    passed: bool
    recommendation: HiringRecommendation
    hidden_suite_results: list[HiddenTestResult]
    deliberations: list[JudgeDeliberation] = Field(min_length=3, max_length=3)
    synthesizer_summary: str = Field(min_length=30)
    synthesizer_reasoning_trace: list[str] = Field(min_length=3)
    ai_collaboration_profile: AiCollabProfile
    prep_debrief: PrepDebrief | None = None
    code_diff_review: CodeDiffReview | None = None
    governance_audit: GovernanceAudit | None = None
    scoring_breakdown: ScoringBreakdown | None = None
    evaluated_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def enforce_eval_mode_redaction(self) -> JuryVerdict:
        if self.mode == "EVAL_MODE" and self.prep_debrief is not None:
            raise ValueError("prep_debrief MUST be None in EVAL_MODE")
        return self
