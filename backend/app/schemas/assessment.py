"""Organizer Assessment and Candidate Join schemas."""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import (
    DifficultyLevel,
    RepoSourceType,
    RoleTrack,
    StrictModel,
    TaskType,
    new_uuid,
    utc_now,
)
from app.schemas.scoring import ScoringRubricConfig, VoiceVivaDepth
from app.schemas.session import GITHUB_URL_PATTERN

AssessmentStatus = Literal["ACTIVE", "STOPPED"]


def generate_invite_code() -> str:
    """Generate a human-friendly invite code like CF-8A4K2Q."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    token = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"CF-{token}"


class AssessmentCreateRequest(StrictModel):
    """Organizer payload to create a reusable candidate/student assessment."""

    title: str = Field(min_length=4, max_length=140)
    organization_name: str = Field(default="Acme Engineering", min_length=2, max_length=120)
    role_track: RoleTrack
    task_type: TaskType = "BUG_FIX"
    repo_source_type: RepoSourceType = "TEMPLATE"
    repo_source_ref: str = Field(default="", max_length=512)
    difficulty: DifficultyLevel = "senior"
    time_limit_minutes: int = Field(default=60, ge=5, le=300)
    ai_harness_enabled: bool = True
    sandbox_gemini_api_enabled: bool = True
    ai_prompt_budget: int | None = Field(default=15, ge=1, le=200)
    custom_instructions: str = Field(default="", max_length=2000)
    problem_statement_md: str = Field(default="", max_length=10000)
    assessment_guidelines_md: str = Field(default="", max_length=10000)
    candidate_chat_instructions: str = Field(default="", max_length=3000)
    candidate_chat_skill_md: str = Field(default="", max_length=10000)
    candidate_chat_skills: list[str] = Field(default_factory=list)
    candidate_gemini_model: str = Field(default="gemini-2.5-flash", max_length=128)
    candidate_api_key: str | None = Field(default=None, max_length=256)
    allow_direct_coding_agent: bool = False
    screen_observer_enabled: bool = False
    screen_capture_interval_seconds: int = Field(default=30, ge=10, le=120)
    voice_viva_enabled: bool = False
    voice_viva_questions: list[str] = Field(default_factory=list)
    voice_viva_depth: VoiceVivaDepth = "STANDARD"
    voice_viva_max_followups: int = Field(default=1, ge=0, le=3)
    scoring_rubric: ScoringRubricConfig | None = None

    @model_validator(mode="after")
    def validate_source(self) -> AssessmentCreateRequest:
        self.candidate_gemini_model = self.candidate_gemini_model.strip() or "gemini-2.5-flash"
        self.voice_viva_questions = [
            q.strip() for q in self.voice_viva_questions if q and q.strip()
        ]
        if self.candidate_api_key is not None:
            cleaned_key = self.candidate_api_key.strip()
            self.candidate_api_key = cleaned_key or None
        if self.repo_source_type == "EMPTY_PROJECT":
            if not self.repo_source_ref.strip():
                self.repo_source_ref = "empty"
        elif self.repo_source_type == "UPLOADED_FOLDER":
            if not self.repo_source_ref.strip():
                self.repo_source_ref = "uploaded"
        elif not self.repo_source_ref.strip():
            raise ValueError(
                "repo_source_ref is required when repo_source_type is not EMPTY_PROJECT or UPLOADED_FOLDER"
            )
        if self.repo_source_type == "GITHUB_URL" and not GITHUB_URL_PATTERN.match(
            self.repo_source_ref
        ):
            raise ValueError(
                "Invalid GitHub URL. Must strictly match https://github.com/<owner>/<repo>[.git]"
            )
        return self


class AssessmentConfig(StrictModel):
    """Persisted Organizer Assessment campaign with shareable candidate invite code."""

    assessment_id: str = Field(default_factory=new_uuid)
    invite_code: str = Field(default_factory=generate_invite_code)
    title: str
    organization_name: str = "Acme Engineering"
    role_track: RoleTrack
    task_type: TaskType = "BUG_FIX"
    repo_source_type: RepoSourceType = "TEMPLATE"
    repo_source_ref: str = Field(default="", max_length=512)
    difficulty: DifficultyLevel = "senior"
    time_limit_minutes: int = Field(default=60, ge=5, le=300)
    ai_harness_enabled: bool = True
    sandbox_gemini_api_enabled: bool = True
    ai_prompt_budget: int | None = 15
    custom_instructions: str = ""
    problem_statement_md: str = Field(default="", max_length=10000)
    assessment_guidelines_md: str = Field(default="", max_length=10000)
    candidate_chat_instructions: str = Field(default="", max_length=3000)
    candidate_chat_skill_md: str = Field(default="", max_length=10000)
    candidate_chat_skills: list[str] = Field(default_factory=list)
    candidate_gemini_model: str = Field(default="gemini-2.5-flash", max_length=128)
    candidate_api_key: str | None = Field(default=None, max_length=256)
    allow_direct_coding_agent: bool = False
    screen_observer_enabled: bool = False
    screen_capture_interval_seconds: int = Field(default=30, ge=10, le=120)
    voice_viva_enabled: bool = False
    voice_viva_questions: list[str] = Field(default_factory=list)
    voice_viva_depth: VoiceVivaDepth = "STANDARD"
    voice_viva_max_followups: int = Field(default=1, ge=0, le=3)
    scoring_rubric: ScoringRubricConfig | None = None
    status: AssessmentStatus = "ACTIVE"
    staged_ready: bool = False
    scenario_injected: bool = False
    created_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def normalize_empty_project_ref(self) -> AssessmentConfig:
        self.candidate_gemini_model = self.candidate_gemini_model.strip() or "gemini-2.5-flash"
        self.voice_viva_questions = [
            q.strip() for q in self.voice_viva_questions if q and q.strip()
        ]
        if self.candidate_api_key is not None:
            cleaned_key = self.candidate_api_key.strip()
            self.candidate_api_key = cleaned_key or None
        if self.repo_source_type == "EMPTY_PROJECT":
            if not self.repo_source_ref.strip():
                self.repo_source_ref = "empty"
        elif self.repo_source_type == "UPLOADED_FOLDER":
            if not self.repo_source_ref.strip():
                self.repo_source_ref = "uploaded"
        elif not self.repo_source_ref.strip():
            raise ValueError(
                "repo_source_ref is required when repo_source_type is not EMPTY_PROJECT or UPLOADED_FOLDER"
            )
        return self


class AssessmentUpdateRequest(StrictModel):
    """Organizer payload to update AI Assistant rules, skills, content, budget, and candidate API key."""

    problem_statement_md: str | None = Field(default=None, max_length=10000)
    assessment_guidelines_md: str | None = Field(default=None, max_length=10000)
    candidate_chat_instructions: str | None = Field(default=None, max_length=3000)
    candidate_chat_skill_md: str | None = Field(default=None, max_length=10000)
    candidate_chat_skills: list[str] | None = None
    candidate_gemini_model: str | None = Field(default=None, max_length=128)
    sandbox_gemini_api_enabled: bool | None = None
    candidate_api_key: str | None = Field(default=None, max_length=256)
    ai_prompt_budget: int | None = Field(default=None, ge=1, le=200)
    ai_harness_enabled: bool | None = None
    screen_observer_enabled: bool | None = None
    screen_capture_interval_seconds: int | None = Field(default=None, ge=10, le=120)
    voice_viva_enabled: bool | None = None
    voice_viva_questions: list[str] | None = None
    voice_viva_depth: VoiceVivaDepth | None = None
    voice_viva_max_followups: int | None = Field(default=None, ge=0, le=3)
    scoring_rubric: ScoringRubricConfig | None = None


class AssessmentRestartRequest(StrictModel):
    """Organizer payload to restart an assessment with an updated time limit."""

    time_limit_minutes: int = Field(ge=5, le=300)
    reopen_stopped_sessions: bool = True


class SessionRestartRequest(StrictModel):
    """Organizer payload to restart an individual candidate session with an updated time limit."""

    time_limit_minutes: int = Field(ge=5, le=300)


class CandidateJoinRequest(StrictModel):
    """Payload submitted by a candidate/student joining via invite code."""

    candidate_name: str = Field(min_length=2, max_length=120)
    candidate_email: str = Field(min_length=3, max_length=180)
