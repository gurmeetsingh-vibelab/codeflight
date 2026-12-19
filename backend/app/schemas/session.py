"""Session configuration and lifecycle schemas."""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import Field, model_validator

from app.schemas.common import (
    DifficultyLevel,
    OperatingMode,
    RepoSourceType,
    RoleTrack,
    SessionStatus,
    StrictModel,
    TaskType,
    new_uuid,
    utc_now,
)

GITHUB_URL_PATTERN = re.compile(
    r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:\.git)?$"
)


class SessionCreateRequest(StrictModel):
    """Payload for POST /api/v1/sessions."""

    role_track: RoleTrack
    mode: OperatingMode
    task_type: TaskType = "BUG_FIX"
    repo_source_type: RepoSourceType = "TEMPLATE"
    repo_source_ref: str = Field(default="", max_length=512)
    difficulty: DifficultyLevel = "senior"
    time_limit_minutes: int | None = Field(default=None, ge=5, le=300)
    ai_harness_enabled: bool = True
    sandbox_gemini_api_enabled: bool = True
    ai_prompt_budget: int | None = Field(default=None, ge=1, le=200)
    ai_token_budget: int | None = Field(default=None, ge=1000, le=500000)
    candidate_id: str | None = Field(default=None, max_length=128)
    custom_instructions: str = Field(default="", max_length=2000)
    problem_statement_md: str = Field(default="", max_length=10000)
    assessment_guidelines_md: str = Field(default="", max_length=10000)
    candidate_chat_instructions: str = Field(default="", max_length=3000)
    candidate_chat_skill_md: str = Field(default="", max_length=10000)
    candidate_chat_skills: list[str] = Field(default_factory=list)
    candidate_gemini_model: str = Field(default="gemini-2.5-flash", max_length=128)
    candidate_api_key: str | None = Field(default=None, max_length=256)
    allow_direct_coding_agent: bool = False

    @model_validator(mode="after")
    def validate_mode_and_source(self) -> SessionCreateRequest:
        self.candidate_gemini_model = self.candidate_gemini_model.strip() or "gemini-2.5-flash"
        if self.candidate_api_key is not None:
            cleaned_key = self.candidate_api_key.strip()
            self.candidate_api_key = cleaned_key or None
        if self.mode == "EVAL_MODE" and self.time_limit_minutes is None:
            self.time_limit_minutes = 60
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


class SessionConfig(StrictModel):
    """Persisted configuration and state of an evaluation/prep session."""

    session_id: str = Field(default_factory=new_uuid)
    role_track: RoleTrack
    mode: OperatingMode
    repo_source_type: RepoSourceType
    repo_source_ref: str = Field(default="", max_length=512)
    difficulty: DifficultyLevel = "senior"
    time_limit_minutes: int | None = Field(default=None, ge=5, le=300)
    ai_harness_enabled: bool = True
    sandbox_gemini_api_enabled: bool = True
    ai_prompt_budget: int | None = Field(default=None, ge=1, le=200)
    ai_token_budget: int | None = Field(default=None, ge=1000, le=500000)
    candidate_id: str | None = Field(default=None, max_length=128)
    candidate_name: str | None = Field(default=None, max_length=120)
    candidate_email: str | None = Field(default=None, max_length=180)
    assessment_id: str | None = Field(default=None, max_length=64)
    assessment_title: str | None = Field(default=None, max_length=140)
    task_type: TaskType = "BUG_FIX"
    problem_statement_md: str = Field(default="", max_length=10000)
    assessment_guidelines_md: str = Field(default="", max_length=10000)
    candidate_chat_instructions: str = Field(default="", max_length=3000)
    candidate_chat_skill_md: str = Field(default="", max_length=10000)
    candidate_chat_skills: list[str] = Field(default_factory=list)
    candidate_gemini_model: str = Field(default="gemini-2.5-flash", max_length=128)
    candidate_api_key: str | None = Field(default=None, max_length=256)
    allow_direct_coding_agent: bool = False
    status: SessionStatus = "PROVISIONING"
    baseline_commit_sha: str | None = Field(default=None, min_length=7, max_length=40)
    incident_commit_sha: str | None = Field(default=None, min_length=7, max_length=40)
    created_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    expires_at: datetime | None = None
    submitted_at: datetime | None = None

    @model_validator(mode="after")
    def normalize_empty_project_ref(self) -> SessionConfig:
        self.candidate_gemini_model = self.candidate_gemini_model.strip() or "gemini-2.5-flash"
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
