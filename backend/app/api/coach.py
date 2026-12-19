"""PREP_MODE-only Socratic Coach, live Observer Step Log, and Ground Truth endpoints.

Guarded by EvalModeGuardMiddleware (HTTP 403 in EVAL_MODE) AND defense-in-depth checks.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from app.adk import (
    AiCollaborationObserverAgent,
    EvalModeForbiddenError,
    ExecutionObserverAgent,
    SocraticCoachAgent,
)
from app.api.deps import get_app_settings, get_repo, get_session_or_404
from app.schemas.harness import HintRequest

router = APIRouter(prefix="/api/v1/sessions/{session_id}", tags=["coach"])


@router.post("/coach/hint")
async def request_socratic_hint(
    session_id: str,
    payload: HintRequest,
    request: Request,
) -> dict[str, object]:
    session = await get_session_or_404(session_id, request)
    gt = await get_repo(request).get_ground_truth(session_id)
    if gt is None:
        raise HTTPException(status_code=404, detail="Ground truth not available")

    coach = SocraticCoachAgent(get_app_settings(request))
    try:
        hint = await coach.generate_hint(
            session=session,
            ground_truth=gt,
            level=payload.level,
            question=payload.question,
        )
    except EvalModeForbiddenError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return hint.model_dump(mode="json")


@router.get("/coach/observer-log")
async def get_live_observer_log(
    session_id: str,
    request: Request,
    since_seq: int = Query(default=0, ge=0),
) -> dict[str, object]:
    session = await get_session_or_404(session_id, request)
    if session.mode == "EVAL_MODE":
        raise HTTPException(status_code=403, detail="Live observer log disabled in EVAL_MODE")

    events = await get_repo(request).list_events(session_id, since_seq=since_seq)
    all_events = events if since_seq == 0 else await get_repo(request).list_events(session_id)
    exec_obs = ExecutionObserverAgent().analyze(all_events)
    ai_obs = AiCollaborationObserverAgent().analyze(all_events)

    return {
        "events": [e.model_dump(mode="json") for e in events],
        "observer_feedback": exec_obs.observed_feedback + ai_obs.observed_feedback,
        "execution_summary": exec_obs.model_dump(mode="json"),
        "ai_collab_summary": ai_obs.model_dump(mode="json"),
    }


@router.get("/ground-truth")
async def get_ground_truth_walkthrough(session_id: str, request: Request) -> dict[str, object]:
    session = await get_session_or_404(session_id, request)
    if session.mode == "EVAL_MODE":
        raise HTTPException(status_code=403, detail="Ground truth is locked in EVAL_MODE")
    if session.status != "COMPLETED":
        raise HTTPException(
            status_code=409,
            detail="Ground truth unlocks in PREP_MODE after session submission.",
        )
    gt = await get_repo(request).get_ground_truth(session_id)
    if gt is None:
        raise HTTPException(status_code=404, detail="Ground truth not found")
    return gt.model_dump(mode="json")
