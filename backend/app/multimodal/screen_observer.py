"""Plane A Continuous Screen & Integrity Observer Agent (`observer_screen`)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import threading
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

from app.adk.adk_bridge import sync_google_api_key_env
from app.config import Settings
from app.logging_utils import get_logger
from app.multimodal.schemas import (
    InvalidIdentifierError,
    InvalidMediaError,
    PayloadTooLargeError,
    ScreenFocusState,
    ScreenFrameObservation,
    ScreenObservationSource,
    ScreenObservationSummary,
    validate_safe_id,
)
from app.schemas.agent_config import (
    MODEL_TIER_BALANCED,
    MODEL_TIER_LITE,
    PlatformAgentConfig,
)
from app.schemas.common import utc_now

logger = get_logger("multimodal.screen_observer", plane="PLANE_A")

MAX_SCREEN_FRAME_BYTES = 2 * 1024 * 1024  # 2 MB

ALLOWED_IMAGE_MIME_TO_EXT: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}

EXT_TO_IMAGE_MIME: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}

_ALL_FOCUS_STATES: tuple[ScreenFocusState, ...] = (
    "ON_TASK",
    "DOCUMENTATION",
    "OFF_TASK",
    "EXTERNAL_AI_DETECTED",
    "IDLE",
)

_WRITE_LOCK = threading.Lock()


class _GeminiScreenAnalysis(BaseModel):
    """Structured JSON contract expected from Gemini Multimodal Vision."""

    focus_state: ScreenFocusState = "ON_TASK"
    activity_summary: str = Field(min_length=1, max_length=600)
    workspace_comprehension_signal: str = Field(default="", max_length=400)
    integrity_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


def _has_genai_sdk() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


def _normalize_mime_type(raw_mime: str | None) -> str:
    if not raw_mime:
        return ""
    return raw_mime.split(";", 1)[0].strip().lower()


def _screen_observations_dir(settings: Settings, session_id: str) -> Path:
    safe_session_id = validate_safe_id(session_id, label="session_id")
    plane_a_root = settings.plane_a_root.resolve()
    session_dir = settings.control_session_dir(safe_session_id)
    if not session_dir.is_relative_to(plane_a_root):
        raise InvalidIdentifierError("session_id escapes Plane A boundary")
    target = (session_dir / "screen_observations").resolve()
    if not target.is_relative_to(plane_a_root):
        raise InvalidIdentifierError("screen_observations path escapes Plane A boundary")
    return target


def _observations_json_path(settings: Settings, session_id: str) -> Path:
    return _screen_observations_dir(settings, session_id) / "observations.json"


def _frames_dir(settings: Settings, session_id: str) -> Path:
    return _screen_observations_dir(settings, session_id) / "frames"


def _parse_json_payload(raw_text: str) -> dict[str, Any] | None:
    cleaned = raw_text.strip()
    if not cleaned:
        return None
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    candidate = fence_match.group(1) if fence_match else cleaned
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _build_system_instruction(agent_config: PlatformAgentConfig | None) -> str:
    default_instructions = (
        "You are the Plane A Screen & Integrity Observer Agent for CodeFlight. "
        "Observe the candidate's consented screen keyframe neutrally and factually. "
        "Classify focus_state into one of ON_TASK, DOCUMENTATION, OFF_TASK, "
        "EXTERNAL_AI_DETECTED, or IDLE. Summarize concrete workspace activity and "
        "comprehension signals, and frame any integrity flags neutrally for human "
        "organizer review. Respond ONLY with a valid JSON object."
    )
    base = (
        agent_config.system_instructions.strip()
        if agent_config is not None and agent_config.system_instructions.strip()
        else default_instructions
    )
    if agent_config is not None and agent_config.skill_markdown.strip():
        return f"{base}\n\nSkill Document (SKILL.md):\n{agent_config.skill_markdown.strip()}"
    return base


def _deterministic_analysis(
    *,
    source: ScreenObservationSource,
    active_file: str | None,
    visibility_state: str | None,
    note: str | None,
    frame_size_bytes: int,
) -> tuple[ScreenFocusState, str, str, list[str], float]:
    vis = (visibility_state or "").strip().lower()
    cleaned_file = (active_file or "").strip() or None
    cleaned_note = (note or "").strip()

    if vis == "hidden":
        file_clause = f" while viewing {cleaned_file}" if cleaned_file else ""
        return (
            "OFF_TASK",
            f"Candidate switched away from the assessment workspace tab{file_clause}.",
            "Browser focus exited the active coding workspace; timeline marker recorded for neutral review.",
            ["Browser tab switched away from assessment workspace"],
            0.95,
        )

    if source == "VISIBILITY_EVENT":
        file_clause = f" on {cleaned_file}" if cleaned_file else ""
        return (
            "ON_TASK",
            f"Assessment workspace tab became visible and active{file_clause}.",
            f"Candidate resumed active focus inside the IDE{file_clause}.",
            [],
            0.92,
        )

    if source == "WORKSPACE_SNAPSHOT":
        if cleaned_note and "idle" in cleaned_note.lower():
            return (
                "IDLE",
                f"Workspace snapshot indicated idle state ({cleaned_note}).",
                "No recent editor or terminal interaction reported in snapshot.",
                [],
                0.8,
            )
        file_clause = cleaned_file or "the workspace"
        detail = f" — {cleaned_note}" if cleaned_note else ""
        return (
            "ON_TASK",
            f"Workspace snapshot recorded active editing context on {file_clause}{detail}.",
            f"Candidate is inspecting or editing {file_clause} inside Plane B.",
            [],
            0.82,
        )

    # SCREEN_CAPTURE offline deterministic fallback
    file_clause = cleaned_file or "the assessment workspace"
    kb = max(1, round(frame_size_bytes / 1024))
    summary = (
        f"Captured consented screen keyframe ({kb} KB) while candidate worked on {file_clause}."
    )
    if cleaned_note:
        summary = f"{summary} Context note: {cleaned_note}"
    signal = (
        f"Keyframe archived in Plane A for organizer review (active file: {file_clause})."
    )
    return ("ON_TASK", summary, signal, [], 0.75)


async def _analyze_frame_with_gemini(
    *,
    settings: Settings,
    frame_bytes: bytes,
    mime_type: str,
    active_file: str | None,
    visibility_state: str | None,
    note: str | None,
    agent_config: PlatformAgentConfig | None,
) -> tuple[_GeminiScreenAnalysis, str] | None:
    if agent_config is not None and not agent_config.enabled:
        return None
    api_key = sync_google_api_key_env(settings)
    if not api_key or not _has_genai_sdk():
        return None

    primary_model = (
        agent_config.model.strip()
        if agent_config is not None and agent_config.model.strip()
        else MODEL_TIER_LITE
    )
    system_instruction = _build_system_instruction(agent_config)
    prompt = (
        "Inspect this consented candidate assessment screenshot and emit STRICT JSON matching:\n"
        '{"focus_state": "ON_TASK"|"DOCUMENTATION"|"OFF_TASK"|"EXTERNAL_AI_DETECTED"|"IDLE", '
        '"activity_summary": str, '
        '"workspace_comprehension_signal": str, '
        '"integrity_flags": [str], '
        '"confidence": float}\n\n'
        f"Active IDE File: {active_file or 'unknown'}\n"
        f"Browser Visibility State: {visibility_state or 'visible'}\n"
        f"Client Context Note: {note or 'none'}\n\n"
        "Guidelines:\n"
        "- Keep activity_summary concise (1-2 factual sentences).\n"
        "- Use ON_TASK for coding/testing/debugging inside the IDE or terminal, DOCUMENTATION for "
        "official docs/reference lookup, OFF_TASK for unrelated sites/messaging, EXTERNAL_AI_DETECTED "
        "only when an external AI chat/copilot tool outside the assessment IDE is clearly visible, "
        "and IDLE for an inactive screen.\n"
        "- Frame any integrity_flags neutrally as signals for human organizer review."
    )

    def _invoke() -> tuple[str, str]:
        from google import genai  # type: ignore[import-untyped]
        from google.genai import types  # type: ignore[import-untyped]

        client = genai.Client(api_key=api_key)
        cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            temperature=0.1,
        )
        image_part = types.Part.from_bytes(data=frame_bytes, mime_type=mime_type)
        used_model = primary_model
        try:
            resp = client.models.generate_content(
                model=used_model,
                contents=[image_part, prompt],
                config=cfg,
            )
        except Exception as first_exc:
            if "NOT_FOUND" in str(first_exc) and used_model != MODEL_TIER_BALANCED:
                used_model = MODEL_TIER_BALANCED
                resp = client.models.generate_content(
                    model=used_model,
                    contents=[image_part, prompt],
                    config=cfg,
                )
            else:
                raise
        return (resp.text or "").strip(), used_model

    try:
        raw_text, used_model = await asyncio.to_thread(_invoke)
        parsed_dict = _parse_json_payload(raw_text)
        if parsed_dict is None:
            logger.warning("Gemini screen observer returned non-JSON output; using fallback")
            return None
        validated = _GeminiScreenAnalysis.model_validate(parsed_dict)
        return validated, f"gemini_vision ({used_model})"
    except (ValidationError, ValueError, RuntimeError, OSError, TimeoutError) as exc:
        logger.warning("Gemini screen observer failed (model=%s); using fallback: %s", primary_model, exc)
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Gemini screen observer error (model=%s); using fallback: %s", primary_model, exc)
        return None


def _persist_observation(
    *,
    settings: Settings,
    session_id: str,
    observation: ScreenFrameObservation,
    frame_bytes: bytes | None,
    frame_ext: str | None,
) -> None:
    obs_dir = _screen_observations_dir(settings, session_id)
    frames_dir = _frames_dir(settings, session_id)
    json_path = _observations_json_path(settings, session_id)

    with _WRITE_LOCK:
        obs_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(obs_dir, 0o700)

        if frame_bytes is not None and frame_ext is not None and observation.frame_filename:
            frames_dir.mkdir(parents=True, exist_ok=True)
            target_frame = (frames_dir / observation.frame_filename).resolve()
            if not target_frame.is_relative_to(frames_dir.resolve()):
                raise InvalidIdentifierError("Frame filename escapes Plane A frames directory")
            target_frame.write_bytes(frame_bytes)

        records: list[dict[str, Any]] = []
        if json_path.is_file():
            try:
                loaded = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    records = loaded
            except json.JSONDecodeError:
                records = []

        records.append(observation.model_dump(mode="json"))
        tmp_path = json_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        tmp_path.replace(json_path)


async def observe_screen_event(
    *,
    settings: Settings,
    session_id: str,
    source: ScreenObservationSource = "SCREEN_CAPTURE",
    active_file: str | None = None,
    visibility_state: str | None = None,
    note: str | None = None,
    frame_bytes: bytes | None = None,
    frame_mime_type: str | None = None,
    agent_config: PlatformAgentConfig | None = None,
) -> ScreenFrameObservation:
    """Validate, analyze, and persist a Plane A screen or focus observation."""
    safe_session_id = validate_safe_id(session_id, label="session_id")
    observation_id = f"obs_{uuid4().hex[:12]}"

    clean_mime: str | None = None
    frame_ext: str | None = None
    frame_filename: str | None = None
    has_frame = False

    if frame_bytes is not None:
        if len(frame_bytes) == 0:
            raise InvalidMediaError("Uploaded screen frame is empty")
        if len(frame_bytes) > MAX_SCREEN_FRAME_BYTES:
            raise PayloadTooLargeError(
                f"Screen frame exceeds maximum allowed size of {MAX_SCREEN_FRAME_BYTES // (1024 * 1024)} MB"
            )
        clean_mime = _normalize_mime_type(frame_mime_type)
        if clean_mime not in ALLOWED_IMAGE_MIME_TO_EXT:
            allowed = ", ".join(sorted(ALLOWED_IMAGE_MIME_TO_EXT))
            raise InvalidMediaError(
                f"Unsupported screen frame MIME type '{frame_mime_type or ''}'. Allowed: {allowed}"
            )
        frame_ext = ALLOWED_IMAGE_MIME_TO_EXT[clean_mime]
        frame_filename = f"{observation_id}{frame_ext}"
        has_frame = True

    engine = "deterministic_offline"
    gemini_result: tuple[_GeminiScreenAnalysis, str] | None = None
    if has_frame and source == "SCREEN_CAPTURE" and frame_bytes is not None and clean_mime is not None:
        gemini_result = await _analyze_frame_with_gemini(
            settings=settings,
            frame_bytes=frame_bytes,
            mime_type=clean_mime,
            active_file=active_file,
            visibility_state=visibility_state,
            note=note,
            agent_config=agent_config,
        )

    if gemini_result is not None:
        analysis, engine = gemini_result
        focus_state: ScreenFocusState = analysis.focus_state
        activity_summary = analysis.activity_summary.strip()
        comprehension_signal = analysis.workspace_comprehension_signal.strip()
        integrity_flags = [f.strip() for f in analysis.integrity_flags if f and f.strip()]
        confidence = round(float(analysis.confidence), 3)
        if (visibility_state or "").strip().lower() == "hidden":
            flag = "Browser tab switched away from assessment workspace"
            if flag not in integrity_flags:
                integrity_flags.append(flag)
    else:
        (
            focus_state,
            activity_summary,
            comprehension_signal,
            integrity_flags,
            confidence,
        ) = _deterministic_analysis(
            source=source,
            active_file=active_file,
            visibility_state=visibility_state,
            note=note,
            frame_size_bytes=len(frame_bytes) if frame_bytes else 0,
        )

    observation = ScreenFrameObservation(
        observation_id=observation_id,
        session_id=safe_session_id,
        captured_at=utc_now(),
        source=source,
        active_file=(active_file or "").strip() or None,
        focus_state=focus_state,
        activity_summary=activity_summary,
        workspace_comprehension_signal=comprehension_signal,
        integrity_flags=integrity_flags,
        confidence=confidence,
        has_frame_image=has_frame,
        frame_filename=frame_filename,
        engine=engine,
    )

    await asyncio.to_thread(
        _persist_observation,
        settings=settings,
        session_id=safe_session_id,
        observation=observation,
        frame_bytes=frame_bytes if has_frame else None,
        frame_ext=frame_ext,
    )
    logger.info(
        "Recorded screen observation %s (source=%s, focus=%s, frame=%s)",
        observation.observation_id,
        observation.source,
        observation.focus_state,
        observation.has_frame_image,
        extra={"session_id": safe_session_id},
    )
    return observation


def load_screen_observations(
    settings: Settings,
    session_id: str,
) -> list[ScreenFrameObservation]:
    """Load all persisted Plane A screen observations for a session."""
    json_path = _observations_json_path(settings, session_id)
    if not json_path.is_file():
        return []
    try:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(raw, list):
        return []
    observations: list[ScreenFrameObservation] = []
    for item in raw:
        try:
            observations.append(ScreenFrameObservation.model_validate(item))
        except ValidationError:
            continue
    return observations


def summarize_screen_observations(
    settings: Settings,
    session_id: str,
) -> ScreenObservationSummary:
    """Build an Organizer-facing summary of all screen & tab-focus observations."""
    observations = load_screen_observations(settings, session_id)
    total = len(observations)
    frame_count = sum(1 for o in observations if o.has_frame_image)
    focus_breakdown: dict[str, int] = {state: 0 for state in _ALL_FOCUS_STATES}
    for obs in observations:
        focus_breakdown[obs.focus_state] = focus_breakdown.get(obs.focus_state, 0) + 1

    on_task_count = sum(1 for o in observations if o.focus_state in {"ON_TASK", "DOCUMENTATION"})
    on_task_pct = round((on_task_count / total) * 100.0, 1) if total > 0 else 0.0
    off_task_count = sum(
        1 for o in observations if o.focus_state in {"OFF_TASK", "EXTERNAL_AI_DETECTED"}
    )
    integrity_flag_count = sum(len(o.integrity_flags) for o in observations)

    if total == 0:
        narrative = "No screen observations or tab-visibility events were recorded for this session."
    else:
        narrative = (
            f"Recorded {total} screen observation(s) ({frame_count} visual keyframe(s)) with "
            f"{on_task_pct:.1f}% on-task workspace focus. "
            f"Observed {off_task_count} off-task/external-window transition(s) and "
            f"{integrity_flag_count} neutral review signal(s) for organizer inspection."
        )

    return ScreenObservationSummary(
        total_observations=total,
        frame_count=frame_count,
        on_task_pct=on_task_pct,
        off_task_count=off_task_count,
        integrity_flag_count=integrity_flag_count,
        focus_breakdown=focus_breakdown,
        narrative_summary=narrative,
        observations=observations,
    )


def resolve_screen_frame_path(
    settings: Settings,
    session_id: str,
    observation_id: str,
) -> tuple[Path, str] | None:
    """Safely resolve a Plane A screen frame image path and MIME type, blocking path traversal."""
    safe_session_id = validate_safe_id(session_id, label="session_id")
    safe_obs_id = validate_safe_id(observation_id, label="observation_id")
    frames_root = _frames_dir(settings, safe_session_id).resolve()

    if not frames_root.is_dir():
        return None

    for ext, mime in EXT_TO_IMAGE_MIME.items():
        candidate = (frames_root / f"{safe_obs_id}{ext}").resolve()
        if candidate.is_relative_to(frames_root) and candidate.is_file():
            return candidate, mime
    return None
