"""Pydantic v2 schemas for the Organizer Workspace Coding & Planning Agent."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import utc_now

OrganizerAgentMode = Literal["chat", "agent"]
OrganizerTaskMode = Literal["auto", "build", "debug_fix", "inject_scenario", "review_refactor"]
AgentEngineKind = Literal["antigravity_sdk", "gemini_agent_loop", "deterministic_fallback"]
StepStatus = Literal["done", "error", "info"]


class AgentStepCitation(BaseModel):
    """A single verifiable, cited action taken by the Organizer Workspace Agent."""

    step_index: int = Field(ge=1)
    action: str = Field(min_length=1, max_length=64)
    tool_name: str = Field(min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=300)
    target_path: str | None = Field(default=None, max_length=512)
    status: StepStatus = "done"
    lines_added: int = Field(default=0, ge=0)
    lines_removed: int = Field(default=0, ge=0)
    detail: str | None = Field(default=None, max_length=4000)
    timestamp: datetime = Field(default_factory=utc_now)


class OrganizerAgentMessage(BaseModel):
    """Persisted turn in an Organizer Workspace Agent conversation."""

    message_id: str = Field(min_length=1, max_length=64)
    role: Literal["user", "assistant"]
    mode: OrganizerAgentMode = "agent"
    content: str
    engine: AgentEngineKind | None = None
    model: str | None = None
    steps: list[AgentStepCitation] = Field(default_factory=list)
    files_changed: list[str] = Field(default_factory=list)
    scenario_updated: bool = False
    cancelled: bool = False
    created_at: datetime = Field(default_factory=utc_now)


class OrganizerAgentChatRequest(BaseModel):
    """Request payload for talking to or tasking the Organizer Workspace Agent."""

    message: str = Field(min_length=1, max_length=8000)
    mode: OrganizerAgentMode = "agent"
    task_mode: OrganizerTaskMode = "auto"
    model: str | None = Field(default=None, max_length=120)
    run_id: str | None = Field(default=None, max_length=120)
    active_editor_file: str | None = Field(default=None, max_length=512)


class OrganizerAgentCancelRequest(BaseModel):
    """Optional payload identifying a specific active agent run to cancel."""

    run_id: str | None = Field(default=None, max_length=120)


class OrganizerAgentChatResponse(BaseModel):
    """Structured report returned after a Chat/Plan or Coding Agent turn."""

    reply_markdown: str
    mode: OrganizerAgentMode
    engine: AgentEngineKind
    model: str
    steps: list[AgentStepCitation] = Field(default_factory=list)
    files_changed: list[str] = Field(default_factory=list)
    diff_text: str = ""
    staged_ready: bool = True
    scenario_injected: bool = False
    cancelled: bool = False
    ticket: dict[str, Any] | None = None
    ground_truth: dict[str, Any] | None = None
    problem_statement_md: str | None = None
    dossier: dict[str, Any] | None = None
    context_metrics: dict[str, Any] | None = None
    message: OrganizerAgentMessage
