"""Chronological trajectory telemetry event schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Field, model_validator

from app.schemas.common import StrictModel, new_uuid, utc_now

EventType = Literal[
    "FILE_READ",
    "FILE_EDIT",
    "TERMINAL_CMD",
    "TEST_RUN",
    "AI_PROMPT",
    "AI_DIFF_APPLIED",
    "HYPOTHESIS_SUBMITTED",
    "SCREEN_OBSERVATION",
    "VOICE_RESPONSE",
]

ActorType = Literal[
    "CANDIDATE",
    "EMBEDDED_HARNESS",
    "CUSTOM_AGENT_SCRIPT",
    "SYSTEM",
]


class FileReadPayload(StrictModel):
    path: str
    start_line: int | None = None
    end_line: int | None = None
    duration_ms: int | None = Field(default=None, ge=0)


class FileEditPayload(StrictModel):
    path: str
    lines_added: int = Field(ge=0)
    lines_removed: int = Field(ge=0)
    unified_diff: str = Field(max_length=32768)
    edit_source: Literal["MANUAL", "AI_APPLIED", "TERMINAL_SCRIPT"] = "MANUAL"


class TerminalCmdPayload(StrictModel):
    command: str
    cwd: str = "."
    exit_code: int | None = None
    stdout_excerpt: str = Field(default="", max_length=4096)
    stderr_excerpt: str = Field(default="", max_length=4096)
    duration_ms: int = Field(default=0, ge=0)
    detected_custom_agent: bool = False


class TestRunPayload(StrictModel):
    command: str
    framework: str = "pytest"
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    errors: int = Field(default=0, ge=0)
    exit_code: int
    duration_ms: int = Field(default=0, ge=0)


class AiPromptPayload(StrictModel):
    prompt_id: str = Field(default_factory=new_uuid)
    prompt_text: str = Field(min_length=1)
    referenced_files: list[str] = Field(default_factory=list)
    referenced_logs: bool = False
    states_hypothesis: bool = False
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    tool_calls: list[str] = Field(default_factory=list)


class AiDiffAppliedPayload(StrictModel):
    prompt_id: str
    files_modified: list[str] = Field(min_length=1)
    lines_added: int = Field(ge=0)
    lines_removed: int = Field(ge=0)
    reviewed_before_apply: bool = False
    unified_diff: str = Field(max_length=32768)


class HypothesisSubmittedPayload(StrictModel):
    hypothesis_text: str = Field(min_length=10)
    suspected_files: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)


class ScreenObservationPayload(StrictModel):
    observation_id: str
    source: Literal["SCREEN_CAPTURE", "VISIBILITY_EVENT", "WORKSPACE_SNAPSHOT"]
    focus_state: Literal[
        "ON_TASK",
        "DOCUMENTATION",
        "OFF_TASK",
        "EXTERNAL_AI_DETECTED",
        "IDLE",
    ]
    activity_summary: str
    integrity_flags: list[str] = Field(default_factory=list)
    active_file: str | None = None
    has_frame_image: bool = False


class VoiceResponsePayload(StrictModel):
    response_id: str
    question_index: int
    question_text: str
    transcript_excerpt: str = ""
    duration_seconds: float = 0.0
    has_audio: bool = False
    overall_score: float = 0.0
    code_comprehension_score: float = 0.0
    root_cause_clarity_score: float = 0.0
    architecture_depth_score: float = 0.0
    communication_clarity_score: float = 0.0


PAYLOAD_MODEL_MAP: dict[str, type[StrictModel]] = {
    "FILE_READ": FileReadPayload,
    "FILE_EDIT": FileEditPayload,
    "TERMINAL_CMD": TerminalCmdPayload,
    "TEST_RUN": TestRunPayload,
    "AI_PROMPT": AiPromptPayload,
    "AI_DIFF_APPLIED": AiDiffAppliedPayload,
    "HYPOTHESIS_SUBMITTED": HypothesisSubmittedPayload,
    "SCREEN_OBSERVATION": ScreenObservationPayload,
    "VOICE_RESPONSE": VoiceResponsePayload,
}


class TrajectoryEvent(StrictModel):
    """Single chronological event captured by Observer 1 or Observer 2."""

    event_id: str = Field(default_factory=new_uuid)
    session_id: str
    seq: int = Field(ge=1)
    timestamp: datetime = Field(default_factory=utc_now)
    event_type: EventType
    actor: ActorType = "CANDIDATE"
    payload: dict[str, Any]

    @model_validator(mode="after")
    def validate_typed_payload(self) -> TrajectoryEvent:
        model_cls = PAYLOAD_MODEL_MAP[self.event_type]
        validated = model_cls.model_validate(self.payload)
        self.payload = validated.model_dump()
        return self
