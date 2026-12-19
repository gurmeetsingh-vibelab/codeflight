"""Pydantic v2 schemas and validation helpers for Plane A multimodal agents."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import utc_now

ScreenFocusState = Literal[
    "ON_TASK",
    "DOCUMENTATION",
    "OFF_TASK",
    "EXTERNAL_AI_DETECTED",
    "IDLE",
]

ScreenObservationSource = Literal[
    "SCREEN_CAPTURE",
    "VISIBILITY_EVENT",
    "WORKSPACE_SNAPSHOT",
]

_SAFE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


class MultimodalError(Exception):
    """Base error raised by Plane A multimodal agents."""


class InvalidIdentifierError(MultimodalError):
    """Raised when a session_id, observation_id, or response_id fails traversal checks."""


class InvalidMediaError(MultimodalError):
    """Raised when uploaded media has an unsupported MIME type or empty payload."""


class PayloadTooLargeError(MultimodalError):
    """Raised when uploaded screen frame or audio recording exceeds size limits."""


class FollowUpLimitReachedError(MultimodalError):
    """Raised when a candidate exceeds the organizer-configured Voice Viva follow-up limit."""


def validate_safe_id(value: str, label: str = "identifier") -> str:
    """Strictly validate an identifier against path traversal and special characters."""
    cleaned = (value or "").strip()
    if not cleaned or not _SAFE_ID_PATTERN.match(cleaned):
        raise InvalidIdentifierError(f"Invalid {label}: contains disallowed characters")
    return cleaned


class ScreenFrameObservation(BaseModel):
    """Single Plane A visual or focus observation recorded for a candidate session."""

    observation_id: str
    session_id: str
    captured_at: datetime = Field(default_factory=utc_now)
    source: ScreenObservationSource
    active_file: str | None = None
    focus_state: ScreenFocusState
    activity_summary: str
    workspace_comprehension_signal: str = ""
    integrity_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    has_frame_image: bool = False
    frame_filename: str | None = None
    engine: str = "deterministic_offline"


class ScreenObservationSummary(BaseModel):
    """Aggregated Organizer review summary of all screen & focus observations."""

    total_observations: int = 0
    frame_count: int = 0
    on_task_pct: float = 0.0
    off_task_count: int = 0
    integrity_flag_count: int = 0
    focus_breakdown: dict[str, int] = Field(default_factory=dict)
    narrative_summary: str = ""
    observations: list[ScreenFrameObservation] = Field(default_factory=list)


class VoiceQuestionItem(BaseModel):
    """Candidate-safe oral engineering viva question item."""

    index: int = Field(ge=0)
    category: str
    question: str
    answered: bool = False
    followups_used: int = Field(default=0, ge=0)
    followups_remaining: int = Field(default=0, ge=0)


class VoiceRubricScores(BaseModel):
    """Four-dimension technical oral viva scores plus weighted overall score (0-100)."""

    code_comprehension_score: float = Field(ge=0.0, le=100.0)
    root_cause_clarity_score: float = Field(ge=0.0, le=100.0)
    architecture_depth_score: float = Field(ge=0.0, le=100.0)
    communication_clarity_score: float = Field(ge=0.0, le=100.0)
    overall_score: float = Field(ge=0.0, le=100.0)


class VoiceResponseRecord(BaseModel):
    """Single persisted Plane A Voice Viva candidate response and rubric evaluation."""

    response_id: str
    session_id: str
    question_index: int = Field(ge=0)
    question_text: str
    submitted_at: datetime = Field(default_factory=utc_now)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    has_audio: bool = False
    audio_filename: str | None = None
    audio_mime_type: str | None = None
    transcript: str = ""
    scores: VoiceRubricScores
    strengths: list[str] = Field(default_factory=list)
    gaps_and_followups: list[str] = Field(default_factory=list)
    ai_follow_up_question: str = ""
    is_follow_up: bool = False
    followup_number: int = Field(default=0, ge=0)
    follow_up_limit_reached: bool = False
    calibration_level: str = ""
    engine: str = "deterministic_offline"


class VoiceVivaSummary(BaseModel):
    """Aggregated Organizer scorecard and transcript report for Voice Viva."""

    total_questions: int = 0
    answered_count: int = 0
    avg_overall_score: float | None = None
    avg_code_comprehension: float | None = None
    avg_root_cause_clarity: float | None = None
    avg_architecture_depth: float | None = None
    avg_communication_clarity: float | None = None
    voice_viva_depth: str = "STANDARD"
    voice_viva_max_followups: int = Field(default=1, ge=0, le=3)
    calibration_label: str = ""
    executive_summary: str = ""
    responses: list[VoiceResponseRecord] = Field(default_factory=list)
