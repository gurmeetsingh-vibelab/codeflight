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
from app.schemas.scoring import ScoringRubricConfig, VoiceVivaDepth

MASK_SENTINEL = "••••"


def mask_api_key(raw_key: str | None) -> str | None:
    """Return a non-reversible masked preview of an API key for Organizer UI display."""
    if not raw_key or not raw_key.strip():
        return None
    cleaned = raw_key.strip()
    if MASK_SENTINEL in cleaned:
        return cleaned
    if len(cleaned) <= 8:
        return f"{MASK_SENTINEL}{cleaned[-2:]}"
    return f"{cleaned[:4]}{MASK_SENTINEL}{cleaned[-4:]}"


def is_masked_api_key(value: str | None) -> bool:
    """Return True when a PATCH payload carries back a masked key placeholder unchanged."""
    return bool(value and MASK_SENTINEL in value)


def generate_sandbox_proxy_token() -> str:
    """Generate an opaque, per-session Plane B proxy token (never a raw Gemini API key)."""
    import secrets

    return f"bf_cand_{secrets.token_hex(16)}"


def is_scoped_sandbox_token(value: str | None) -> bool:
    """Return True only for opaque session-scoped proxy tokens safe to expose in Plane B."""
    return bool(value and value.strip().startswith("bf_cand_"))


def dump_session_for_candidate(session: SessionConfig) -> dict[str, object]:
    """Serialize SessionConfig for Plane B responses without ever leaking raw Plane A/organizer API keys."""
    data = session.model_dump(mode="json")
    data["candidate_api_key"] = None
    return data


def dump_session_for_organizer(session: SessionConfig) -> dict[str, object]:
    """Serialize SessionConfig for Organizer responses with any upstream API key masked."""
    data = session.model_dump(mode="json")
    data["candidate_api_key"] = mask_api_key(session.candidate_api_key)
    return data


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
    candidate_sandbox_token: str | None = Field(default=None, max_length=128)
    allow_direct_coding_agent: bool = False
    screen_observer_enabled: bool = False
    screen_capture_interval_seconds: int = Field(default=30, ge=10, le=120)
    voice_viva_enabled: bool = False
    voice_viva_questions: list[str] = Field(default_factory=list)
    voice_viva_depth: VoiceVivaDepth = "STANDARD"
    voice_viva_max_followups: int = Field(default=1, ge=0, le=3)
    scoring_rubric: ScoringRubricConfig | None = None

    @model_validator(mode="after")
    def validate_mode_and_source(self) -> SessionCreateRequest:
        self.candidate_gemini_model = self.candidate_gemini_model.strip() or "gemini-2.5-flash"
        self.voice_viva_questions = [
            q.strip() for q in self.voice_viva_questions if q and q.strip()
        ]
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
    candidate_sandbox_token: str | None = Field(default=None, max_length=128)
    allow_direct_coding_agent: bool = False
    screen_observer_enabled: bool = False
    screen_capture_interval_seconds: int = Field(default=30, ge=10, le=120)
    voice_viva_enabled: bool = False
    voice_viva_questions: list[str] = Field(default_factory=list)
    voice_viva_depth: VoiceVivaDepth = "STANDARD"
    voice_viva_max_followups: int = Field(default=1, ge=0, le=3)
    scoring_rubric: ScoringRubricConfig | None = None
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
        self.voice_viva_questions = [
            q.strip() for q in self.voice_viva_questions if q and q.strip()
        ]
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
