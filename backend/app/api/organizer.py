"""Organizer Portal endpoints: assessments, invite-code joining, submissions, and full trace reports."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import shutil
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response

from app.adk import (
    AiCollaborationObserverAgent,
    ExecutionObserverAgent,
    get_ai_runtime_status,
)
from app.adk.scoring_profiles import build_scoring_guidelines
from app.api.deps import get_app_settings, get_repo, get_session_or_404
from app.api.organizer_workspace import (
    staged_assessment_dir,
    staged_ground_truth_dir,
    staged_repo_dir,
)
from app.chaos import inject_incident
from app.config import Settings
from app.ingestion import (
    GitOperationError,
    IngestionError,
    ValidationError,
    copy_git_repo_safely,
    get_commit_sha,
    ingest_repository,
    initialize_clean_baseline,
    remove_tree_safely,
    validate_github_url,
    validate_local_directory,
    validate_template_ref,
)
from app.languages import list_supported_languages_with_status
from app.multimodal import (
    build_voice_viva_questions,
    summarize_screen_observations,
    summarize_voice_viva,
)
from app.schemas.agent_config import PlatformAgentUpdateRequest
from app.schemas.assessment import (
    AssessmentConfig,
    AssessmentCreateRequest,
    AssessmentRestartRequest,
    AssessmentUpdateRequest,
    CandidateJoinRequest,
    SessionRestartRequest,
)
from app.schemas.common import utc_now
from app.schemas.incident import GroundTruthIncident
from app.schemas.session import (
    SessionConfig,
    dump_session_for_candidate,
    dump_session_for_organizer,
    generate_sandbox_proxy_token,
    is_masked_api_key,
    is_scoped_sandbox_token,
    mask_api_key,
)
from app.telemetry import capture_repo_diff

router = APIRouter(prefix="/api/v1/organizer", tags=["organizer"])


@router.get("/ai-status")
async def organizer_ai_status(request: Request, probe: bool = False) -> dict[str, object]:
    """Secret-safe live AI readiness check for Organizer Gemini Chat & ADK Jury."""
    settings = get_app_settings(request)
    status = get_ai_runtime_status(settings)
    if probe:
        from app.adk.genai_client import probe_live_gemini

        status["live_probe"] = await asyncio.to_thread(
            probe_live_gemini, settings.gemini_api_key, settings.adk_default_model
        )
    return status


@router.get("/models")
async def organizer_available_models(request: Request) -> dict[str, object]:
    """Return live generative Gemini models available on the configured API key."""
    from app.adk.genai_client import list_available_gemini_models

    settings = get_app_settings(request)
    return await asyncio.to_thread(list_available_gemini_models, settings.gemini_api_key)


@router.get("/languages")
async def organizer_supported_languages() -> dict[str, object]:
    """Return all supported evaluation languages and live runtime availability."""
    languages = list_supported_languages_with_status()
    return {
        "total": len(languages),
        "available_count": sum(1 for lang in languages if lang["runtime_available"]),
        "languages": languages,
    }


@router.get("/scoring-guidelines")
async def organizer_scoring_guidelines() -> dict[str, object]:
    """Return level-calibrated scoring presets, role modifiers, anti-inflation rules, and Voice Viva handbook."""
    return build_scoring_guidelines().model_dump(mode="json")


def _dump_assessment_masked(assessment: AssessmentConfig) -> dict[str, object]:
    """Serialize AssessmentConfig for Organizer API responses without leaking raw API keys."""
    data = assessment.model_dump(mode="json")
    data["candidate_api_key"] = mask_api_key(assessment.candidate_api_key)
    return data


@router.post("/assessments", status_code=201)
async def create_assessment(
    payload: AssessmentCreateRequest,
    request: Request,
) -> dict[str, object]:
    """Create a reusable company/university assessment with a shareable candidate invite code."""
    settings = get_app_settings(request)
    try:
        if payload.repo_source_type == "TEMPLATE":
            validate_template_ref(payload.repo_source_ref, settings.templates_root)
        elif payload.repo_source_type == "GITHUB_URL":
            validate_github_url(payload.repo_source_ref)
        elif payload.repo_source_type == "LOCAL_DIR":
            validate_local_directory(payload.repo_source_ref, settings.allowed_local_roots)
        elif payload.repo_source_type in {"EMPTY_PROJECT", "UPLOADED_FOLDER"}:
            pass
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    assessment = AssessmentConfig(**payload.model_dump())
    await get_repo(request).save_assessment(assessment)
    return {"assessment": _dump_assessment_masked(assessment)}


@router.get("/assessments")
async def list_assessments(request: Request, limit: int = 50) -> dict[str, object]:
    """List all organizer assessments enriched with candidate participation metrics."""
    repo = get_repo(request)
    assessments = await repo.list_assessments(limit=limit)
    sessions = await repo.list_sessions(limit=200)

    items: list[dict[str, object]] = []
    for a in assessments:
        linked = [s for s in sessions if s.assessment_id == a.assessment_id]
        completed = [s for s in linked if s.status == "COMPLETED"]
        passed_count = 0
        scores: list[float] = []
        for s in completed:
            v = await repo.get_verdict(s.session_id)
            if v:
                scores.append(v.overall_score)
                if v.passed:
                    passed_count += 1
        items.append(
            {
                **_dump_assessment_masked(a),
                "candidate_count": len(linked),
                "completed_count": len(completed),
                "passed_count": passed_count,
                "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
            }
        )
    return {"assessments": items}


async def _get_assessment_or_404(assessment_id: str, request: Request) -> AssessmentConfig:
    repo = get_repo(request)
    assessments = await repo.list_assessments(limit=500)
    assessment = next((a for a in assessments if a.assessment_id == assessment_id), None)
    if assessment is None:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")
    return assessment


async def _close_session_terminal(request: Request, session_id: str) -> None:
    """Close and deregister any active Plane B terminal for a session before deleting files."""
    terminals = getattr(request.app.state, "terminals", None)
    if terminals is None:
        return
    close_session = getattr(terminals, "close_session", None)
    if callable(close_session):
        result = close_session(session_id)
        if inspect.isawaitable(result):
            await result
        return
    mapping = getattr(terminals, "_terminals", None)
    if isinstance(mapping, dict):
        term = mapping.pop(session_id, None)
        if term is not None:
            await term.close()


@router.patch("/assessments/{assessment_id}")
async def update_assessment_policy(
    assessment_id: str,
    payload: AssessmentUpdateRequest,
    request: Request,
) -> dict[str, object]:
    """Update an assessment's hidden AI Assistant rules, skills, budget, and candidate API key."""
    repo = get_repo(request)
    assessment = await _get_assessment_or_404(assessment_id, request)

    fields_set = payload.model_fields_set
    if "problem_statement_md" in fields_set and payload.problem_statement_md is not None:
        assessment.problem_statement_md = payload.problem_statement_md
    if "assessment_guidelines_md" in fields_set and payload.assessment_guidelines_md is not None:
        assessment.assessment_guidelines_md = payload.assessment_guidelines_md
    if "candidate_chat_instructions" in fields_set and payload.candidate_chat_instructions is not None:
        assessment.candidate_chat_instructions = payload.candidate_chat_instructions
    if "candidate_chat_skill_md" in fields_set and payload.candidate_chat_skill_md is not None:
        assessment.candidate_chat_skill_md = payload.candidate_chat_skill_md
    if "candidate_chat_skills" in fields_set and payload.candidate_chat_skills is not None:
        assessment.candidate_chat_skills = [
            s.strip() for s in payload.candidate_chat_skills if s and s.strip()
        ]
    if "candidate_gemini_model" in fields_set and payload.candidate_gemini_model is not None:
        cleaned_model = payload.candidate_gemini_model.strip()
        if cleaned_model:
            assessment.candidate_gemini_model = cleaned_model
    if "sandbox_gemini_api_enabled" in fields_set and payload.sandbox_gemini_api_enabled is not None:
        assessment.sandbox_gemini_api_enabled = payload.sandbox_gemini_api_enabled
    if "candidate_api_key" in fields_set:
        cleaned_key = (payload.candidate_api_key or "").strip()
        if not is_masked_api_key(cleaned_key):
            assessment.candidate_api_key = cleaned_key or None
    if "ai_prompt_budget" in fields_set:
        assessment.ai_prompt_budget = payload.ai_prompt_budget
    if "ai_harness_enabled" in fields_set and payload.ai_harness_enabled is not None:
        assessment.ai_harness_enabled = payload.ai_harness_enabled
    if "screen_observer_enabled" in fields_set and payload.screen_observer_enabled is not None:
        assessment.screen_observer_enabled = payload.screen_observer_enabled
    if (
        "screen_capture_interval_seconds" in fields_set
        and payload.screen_capture_interval_seconds is not None
    ):
        assessment.screen_capture_interval_seconds = payload.screen_capture_interval_seconds
    if "voice_viva_enabled" in fields_set and payload.voice_viva_enabled is not None:
        assessment.voice_viva_enabled = payload.voice_viva_enabled
    if "voice_viva_questions" in fields_set and payload.voice_viva_questions is not None:
        assessment.voice_viva_questions = [
            q.strip() for q in payload.voice_viva_questions if q and q.strip()
        ]
    if "voice_viva_depth" in fields_set and payload.voice_viva_depth is not None:
        assessment.voice_viva_depth = payload.voice_viva_depth
    if "voice_viva_max_followups" in fields_set and payload.voice_viva_max_followups is not None:
        assessment.voice_viva_max_followups = payload.voice_viva_max_followups
    if "scoring_rubric" in fields_set:
        assessment.scoring_rubric = payload.scoring_rubric

    await repo.save_assessment(assessment)
    return {"assessment": _dump_assessment_masked(assessment)}


@router.post("/assessments/{assessment_id}/stop")
async def stop_assessment(assessment_id: str, request: Request) -> dict[str, object]:
    """Stop an assessment, blocking new candidate joins and expiring all active sessions."""
    repo = get_repo(request)
    assessment = await _get_assessment_or_404(assessment_id, request)
    now = utc_now()

    assessment.status = "STOPPED"
    await repo.save_assessment(assessment)

    sessions = await repo.list_sessions_by_assessment(assessment_id, limit=500)
    stopped_count = 0
    for session in sessions:
        if session.status == "ACTIVE":
            session.status = "EXPIRED"
            session.expires_at = now
            await repo.save_session(session)
            stopped_count += 1

    return {
        "assessment": _dump_assessment_masked(assessment),
        "stopped_sessions": stopped_count,
    }


@router.post("/assessments/{assessment_id}/restart")
async def restart_assessment(
    assessment_id: str,
    payload: AssessmentRestartRequest,
    request: Request,
) -> dict[str, object]:
    """Reactivate an assessment with a new time limit and optionally reopen stopped/active sessions."""
    repo = get_repo(request)
    assessment = await _get_assessment_or_404(assessment_id, request)
    now = utc_now()

    assessment.status = "ACTIVE"
    assessment.time_limit_minutes = payload.time_limit_minutes
    await repo.save_assessment(assessment)

    restarted_count = 0
    if payload.reopen_stopped_sessions:
        sessions = await repo.list_sessions_by_assessment(assessment_id, limit=500)
        new_expiry = now + timedelta(minutes=payload.time_limit_minutes)
        for session in sessions:
            if session.status in {"EXPIRED", "ACTIVE"}:
                session.status = "ACTIVE"
                session.time_limit_minutes = payload.time_limit_minutes
                session.expires_at = new_expiry
                await repo.save_session(session)
                restarted_count += 1

    return {
        "assessment": _dump_assessment_masked(assessment),
        "restarted_sessions": restarted_count,
    }


@router.delete("/assessments/{assessment_id}")
async def delete_assessment(
    assessment_id: str,
    request: Request,
    cascade_sessions: bool = True,
) -> dict[str, object]:
    """Delete an assessment, its Plane A staged artifacts, and optionally linked candidate sessions."""
    repo = get_repo(request)
    settings = get_app_settings(request)

    stage_dir = staged_assessment_dir(settings, assessment_id)
    deleted = await repo.delete_assessment(assessment_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")

    await asyncio.to_thread(remove_tree_safely, stage_dir)

    deleted_sessions = 0
    if cascade_sessions:
        sessions = await repo.list_sessions_by_assessment(assessment_id, limit=500)
        for session in sessions:
            await _close_session_terminal(request, session.session_id)
            if await repo.delete_session(session.session_id):
                deleted_sessions += 1
            await asyncio.to_thread(
                remove_tree_safely, settings.control_session_dir(session.session_id)
            )
            await asyncio.to_thread(
                remove_tree_safely, settings.workspace_session_dir(session.session_id)
            )

    return {
        "deleted": True,
        "assessment_id": assessment_id,
        "deleted_sessions": deleted_sessions,
    }


def _ensure_staged_copy_baseline(workspace_repo: Path) -> str:
    """Return HEAD SHA of a copied staged repository, initializing baseline-clean if absent."""
    head_sha = get_commit_sha(workspace_repo, "HEAD")
    if head_sha:
        return head_sha
    return initialize_clean_baseline(workspace_repo)


def _clone_staged_ground_truth_for_session(
    *,
    session_id: str,
    workspace_repo: Path,
    staged_gt_dir: Path,
    settings: Settings,
) -> tuple[GroundTruthIncident, str, str]:
    """Copy Organizer-approved Plane A ground truth & hidden verification suite into session Plane A."""
    staged_gt_json = staged_gt_dir / "GroundTruthIncident.json"
    staged_gt = GroundTruthIncident.model_validate_json(
        staged_gt_json.read_text(encoding="utf-8")
    )
    session_gt = staged_gt.model_copy(update={"session_id": session_id})

    session_gt_dir = settings.ground_truth_dir(session_id)
    remove_tree_safely(session_gt_dir)
    session_gt_dir.mkdir(parents=True, exist_ok=True)
    (session_gt_dir / "GroundTruthIncident.json").write_text(
        session_gt.model_dump_json(indent=2),
        encoding="utf-8",
    )

    staged_suite = staged_gt_dir / "hidden_verification_suite"
    session_suite = session_gt_dir / "hidden_verification_suite"
    if staged_suite.is_dir():
        shutil.copytree(staged_suite, session_suite, symlinks=False)
    else:
        session_suite.mkdir(parents=True, exist_ok=True)

    if os.name == "posix":
        os.chmod(session_gt_dir, 0o700)

    head_sha = get_commit_sha(workspace_repo, "HEAD") or initialize_clean_baseline(workspace_repo)
    baseline_sha = get_commit_sha(workspace_repo, "HEAD~1") or head_sha
    return session_gt, baseline_sha, head_sha


@router.post("/assessments/{invite_code}/join", status_code=201)
async def join_assessment(
    invite_code: str,
    payload: CandidateJoinRequest,
    request: Request,
) -> dict[str, object]:
    """Provision an isolated EVAL_MODE candidate session from an Organizer invite code."""
    repo = get_repo(request)
    settings = get_app_settings(request)
    assessment = await repo.get_assessment_by_code(invite_code)
    if assessment is None:
        raise HTTPException(status_code=404, detail=f"Invite code '{invite_code}' not found")
    if assessment.status == "STOPPED":
        raise HTTPException(
            status_code=403,
            detail="This assessment has been stopped by the organizer.",
        )

    now = utc_now()
    org_key = (assessment.candidate_api_key or "").strip()
    upstream_key = org_key if (org_key and not is_scoped_sandbox_token(org_key)) else None
    sandbox_token = (
        generate_sandbox_proxy_token() if assessment.sandbox_gemini_api_enabled else None
    )

    session = SessionConfig(
        role_track=assessment.role_track,
        mode="EVAL_MODE",
        repo_source_type=assessment.repo_source_type,
        repo_source_ref=assessment.repo_source_ref,
        difficulty=assessment.difficulty,
        time_limit_minutes=assessment.time_limit_minutes,
        ai_harness_enabled=assessment.ai_harness_enabled,
        sandbox_gemini_api_enabled=assessment.sandbox_gemini_api_enabled,
        ai_prompt_budget=assessment.ai_prompt_budget,
        problem_statement_md=assessment.problem_statement_md,
        assessment_guidelines_md=assessment.assessment_guidelines_md,
        candidate_chat_instructions=assessment.candidate_chat_instructions,
        candidate_chat_skill_md=assessment.candidate_chat_skill_md,
        candidate_chat_skills=list(assessment.candidate_chat_skills),
        candidate_gemini_model=assessment.candidate_gemini_model,
        candidate_api_key=upstream_key,
        candidate_sandbox_token=sandbox_token,
        allow_direct_coding_agent=assessment.allow_direct_coding_agent,
        screen_observer_enabled=assessment.screen_observer_enabled,
        screen_capture_interval_seconds=assessment.screen_capture_interval_seconds,
        voice_viva_enabled=assessment.voice_viva_enabled,
        voice_viva_questions=list(assessment.voice_viva_questions),
        voice_viva_depth=assessment.voice_viva_depth,
        voice_viva_max_followups=assessment.voice_viva_max_followups,
        scoring_rubric=(
            assessment.scoring_rubric.model_copy(deep=True)
            if assessment.scoring_rubric is not None
            else None
        ),
        candidate_id=payload.candidate_email.lower(),
        candidate_name=payload.candidate_name.strip(),
        candidate_email=payload.candidate_email.strip().lower(),
        assessment_id=assessment.assessment_id,
        assessment_title=assessment.title,
        task_type=assessment.task_type,
        status="PROVISIONING",
        started_at=now,
        expires_at=now + timedelta(minutes=assessment.time_limit_minutes),
    )

    try:
        staged_repo = staged_repo_dir(settings, assessment.assessment_id)
        staged_gt = staged_ground_truth_dir(settings, assessment.assessment_id)
        staged_gt_json = staged_gt / "GroundTruthIncident.json"

        if assessment.staged_ready and staged_repo.is_dir():
            workspace_repo = settings.workspace_repo_dir(session.session_id)
            await asyncio.to_thread(copy_git_repo_safely, staged_repo, workspace_repo)

            if assessment.scenario_injected and staged_gt_json.is_file():
                ground_truth, baseline_sha, incident_sha = await asyncio.to_thread(
                    _clone_staged_ground_truth_for_session,
                    session_id=session.session_id,
                    workspace_repo=workspace_repo,
                    staged_gt_dir=staged_gt,
                    settings=settings,
                )
            else:
                baseline_sha = await asyncio.to_thread(
                    _ensure_staged_copy_baseline, workspace_repo
                )
                inject_kwargs: dict[str, object] = {
                    "session_id": session.session_id,
                    "role_track": session.role_track,
                    "workspace_repo_dir": workspace_repo,
                    "settings": settings,
                }
                inject_params = inspect.signature(inject_incident).parameters
                if "task_type" in inject_params:
                    inject_kwargs["task_type"] = assessment.task_type
                if "custom_instructions" in inject_params:
                    inject_kwargs["custom_instructions"] = (
                        assessment.custom_instructions or assessment.problem_statement_md
                    )
                provisioned = await asyncio.to_thread(inject_incident, **inject_kwargs)
                ground_truth = provisioned.ground_truth
                incident_sha = provisioned.incident_commit_sha
        else:
            workspace_repo, baseline_sha = await asyncio.to_thread(
                ingest_repository,
                session_id=session.session_id,
                source_type=session.repo_source_type,
                source_ref=session.repo_source_ref,
                settings=settings,
            )
            inject_kwargs = {
                "session_id": session.session_id,
                "role_track": session.role_track,
                "workspace_repo_dir": workspace_repo,
                "settings": settings,
            }
            inject_params = inspect.signature(inject_incident).parameters
            if "task_type" in inject_params:
                inject_kwargs["task_type"] = assessment.task_type
            if "custom_instructions" in inject_params:
                inject_kwargs["custom_instructions"] = assessment.custom_instructions
            provisioned = await asyncio.to_thread(inject_incident, **inject_kwargs)
            ground_truth = provisioned.ground_truth
            incident_sha = provisioned.incident_commit_sha
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (IngestionError, GitOperationError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    if assessment.custom_instructions:
        note = f"Organizer Note: {assessment.custom_instructions}"
        criteria = ground_truth.incident_ticket.acceptance_criteria
        if not any(assessment.custom_instructions in c for c in criteria):
            criteria.append(note)

    session.baseline_commit_sha = baseline_sha
    session.incident_commit_sha = incident_sha
    session.status = "ACTIVE"
    await repo.save_session(session)
    await repo.save_ground_truth(ground_truth)

    candidate_assessment_view = assessment.model_dump(mode="json")
    candidate_assessment_view["candidate_api_key"] = None
    return {
        "session": dump_session_for_candidate(session),
        "incident_ticket": ground_truth.incident_ticket.model_dump(mode="json"),
        "assessment": candidate_assessment_view,
    }


@router.get("/submissions")
async def list_candidate_submissions(request: Request, limit: int = 100) -> dict[str, object]:
    """Return all candidate sessions with verdict scores & authorship summaries for Organizer review."""
    repo = get_repo(request)
    sessions = await repo.list_sessions(limit=limit)

    rows: list[dict[str, object]] = []
    for s in sessions:
        verdict = await repo.get_verdict(s.session_id)
        events = await repo.list_events(s.session_id)
        exec_obs = ExecutionObserverAgent().analyze(events)
        rows.append(
            {
                "session_id": s.session_id,
                "assessment_id": s.assessment_id,
                "assessment_title": s.assessment_title or f"{s.role_track.upper()} Evaluation",
                "candidate_name": s.candidate_name or s.candidate_id or "Anonymous Candidate",
                "candidate_email": s.candidate_email or s.candidate_id or "—",
                "role_track": s.role_track,
                "task_type": s.task_type,
                "status": s.status,
                "time_limit_minutes": s.time_limit_minutes,
                "expires_at": s.expires_at.isoformat() if s.expires_at else None,
                "created_at": s.created_at.isoformat(),
                "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
                "event_count": len(events),
                "human_authorship_ratio": exec_obs.human_authorship_ratio,
                "overall_score": verdict.overall_score if verdict else None,
                "passed": verdict.passed if verdict else None,
                "recommendation": verdict.recommendation if verdict else None,
                "ai_collaboration_profile": verdict.ai_collaboration_profile if verdict else None,
            }
        )
    return {"submissions": rows}


async def _build_organizer_report(session_id: str, request: Request) -> dict[str, object]:
    """Assemble the complete Organizer governance, jury, diff-review, and trace report."""
    session = await get_session_or_404(session_id, request)
    repo = get_repo(request)
    settings = get_app_settings(request)

    events = await repo.list_events(session_id)
    verdict = await repo.get_verdict(session_id)
    gt = await repo.get_ground_truth(session_id)

    exec_obs = ExecutionObserverAgent().analyze(events)
    ai_obs = AiCollaborationObserverAgent().analyze(events)

    repo_dir = settings.workspace_repo_dir(session_id)
    diff_data: dict[str, object] = {
        "unified_diff": "",
        "files_changed": [],
        "lines_added": 0,
        "lines_removed": 0,
    }
    if repo_dir.is_dir():
        snap = capture_repo_diff(repo_dir, base_ref="HEAD")
        diff_data = {
            "unified_diff": snap.unified_diff,
            "files_changed": snap.files_changed,
            "lines_added": snap.lines_added,
            "lines_removed": snap.lines_removed,
        }

    code_diff_review = (
        verdict.code_diff_review.model_dump(mode="json")
        if verdict and verdict.code_diff_review
        else None
    )
    governance_audit = (
        verdict.governance_audit.model_dump(mode="json")
        if verdict and verdict.governance_audit
        else None
    )
    organizer_chat_policy = {
        "ai_harness_enabled": session.ai_harness_enabled,
        "allow_direct_coding_agent": session.allow_direct_coding_agent,
        "sandbox_gemini_api_enabled": session.sandbox_gemini_api_enabled,
        "candidate_gemini_model": session.candidate_gemini_model,
        "candidate_chat_skills": list(session.candidate_chat_skills),
        "candidate_chat_instructions": session.candidate_chat_instructions,
        "candidate_chat_skill_md": session.candidate_chat_skill_md,
        "ai_prompt_budget": session.ai_prompt_budget,
        "ai_token_budget": session.ai_token_budget,
    }

    screen_summary = summarize_screen_observations(settings, session_id)
    voice_questions = build_voice_viva_questions(
        session,
        custom_questions=session.voice_viva_questions,
    )
    voice_summary = summarize_voice_viva(
        settings,
        session_id,
        total_questions=len(voice_questions),
        session=session,
    )

    return {
        "session": dump_session_for_organizer(session),
        "verdict": verdict.model_dump(mode="json") if verdict else None,
        "code_diff_review": code_diff_review,
        "governance_audit": governance_audit,
        "organizer_chat_policy": organizer_chat_policy,
        "ground_truth": gt.model_dump(mode="json") if gt else None,
        "execution_metrics": exec_obs.model_dump(mode="json"),
        "ai_collab_metrics": ai_obs.model_dump(mode="json"),
        "screen_observations": screen_summary.model_dump(mode="json"),
        "voice_viva": voice_summary.model_dump(mode="json"),
        "final_diff": diff_data,
        "timeline": [e.model_dump(mode="json") for e in events],
    }


@router.get("/agents")
async def list_platform_agents(request: Request) -> dict[str, object]:
    """Return all 10 Organizer-configurable platform agents (defaults merged with saved overrides)."""
    agents = await get_repo(request).list_agent_configs()
    return {"agents": [a.model_dump(mode="json") for a in agents]}


@router.put("/agents/{agent_id}")
async def update_platform_agent(
    agent_id: str,
    payload: PlatformAgentUpdateRequest,
    request: Request,
) -> dict[str, object]:
    """Update and persist an Organizer platform agent configuration."""
    repo = get_repo(request)
    agents = await repo.list_agent_configs()
    current = next((a for a in agents if a.agent_id == agent_id), None)
    if current is None:
        raise HTTPException(status_code=404, detail=f"Platform agent '{agent_id}' not found")

    updates: dict[str, object] = {"updated_at": utc_now()}
    fields_set = payload.model_fields_set
    if "model" in fields_set and payload.model is not None:
        cleaned_model = payload.model.strip()
        if cleaned_model:
            updates["model"] = cleaned_model
    if "system_instructions" in fields_set and payload.system_instructions is not None:
        cleaned_instr = payload.system_instructions.strip()
        if cleaned_instr:
            updates["system_instructions"] = cleaned_instr
    if "skill_markdown" in fields_set and payload.skill_markdown is not None:
        updates["skill_markdown"] = payload.skill_markdown
    if "weight" in fields_set:
        updates["weight"] = payload.weight
    if "enabled" in fields_set and payload.enabled is not None:
        updates["enabled"] = payload.enabled

    updated = current.model_copy(update=updates)
    await repo.save_agent_config(updated)
    return {"agent": updated.model_dump(mode="json")}


@router.post("/agents/reset")
async def reset_platform_agents(request: Request) -> dict[str, object]:
    """Reset all 10 platform agents to their canonical default configurations."""
    defaults = await get_repo(request).reset_agent_configs()
    return {"agents": [a.model_dump(mode="json") for a in defaults]}


@router.post("/sessions/{session_id}/stop")
async def stop_session(session_id: str, request: Request) -> dict[str, object]:
    """Stop an individual candidate session by expiring it immediately."""
    session = await get_session_or_404(session_id, request)
    repo = get_repo(request)
    session.status = "EXPIRED"
    session.expires_at = utc_now()
    await repo.save_session(session)
    return {"session": dump_session_for_organizer(session)}


@router.post("/sessions/{session_id}/restart")
async def restart_session(
    session_id: str,
    payload: SessionRestartRequest,
    request: Request,
) -> dict[str, object]:
    """Restart or extend an individual candidate session with an updated time limit."""
    session = await get_session_or_404(session_id, request)
    repo = get_repo(request)
    session.status = "ACTIVE"
    session.time_limit_minutes = payload.time_limit_minutes
    session.expires_at = utc_now() + timedelta(minutes=payload.time_limit_minutes)
    await repo.save_session(session)
    return {"session": dump_session_for_organizer(session)}


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, request: Request) -> dict[str, object]:
    """Delete a candidate session, its trajectory events, verdict, terminal, and Plane A/B files."""
    repo = get_repo(request)
    settings = get_app_settings(request)

    existing = await repo.get_session(session_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    await _close_session_terminal(request, session_id)
    deleted = await repo.delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found")

    await asyncio.to_thread(remove_tree_safely, settings.control_session_dir(session_id))
    await asyncio.to_thread(remove_tree_safely, settings.workspace_session_dir(session_id))

    return {"deleted": True, "session_id": session_id}


@router.get("/sessions/{session_id}/report")
async def get_organizer_review_report(session_id: str, request: Request) -> dict[str, object]:
    """Complete Organizer evaluation report: Jury verdict, diff review, governance audit, trace & diff."""
    return await _build_organizer_report(session_id, request)


@router.get("/sessions/{session_id}/report/export")
async def export_organizer_governance_report(session_id: str, request: Request) -> Response:
    """Downloadable JSON governance report for hiring committees & university audit records."""
    report = await _build_organizer_report(session_id, request)
    export_payload = {
        "report_schema_version": "1.1",
        "exported_at": utc_now().isoformat(),
        **report,
    }
    filename = f"codeflight-governance-report-{session_id}.json"
    return Response(
        content=json.dumps(export_payload, indent=2, default=str),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
