"""Verdict and Auditable Hiring Scorecard endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.api.deps import get_repo, get_session_or_404

router = APIRouter(prefix="/api/v1/sessions/{session_id}", tags=["evaluation"])


@router.get("/verdict")
async def get_session_verdict(session_id: str, request: Request) -> dict[str, object]:
    await get_session_or_404(session_id, request)
    verdict = await get_repo(request).get_verdict(session_id)
    if verdict is None:
        raise HTTPException(status_code=404, detail="Verdict not yet generated; submit session first")
    return verdict.model_dump(mode="json")


@router.get("/scorecard")
async def get_hiring_scorecard(session_id: str, request: Request) -> dict[str, object]:
    """Return an auditable Hiring Scorecard JSON payload for recruiters & hiring managers."""
    session = await get_session_or_404(session_id, request)
    verdict = await get_repo(request).get_verdict(session_id)
    if verdict is None:
        raise HTTPException(status_code=404, detail="Scorecard not yet available")

    return {
        "scorecard_version": "1.0",
        "session_id": session.session_id,
        "candidate_id": session.candidate_id,
        "role_track": session.role_track,
        "mode": session.mode,
        "overall_score": verdict.overall_score,
        "passed": verdict.passed,
        "recommendation": verdict.recommendation,
        "ai_collaboration_profile": verdict.ai_collaboration_profile,
        "hidden_suite_results": [r.model_dump(mode="json") for r in verdict.hidden_suite_results],
        "judge_deliberations": [d.model_dump(mode="json") for d in verdict.deliberations],
        "synthesizer_summary": verdict.synthesizer_summary,
        "synthesizer_reasoning_trace": verdict.synthesizer_reasoning_trace,
        "evaluated_at": verdict.evaluated_at.isoformat(),
    }
