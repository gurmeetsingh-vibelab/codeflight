"""Plane B Embedded AI Coding Harness endpoints with EVAL_MODE budget enforcement."""

from __future__ import annotations

import asyncio
from contextlib import suppress

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from app.api.deps import (
    get_ai_harness,
    get_app_settings,
    get_collector,
    get_repo,
    get_session_or_404,
)
from app.harness import execute_agent_flow
from app.memory import get_candidate_safe_turns
from app.middleware import ensure_session_not_expired, resolve_jailed_path
from app.schemas.harness import AgentFlowRequest, ApplyDiffRequest, HarnessPromptRequest

router = APIRouter(prefix="/api/v1/sessions/{session_id}/harness", tags=["harness"])


@router.get("/history")
async def get_harness_history(
    session_id: str,
    request: Request,
) -> dict[str, object]:
    """Return candidate-safe persisted multi-turn AI Studio chat history from Plane A."""
    await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    turns = await asyncio.to_thread(get_candidate_safe_turns, settings, session_id)
    return {"turns": turns}


@router.post("/prompt", response_model=None)
async def prompt_ai_harness(
    session_id: str,
    payload: HarnessPromptRequest,
    request: Request,
) -> dict[str, object] | JSONResponse:
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    if not session.ai_harness_enabled:
        raise HTTPException(status_code=403, detail="Embedded AI harness is disabled for this session")
    if payload.mode == "agent" and not session.allow_direct_coding_agent:
        raise HTTPException(
            status_code=403,
            detail=(
                "Direct in-IDE coding agent is disabled for this assessment; "
                "use Gemini Chat or build your own workflow via $BUGFORGE_GEMINI_ENDPOINT"
            ),
        )

    repo = get_repo(request)
    events = await repo.list_events(session_id)
    prior_prompts = [e for e in events if e.event_type == "AI_PROMPT"]
    used_prompts = len(prior_prompts)
    used_tokens = sum(
        int(e.payload.get("tokens_in", 0)) + int(e.payload.get("tokens_out", 0))
        for e in prior_prompts
    )

    if session.ai_prompt_budget is not None and used_prompts >= session.ai_prompt_budget:
        raise HTTPException(status_code=429, detail="AI prompt budget exhausted for this session")
    if session.ai_token_budget is not None and used_tokens >= session.ai_token_budget:
        raise HTTPException(status_code=429, detail="AI token budget exhausted for this session")

    workspace_repo = get_app_settings(request).workspace_repo_dir(session_id)
    rem_prompts = (
        max(0, session.ai_prompt_budget - used_prompts - 1)
        if session.ai_prompt_budget is not None
        else None
    )
    rem_tokens = (
        max(0, session.ai_token_budget - used_tokens)
        if session.ai_token_budget is not None
        else None
    )

    ask_task = asyncio.create_task(
        get_ai_harness(request).ask(
            session_id=session_id,
            workspace_repo=workspace_repo,
            request=payload,
            remaining_prompts=rem_prompts,
            remaining_tokens=rem_tokens,
            candidate_chat_instructions=session.candidate_chat_instructions,
            candidate_chat_skills=session.candidate_chat_skills,
            candidate_chat_skill_md=session.candidate_chat_skill_md,
            candidate_gemini_model=session.candidate_gemini_model,
        )
    )

    async def _watch_client_disconnect() -> None:
        while not ask_task.done():
            if await request.is_disconnected():
                ask_task.cancel()
                return
            await asyncio.sleep(0.15)

    disconnect_watcher = asyncio.create_task(_watch_client_disconnect())
    try:
        response, tool_calls = await ask_task
    except asyncio.CancelledError:
        ask_task.cancel()
        ask_task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
        return JSONResponse(status_code=499, content={"cancelled": True})
    finally:
        disconnect_watcher.cancel()
        with suppress(asyncio.CancelledError):
            await disconnect_watcher

    if await request.is_disconnected():
        return JSONResponse(status_code=499, content={"cancelled": True})

    prior_hypotheses = any(e.event_type == "HYPOTHESIS_SUBMITTED" for e in events)
    await get_collector(request).record(
        session_id=session_id,
        event_type="AI_PROMPT",
        actor="CANDIDATE",
        payload={
            "prompt_id": response.prompt_id,
            "prompt_text": payload.prompt_text,
            "referenced_files": payload.referenced_files,
            "referenced_logs": bool(payload.include_logs),
            "states_hypothesis": prior_hypotheses or "because" in payload.prompt_text.lower(),
            "tokens_in": response.tokens_in,
            "tokens_out": response.tokens_out,
            "tool_calls": tool_calls,
        },
    )
    return response.model_dump(mode="json")


@router.post("/apply-diff")
async def apply_harness_diff(
    session_id: str,
    payload: ApplyDiffRequest,
    request: Request,
) -> dict[str, object]:
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)

    diffs = get_ai_harness(request).get_pending_diffs(session_id, payload.prompt_id)
    workspace_repo = get_app_settings(request).workspace_repo_dir(session_id)

    applied_files: list[str] = []
    combined_diff: list[str] = []
    for diff in diffs:
        target = resolve_jailed_path(workspace_repo, diff.path)
        target.write_text(diff.new_content, encoding="utf-8")
        applied_files.append(diff.path)
        combined_diff.append(diff.unified_diff)

    evt = await get_collector(request).record(
        session_id=session_id,
        event_type="AI_DIFF_APPLIED",
        actor="EMBEDDED_HARNESS",
        payload={
            "prompt_id": payload.prompt_id,
            "files_modified": applied_files or ["(no-op)"],
            "lines_added": sum(d.unified_diff.count("\n+") for d in diffs),
            "lines_removed": sum(d.unified_diff.count("\n-") for d in diffs),
            "reviewed_before_apply": payload.reviewed_before_apply,
            "unified_diff": "\n".join(combined_diff)[:32000],
        },
    )
    return {"applied_files": applied_files, "event_id": evt.event_id}


@router.post("/flow")
async def run_agent_flow(
    session_id: str,
    payload: AgentFlowRequest,
    request: Request,
) -> dict[str, object]:
    """Execute a candidate-configured Agent Flow / Loop and record full telemetry."""
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    if not session.ai_harness_enabled:
        raise HTTPException(status_code=403, detail="AI harness is disabled for this session")

    workspace_repo = get_app_settings(request).workspace_repo_dir(session_id)
    result = await execute_agent_flow(
        session_id=session_id,
        workspace_repo=workspace_repo,
        flow=payload,
    )

    await get_collector(request).record(
        session_id=session_id,
        event_type="TERMINAL_CMD",
        actor="CUSTOM_AGENT_SCRIPT",
        payload={
            "command": f"agent_flow:{payload.flow_name} (steps={','.join(payload.steps)}, iters={result.iterations_run})",
            "cwd": ".",
            "exit_code": 0 if result.tests_passed else 1,
            "detected_custom_agent": True,
        },
    )
    return result.model_dump(mode="json")
