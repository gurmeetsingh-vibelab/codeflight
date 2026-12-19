"""Pydantic v2 schemas for Plane A Conversation Memory and Guardrails."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import new_uuid, utc_now

GuardrailCategory = Literal[
    "PROMPT_INJECTION",
    "SECRET_EXFILTRATION",
    "GROUND_TRUTH_LEAK",
    "RULE_EXTRACTION",
]
GuardrailAction = Literal["BLOCKED", "REDACTED"]


class WorkspaceGuardrails(BaseModel):
    """Organizer-configurable guardrails enforced for the Workspace Agent."""

    enforce_no_syntax_errors: bool = True
    enforce_hidden_test_isolation: bool = True
    enforce_natural_language_brief: bool = True
    custom_rules: list[str] = Field(default_factory=list)


class WorkspaceMemoryState(BaseModel):
    """Persisted Plane A memory & guardrails for an Organizer Workspace Agent."""

    rolling_summary: str = ""
    architecture_notes: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)
    scenario_state_summary: str = ""
    pinned_decisions: list[str] = Field(default_factory=list)
    active_files_context: list[str] = Field(default_factory=list)
    guardrails: WorkspaceGuardrails = Field(default_factory=WorkspaceGuardrails)
    total_turns_archived: int = Field(default=0, ge=0)
    compaction_count: int = Field(default=0, ge=0)
    updated_at: datetime = Field(default_factory=utc_now)


class ContextMetrics(BaseModel):
    """Live context window utilization metrics for the Organizer Workspace Agent."""

    estimated_context_tokens: int = Field(default=0, ge=0)
    context_budget_tokens: int = Field(default=24000, ge=1000)
    context_utilization_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    recent_turns_in_window: int = Field(default=0, ge=0)
    archived_turns: int = Field(default=0, ge=0)
    active_files_count: int = Field(default=0, ge=0)
    repo_files_count: int = Field(default=0, ge=0)


class WorkspaceMemoryUpdateRequest(BaseModel):
    """Partial update payload for Organizer Workspace Agent memory & guardrails."""

    rolling_summary: str | None = Field(default=None, max_length=6000)
    architecture_notes: list[str] | None = None
    open_issues: list[str] | None = None
    pinned_decisions: list[str] | None = None
    guardrails: WorkspaceGuardrails | None = None


class GuardrailEvent(BaseModel):
    """Plane A audit record of a blocked prompt or redacted assistant output."""

    timestamp: datetime = Field(default_factory=utc_now)
    category: GuardrailCategory
    action: GuardrailAction
    excerpt: str = Field(default="", max_length=300)


class CandidateChatTurn(BaseModel):
    """Single candidate-visible turn in a multi-turn AI Studio conversation."""

    turn_id: str = Field(default_factory=new_uuid, min_length=1, max_length=64)
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime = Field(default_factory=utc_now)
    cancelled: bool = False


class CandidateChatMemory(BaseModel):
    """Plane A persisted conversation memory & guardrail audit log for a candidate session."""

    session_id: str = Field(min_length=1, max_length=128)
    rolling_summary: str = ""
    turns: list[CandidateChatTurn] = Field(default_factory=list)
    files_discussed: list[str] = Field(default_factory=list)
    guardrail_events: list[GuardrailEvent] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=utc_now)
