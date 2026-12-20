"""Candidate and Organizer REST endpoints for Plane A Multimodal Agents."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from app.api.deps import get_app_settings, get_collector, get_repo, get_session_or_404
from app.multimodal import (
    MAX_SCREEN_FRAME_BYTES,
    MAX_VOICE_AUDIO_BYTES,
    InvalidIdentifierError,
    InvalidMediaError,
    PayloadTooLargeError,
    ScreenObservationSource,
    build_voice_viva_questions,
    evaluate_voice_response,
    load_voice_responses,
    observe_screen_event,
    resolve_screen_frame_path,
    resolve_voice_audio_path,
    summarize_screen_observations,
    summarize_voice_viva,
    validate_safe_id,
)
from app.multimodal.briefing_agent import (
    BriefingTurnRequest,
    handle_briefing_turn,
)
from app.multimodal.schemas import FollowUpLimitReachedError
from app.schemas.agent_config import PlatformAgentConfig

router = APIRouter(tags=["multimodal"])


@router.post("/api/v1/sessions/{session_id}/voice/briefing/turn")
async def voice_briefing_turn(
    session_id: str,
    payload: BriefingTurnRequest,
    request: Request,
) -> dict[str, object]:
    """Low-latency Voice Assessment Host / Proctor turn (strictly zero Ground Truth access)."""
    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session = await get_session_or_404(session_id, request)
    repo = get_repo(request)
    settings = get_app_settings(request)

    # Extract ONLY candidate-visible IncidentTicket (NEVER pass GroundTruthIncident to Briefing Host!)
    gt = await repo.get_ground_truth(session_id)
    candidate_ticket = gt.incident_ticket if gt is not None else None

    result = await handle_briefing_turn(
        session=session,
        ticket=candidate_ticket,
        payload=payload,
        settings=settings,
    )
    return result.model_dump(mode="json")


async def _get_platform_agent_config(
    request: Request,
    agent_id: str,
) -> PlatformAgentConfig | None:
    agents = await get_repo(request).list_agent_configs()
    return next((cfg for cfg in agents if cfg.agent_id == agent_id), None)


@router.post("/api/v1/sessions/{session_id}/screen/observe")
async def record_screen_observation(
    session_id: str,
    request: Request,
    source: Annotated[ScreenObservationSource, Form()] = "SCREEN_CAPTURE",
    active_file: Annotated[str | None, Form()] = None,
    visibility_state: Annotated[str | None, Form()] = None,
    note: Annotated[str | None, Form()] = None,
    frame: Annotated[UploadFile | None, File()] = None,
) -> dict[str, object]:
    """Candidate-safe endpoint to upload a consented screen keyframe or visibility signal."""
    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    collector = get_collector(request)
    agent_cfg = await _get_platform_agent_config(request, "observer_screen")

    frame_bytes: bytes | None = None
    frame_mime: str | None = None
    if frame is not None:
        raw = await frame.read(MAX_SCREEN_FRAME_BYTES + 1)
        if raw or (frame.filename and frame.filename.strip()):
            frame_bytes = raw
            frame_mime = frame.content_type

    try:
        observation = await observe_screen_event(
            settings=settings,
            session_id=session_id,
            source=source,
            active_file=active_file,
            visibility_state=visibility_state,
            note=note,
            frame_bytes=frame_bytes,
            frame_mime_type=frame_mime,
            agent_config=agent_cfg,
        )
    except PayloadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except (InvalidIdentifierError, InvalidMediaError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await collector.record(
        session_id=session_id,
        event_type="SCREEN_OBSERVATION",
        actor="SYSTEM",
        payload={
            "observation_id": observation.observation_id,
            "source": observation.source,
            "focus_state": observation.focus_state,
            "activity_summary": observation.activity_summary,
            "integrity_flags": observation.integrity_flags,
            "active_file": observation.active_file,
            "has_frame_image": observation.has_frame_image,
        },
    )

    # Strictly candidate-safe acknowledgment (NEVER returns integrity_flags or internal analysis)
    return {
        "recorded": True,
        "observation_id": observation.observation_id,
        "captured_at": observation.captured_at.isoformat(),
        "has_frame_image": observation.has_frame_image,
    }


@router.get("/api/v1/sessions/{session_id}/voice/questions")
async def get_candidate_voice_questions(
    session_id: str,
    request: Request,
) -> dict[str, object]:
    """Return candidate-safe Voice Viva oral questions and prior transcripts (no grading scores)."""
    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session = await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    existing = load_voice_responses(settings, session_id)
    answered_indices = {r.question_index for r in existing}
    questions = build_voice_viva_questions(
        session,
        custom_questions=session.voice_viva_questions,
        answered_indices=answered_indices,
        existing_responses=existing,
    )

    return {
        "enabled": session.voice_viva_enabled,
        "voice_viva_depth": session.voice_viva_depth,
        "voice_viva_max_followups": session.voice_viva_max_followups,
        "questions": [q.model_dump(mode="json") for q in questions],
        "responses": [
            {
                "response_id": r.response_id,
                "question_index": r.question_index,
                "question_text": r.question_text,
                "transcript": r.transcript,
                "duration_seconds": r.duration_seconds,
                "has_audio": r.has_audio,
                "ai_follow_up_question": r.ai_follow_up_question,
                "is_follow_up": r.is_follow_up,
                "followup_number": r.followup_number,
                "follow_up_limit_reached": r.follow_up_limit_reached,
                "submitted_at": r.submitted_at.isoformat(),
            }
            for r in existing
        ],
    }


@router.post("/api/v1/sessions/{session_id}/voice/responses")
async def submit_candidate_voice_response(
    session_id: str,
    request: Request,
    question_index: Annotated[int, Form()] = 0,
    question_text: Annotated[str, Form()] = "",
    transcript_hint: Annotated[str, Form()] = "",
    duration_seconds: Annotated[float, Form()] = 0.0,
    is_follow_up: Annotated[bool, Form()] = False,
    audio: Annotated[UploadFile | None, File()] = None,
) -> dict[str, object]:
    """Evaluate a candidate's Voice Viva audio/transcript in Plane A and return candidate-safe output."""
    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session = await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)
    collector = get_collector(request)

    questions = build_voice_viva_questions(
        session,
        custom_questions=session.voice_viva_questions,
    )
    resolved_question_text = question_text.strip()
    if not resolved_question_text and 0 <= question_index < len(questions):
        resolved_question_text = questions[question_index].question

    audio_bytes: bytes | None = None
    audio_mime: str | None = None
    if audio is not None:
        raw = await audio.read(MAX_VOICE_AUDIO_BYTES + 1)
        if raw or (audio.filename and audio.filename.strip()):
            audio_bytes = raw
            audio_mime = audio.content_type

    ground_truth = await repo.get_ground_truth(session_id)
    agent_cfg = await _get_platform_agent_config(request, "voice_interviewer")

    try:
        record = await evaluate_voice_response(
            settings=settings,
            session=session,
            question_index=question_index,
            question_text=resolved_question_text,
            transcript_hint=transcript_hint,
            duration_seconds=duration_seconds,
            audio_bytes=audio_bytes,
            audio_mime_type=audio_mime,
            ground_truth=ground_truth,
            agent_config=agent_cfg,
            is_follow_up=is_follow_up,
        )
    except PayloadTooLargeError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except (InvalidIdentifierError, InvalidMediaError, FollowUpLimitReachedError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await collector.record(
        session_id=session_id,
        event_type="VOICE_RESPONSE",
        actor="CANDIDATE",
        payload={
            "response_id": record.response_id,
            "question_index": record.question_index,
            "question_text": record.question_text,
            "transcript_excerpt": record.transcript[:500],
            "duration_seconds": record.duration_seconds,
            "has_audio": record.has_audio,
            "overall_score": record.scores.overall_score,
            "code_comprehension_score": record.scores.code_comprehension_score,
            "root_cause_clarity_score": record.scores.root_cause_clarity_score,
            "architecture_depth_score": record.scores.architecture_depth_score,
            "communication_clarity_score": record.scores.communication_clarity_score,
        },
    )

    all_records = load_voice_responses(settings, session_id)
    answered_count = len({r.question_index for r in all_records})
    followups_used_for_q = sum(
        1 for r in all_records if r.question_index == question_index and r.is_follow_up
    )
    followups_remaining = max(0, session.voice_viva_max_followups - followups_used_for_q)

    # Strictly candidate-safe response (NEVER leaks private rubric scores or ground truth!)
    return {
        "response_id": record.response_id,
        "question_index": record.question_index,
        "transcript": record.transcript,
        "has_audio": record.has_audio,
        "duration_seconds": record.duration_seconds,
        "ai_follow_up_question": record.ai_follow_up_question,
        "answered_count": answered_count,
        "total_questions": len(questions),
        "is_follow_up": record.is_follow_up,
        "followup_number": record.followup_number,
        "follow_up_limit_reached": record.follow_up_limit_reached,
        "followups_remaining": followups_remaining,
    }


@router.get("/api/v1/organizer/sessions/{session_id}/screen/observations")
async def get_organizer_screen_observations(
    session_id: str,
    request: Request,
) -> dict[str, object]:
    """Organizer-only Plane A summary of all screen keyframes and focus telemetry."""
    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    summary = summarize_screen_observations(settings, session_id)
    return summary.model_dump(mode="json")


@router.get("/api/v1/organizer/sessions/{session_id}/screen/frames/{observation_id:path}")
async def get_organizer_screen_frame(
    session_id: str,
    observation_id: str,
    request: Request,
) -> FileResponse:
    """Organizer-only Plane A endpoint serving an archived screen keyframe image."""
    try:
        validate_safe_id(session_id, label="session_id")
        validate_safe_id(observation_id, label="observation_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await get_session_or_404(session_id, request)
    settings = get_app_settings(request)

    try:
        resolved = resolve_screen_frame_path(settings, session_id, observation_id)
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if resolved is None:
        raise HTTPException(
            status_code=404,
            detail=f"Screen frame for observation '{observation_id}' not found",
        )
    frame_path, media_type = resolved
    return FileResponse(path=frame_path, media_type=media_type)


@router.get("/api/v1/organizer/sessions/{session_id}/voice/summary")
async def get_organizer_voice_summary(
    session_id: str,
    request: Request,
) -> dict[str, object]:
    """Organizer-only Plane A Voice Viva scorecard, transcripts, and evaluation breakdown."""
    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session = await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    questions = build_voice_viva_questions(
        session,
        custom_questions=session.voice_viva_questions,
    )
    summary = summarize_voice_viva(
        settings,
        session_id,
        total_questions=len(questions),
        session=session,
    )
    return summary.model_dump(mode="json")


@router.get("/api/v1/organizer/sessions/{session_id}/voice/{response_id:path}/audio")
async def get_organizer_voice_audio(
    session_id: str,
    response_id: str,
    request: Request,
) -> FileResponse:
    """Organizer-only Plane A endpoint streaming a candidate's archived Voice Viva audio."""
    try:
        validate_safe_id(session_id, label="session_id")
        validate_safe_id(response_id, label="response_id")
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await get_session_or_404(session_id, request)
    settings = get_app_settings(request)

    try:
        resolved = resolve_voice_audio_path(settings, session_id, response_id)
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if resolved is None:
        raise HTTPException(
            status_code=404,
            detail=f"Audio recording for response '{response_id}' not found",
        )
    audio_path, media_type = resolved
    return FileResponse(path=audio_path, media_type=media_type)
