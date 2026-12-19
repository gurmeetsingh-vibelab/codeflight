"""Session creation, inspection, and submission endpoints."""

from __future__ import annotations

import asyncio
import inspect
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request

from app.adk import JuryPipeline
from app.api.deps import get_app_settings, get_collector, get_repo, get_session_or_404
from app.chaos import inject_incident
from app.ingestion import IngestionError, ValidationError, ingest_repository
from app.schemas.common import utc_now
from app.schemas.session import (
    SessionConfig,
    SessionCreateRequest,
    dump_session_for_candidate,
    generate_sandbox_proxy_token,
    is_scoped_sandbox_token,
)

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


@router.post("", status_code=201)
async def create_session(payload: SessionCreateRequest, request: Request) -> dict[str, object]:
    """Provision a Two-Plane session: ingest repo, inject non-syntax defects, return ticket."""
    settings = get_app_settings(request)
    repo = get_repo(request)

    now = utc_now()
    expires_at = (
        now + timedelta(minutes=payload.time_limit_minutes)
        if payload.time_limit_minutes is not None
        else None
    )
    provided_key = (payload.candidate_api_key or "").strip()
    upstream_key = provided_key if (provided_key and not is_scoped_sandbox_token(provided_key)) else None
    sandbox_token = (
        provided_key
        if is_scoped_sandbox_token(provided_key)
        else (generate_sandbox_proxy_token() if payload.sandbox_gemini_api_enabled else None)
    )

    session = SessionConfig(
        role_track=payload.role_track,
        mode=payload.mode,
        task_type=payload.task_type,
        repo_source_type=payload.repo_source_type,
        repo_source_ref=payload.repo_source_ref,
        difficulty=payload.difficulty,
        time_limit_minutes=payload.time_limit_minutes,
        ai_harness_enabled=payload.ai_harness_enabled,
        sandbox_gemini_api_enabled=payload.sandbox_gemini_api_enabled,
        ai_prompt_budget=payload.ai_prompt_budget,
        ai_token_budget=payload.ai_token_budget,
        candidate_id=payload.candidate_id,
        problem_statement_md=payload.problem_statement_md,
        assessment_guidelines_md=payload.assessment_guidelines_md,
        candidate_chat_instructions=payload.candidate_chat_instructions,
        candidate_chat_skill_md=payload.candidate_chat_skill_md,
        candidate_chat_skills=list(payload.candidate_chat_skills),
        candidate_gemini_model=payload.candidate_gemini_model,
        candidate_api_key=upstream_key,
        candidate_sandbox_token=sandbox_token,
        allow_direct_coding_agent=payload.allow_direct_coding_agent,
        status="PROVISIONING",
        started_at=now,
        expires_at=expires_at,
    )

    try:
        workspace_repo, baseline_sha = await asyncio.to_thread(
            ingest_repository,
            session_id=session.session_id,
            source_type=session.repo_source_type,
            source_ref=session.repo_source_ref,
            settings=settings,
        )
        inject_kwargs: dict[str, object] = {
            "session_id": session.session_id,
            "role_track": session.role_track,
            "workspace_repo_dir": workspace_repo,
            "settings": settings,
        }
        inject_params = inspect.signature(inject_incident).parameters
        if "task_type" in inject_params:
            inject_kwargs["task_type"] = session.task_type
        if "custom_instructions" in inject_params:
            inject_kwargs["custom_instructions"] = payload.custom_instructions
        provisioned = await asyncio.to_thread(inject_incident, **inject_kwargs)
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    session.baseline_commit_sha = baseline_sha
    session.incident_commit_sha = provisioned.incident_commit_sha
    session.status = "ACTIVE"
    await repo.save_session(session)
    await repo.save_ground_truth(provisioned.ground_truth)

    return {
        "session": dump_session_for_candidate(session),
        "incident_ticket": provisioned.ground_truth.incident_ticket.model_dump(mode="json"),
    }


@router.get("")
async def list_sessions(request: Request, limit: int = 25) -> dict[str, object]:
    """List recent sessions."""
    repo = get_repo(request)
    sessions = await repo.list_sessions(limit=limit)
    return {"sessions": [dump_session_for_candidate(s) for s in sessions]}


@router.get("/{session_id}")
async def get_session_details(session_id: str, request: Request) -> dict[str, object]:
    """Return session metadata, candidate-visible incident ticket, timer, and budget usage."""
    session = await get_session_or_404(session_id, request)
    repo = get_repo(request)
    gt = await repo.get_ground_truth(session_id)
    events = await repo.list_events(session_id)

    ai_prompts = [e for e in events if e.event_type == "AI_PROMPT"]
    tokens_used = sum(
        int(e.payload.get("tokens_in", 0)) + int(e.payload.get("tokens_out", 0))
        for e in ai_prompts
    )
    remaining_seconds: int | None = None
    if session.expires_at is not None:
        remaining_seconds = max(0, int((session.expires_at - utc_now()).total_seconds()))

    return {
        "session": dump_session_for_candidate(session),
        "incident_ticket": gt.incident_ticket.model_dump(mode="json") if gt else None,
        "remaining_seconds": remaining_seconds,
        "budget_usage": {
            "prompts_used": len(ai_prompts),
            "prompt_budget": session.ai_prompt_budget,
            "tokens_used": tokens_used,
            "token_budget": session.ai_token_budget,
        },
    }


@router.post("/{session_id}/submit", status_code=200)
async def submit_session(session_id: str, request: Request) -> dict[str, object]:
    """Submit the candidate's fix and trigger Plane A Hidden Verifier + ADK 3-Judge Jury."""
    session = await get_session_or_404(session_id, request)
    repo = get_repo(request)
    settings = get_app_settings(request)
    collector = get_collector(request)

    gt = await repo.get_ground_truth(session_id)
    if gt is None:
        raise HTTPException(status_code=500, detail="Ground truth missing for session")

    session.status = "EVALUATING"
    session.submitted_at = utc_now()
    await repo.save_session(session)

    events = await collector.get_trajectory(session_id)
    stored_agent_configs = await repo.list_agent_configs()
    agent_config_map = {cfg.agent_id: cfg for cfg in stored_agent_configs}
    verdict = await JuryPipeline(settings, agent_configs=agent_config_map).evaluate_session(
        session=session,
        ground_truth=gt,
        events=events,
    )
    await repo.save_verdict(verdict)

    session.status = "COMPLETED"
    await repo.save_session(session)
    return {
        "status": session.status,
        "session_id": session.session_id,
        "verdict_id": verdict.verdict_id,
    }
