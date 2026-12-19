"""Request/response schemas for AI Studio (Chat, Coding Agent, Agent Flow), Hypotheses, and Hints."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import StrictModel, new_uuid, utc_now

HarnessMode = Literal["chat", "agent"]
FlowStepType = Literal["RUN_TESTS", "SEARCH_CODE", "INSPECT_FILES", "AGENT_ANALYZE"]


class ToolCallTrace(StrictModel):
    """Structured record of a workspace tool invoked by the Coding Agent."""

    tool: str
    args: str
    status: Literal["ok", "error"] = "ok"
    result_summary: str


class ProposedDiff(StrictModel):
    """File change proposed by the Coding Agent for explicit candidate review."""

    path: str
    unified_diff: str
    new_content: str


class HarnessPromptRequest(StrictModel):
    """Candidate prompt sent to the embedded Plane B AI Studio (Chat or Coding Agent)."""

    prompt_text: str = Field(min_length=1, max_length=8000)
    mode: HarnessMode = "chat"
    referenced_files: list[str] = Field(default_factory=list)
    include_logs: str | None = Field(default=None, max_length=8000)
    run_tests_tool: bool = False


class HarnessPromptResponse(StrictModel):
    """Response from the embedded Plane B AI Studio."""

    prompt_id: str = Field(default_factory=new_uuid)
    mode: HarnessMode = "chat"
    response_markdown: str
    thoughts: list[str] = Field(default_factory=list)
    tool_trace: list[ToolCallTrace] = Field(default_factory=list)
    proposed_diffs: list[ProposedDiff] = Field(default_factory=list)
    tokens_in: int = Field(ge=0)
    tokens_out: int = Field(ge=0)
    remaining_prompts: int | None = None
    remaining_tokens: int | None = None


class ApplyDiffRequest(StrictModel):
    """Applies a proposed AI diff into the candidate workspace."""

    prompt_id: str
    reviewed_before_apply: bool = False


class AgentFlowRequest(StrictModel):
    """Candidate-authored multi-step Agent Flow / Loop configuration."""

    flow_name: str = Field(default="Diagnostic Agent Loop", min_length=2, max_length=100)
    goal: str = Field(min_length=5, max_length=2000)
    steps: list[FlowStepType] = Field(min_length=1, max_length=6)
    target_files: list[str] = Field(default_factory=list)
    search_query: str = Field(default="", max_length=200)
    test_command: str = Field(default="pytest -q", max_length=200)
    max_iterations: int = Field(default=2, ge=1, le=5)
    stop_on_tests_pass: bool = True
    export_sdk_script: bool = False


class FlowStepResult(StrictModel):
    """Output of a single step inside an Agent Flow iteration."""

    iteration: int
    step: FlowStepType
    status: Literal["ok", "failed"]
    summary: str


class AgentFlowResponse(StrictModel):
    """Result of executing or exporting a candidate-built Agent Flow."""

    flow_id: str = Field(default_factory=new_uuid)
    flow_name: str
    iterations_run: int
    tests_passed: bool
    step_results: list[FlowStepResult]
    exported_script_path: str | None = None


class HypothesisRequest(StrictModel):
    """Structured diagnostic hypothesis or architecture note submitted by the candidate."""

    hypothesis_text: str = Field(min_length=10, max_length=4000)
    suspected_files: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)


class HintRequest(StrictModel):
    """PREP_MODE-only Socratic hint request."""

    level: Literal[1, 2, 3] = 1
    question: str | None = Field(default=None, max_length=1000)


class HintResponse(StrictModel):
    """PREP_MODE-only Socratic coaching response."""

    hint_level: Literal[1, 2, 3]
    socratic_guidance: str
    guiding_questions: list[str]
    generated_at: datetime = Field(default_factory=utc_now)
