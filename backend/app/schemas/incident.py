"""Ground truth incident and candidate-facing incident ticket schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import RoleTrack, StrictModel, new_uuid, utc_now


class InjectedDefect(StrictModel):
    """Describes a single realistic, non-syntax defect injected into the repo."""

    defect_id: str = Field(default_factory=new_uuid)
    category: str = Field(min_length=3, max_length=128)
    affected_files: list[str] = Field(min_length=1)
    affected_symbols: list[str] = Field(default_factory=list)
    symptom_description: str = Field(min_length=10)
    why_not_syntax_error: str = Field(min_length=10)


class HiddenTestCommand(StrictModel):
    """Verification command executed exclusively in Plane A against the candidate patch."""

    test_id: str = Field(min_length=2, max_length=64)
    description: str = Field(min_length=5)
    command: list[str] = Field(min_length=1)
    timeout_seconds: int = Field(default=30, ge=5, le=120)
    weight: float = Field(default=1.0, gt=0.0, le=1.0)
    must_pass: bool = True


class SocraticHintTier(StrictModel):
    """Progressive coaching hint tier used by the Socratic Coach in PREP_MODE."""

    level: Literal[1, 2, 3]
    focus_area: str = Field(min_length=3)
    guidance: str = Field(min_length=15)
    guiding_questions: list[str] = Field(min_length=1)


class IncidentTicket(StrictModel):
    """Realistic PagerDuty / Jira / Customer escalation visible to the candidate."""

    ticket_id: str = Field(min_length=3, max_length=64)
    source: Literal["PAGERDUTY", "JIRA", "CUSTOMER_ESCALATION"]
    severity: Literal["SEV1", "SEV2", "SEV3"]
    title: str = Field(min_length=5, max_length=200)
    reported_at: datetime = Field(default_factory=utc_now)
    environment: str = Field(default="production")
    observed_symptoms: list[str] = Field(min_length=1)
    reproduction_clues: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(min_length=1)


class GroundTruthIncident(StrictModel):
    """Plane A-only authoritative incident answer key. Never exposed in EVAL_MODE."""

    incident_id: str = Field(default_factory=new_uuid)
    session_id: str
    role_track: RoleTrack
    defect_count: int = Field(ge=1, le=2)
    defects: list[InjectedDefect] = Field(min_length=1, max_length=2)
    root_cause_summary: str = Field(min_length=30)
    expected_diagnostic_sequence: list[str] = Field(min_length=3)
    canonical_fix_summary: str = Field(min_length=20)
    hidden_verification_commands: list[HiddenTestCommand] = Field(min_length=1)
    socratic_hint_ladder: list[SocraticHintTier] = Field(min_length=3, max_length=3)
    incident_ticket: IncidentTicket
