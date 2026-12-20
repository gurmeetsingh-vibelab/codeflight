"""Plane A Real-Time Gemini Live Audio WebSocket Bridge (`/ws/voice-live/{session_id}`).

Streams low-latency bidirectional native audio between the candidate's floating
CodeFlight Voice Orb and Google's Gemini Live API (`gemini-4-live` -> `gemini-3.8-live`
-> `gemini-3.1-flash-live-preview` -> `gemini-2.5-flash-native-audio-latest`):

- Browser -> Backend: binary WebSocket frames containing 16kHz 16-bit PCM mono mic audio,
  plus lightweight JSON control messages (`audio_stream_end`, `stop`, `text`).
- Backend -> Browser: binary WebSocket frames containing 24kHz 16-bit PCM mono native
  human voice from Gemini, plus JSON lifecycle events (`ready`, `interrupted`,
  `turn_complete`, `focus_tab`, `briefing_done`, `time_warning`, `fallback`).
- Hard Security Invariant: GEMINI_API_KEY stays strictly in Plane A, and the Live
  session NEVER receives GroundTruthIncident, hidden tests, or solution hints.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
import json
import re
import wave
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.adk.adk_bridge import sync_google_api_key_env
from app.logging_utils import get_logger
from app.multimodal import (
    BRIEFING_SOFT_LIMIT_SECONDS,
    InvalidIdentifierError,
    build_live_host_system_instruction,
    build_voice_viva_questions,
    evaluate_voice_response,
    load_voice_responses,
    validate_safe_id,
)
from app.telemetry import capture_repo_diff

logger = get_logger("api.voice_live", plane="PLANE_A")

router = APIRouter(tags=["voice-live"])

LIVE_AUDIO_MODELS: tuple[str, ...] = (
    "gemini-4-live",
    "gemini-3.8-live",
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-latest",
)
LIVE_VOICE_NAME = "Aoede"
LIVE_VIVA_VOICE_NAME = "Kore"
MAX_VIVA_PCM_BYTES = 16000 * 2 * 240  # Up to 4 minutes of 16kHz 16-bit mono PCM per question (~7.68 MB)
_MAX_CACHED_HOST_SESSIONS = 256
_MAX_HOST_MEMORY_TURNS = 12


@dataclass
class _VoiceHostMemory:
    onboarded: bool = False
    turns: list[tuple[str, str]] = field(default_factory=list)


# Per-session Plane A live memory so reopening Voice Host mid-exam resumes seamlessly where left off
_VOICE_HOST_MEMORY: OrderedDict[str, _VoiceHostMemory] = OrderedDict()


def _get_host_memory(session_id: str) -> _VoiceHostMemory:
    mem = _VOICE_HOST_MEMORY.get(session_id)
    if mem is None:
        mem = _VoiceHostMemory()
        _VOICE_HOST_MEMORY[session_id] = mem
        while len(_VOICE_HOST_MEMORY) > _MAX_CACHED_HOST_SESSIONS:
            _VOICE_HOST_MEMORY.popitem(last=False)
    else:
        _VOICE_HOST_MEMORY.move_to_end(session_id)
    return mem


def _append_host_turn(mem: _VoiceHostMemory, role: str, text: str) -> None:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return
    mem.turns.append((role, cleaned[:280]))
    if len(mem.turns) > _MAX_HOST_MEMORY_TURNS:
        del mem.turns[:-_MAX_HOST_MEMORY_TURNS]

_INSTRUCTIONS_MENTION_RE = re.compile(r"\binstructions?\s+tab\b", re.IGNORECASE)
_VIVA_MENTION_RE = re.compile(r"\bvoice\s+viva\s+tab\b", re.IGNORECASE)
_CANDIDATE_DONE_RE = re.compile(
    r"\b(no\s+(?:more\s+)?questions?|all\s+clear|let'?s\s+start\s+coding|start\s+coding|ready\s+to\s+code|i'?m\s+good|nothing\s+else|goodbye|bye)\b",
    re.IGNORECASE,
)
_HOST_CLOSING_RE = re.compile(
    r"\b(good\s+luck|all\s+set|dive\s+(?:right\s+)?in|happy\s+coding|best\s+of\s+luck)\b",
    re.IGNORECASE,
)


def _has_genai() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


async def _send_json_safe(ws: WebSocket, payload: dict[str, Any]) -> None:
    with contextlib.suppress(Exception):
        await ws.send_text(json.dumps(payload))


@router.websocket("/ws/voice-live/{session_id}")
async def voice_live_websocket(websocket: WebSocket, session_id: str) -> None:
    """Real-time full-duplex Gemini Live Audio bridge for the CodeFlight Voice Host."""
    await websocket.accept()

    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        await _send_json_safe(websocket, {"type": "error", "message": str(exc)})
        await websocket.close(code=4400)
        return

    repo = getattr(websocket.app.state, "repository", None)
    settings = getattr(websocket.app.state, "settings", None)
    if repo is None or settings is None:
        await _send_json_safe(websocket, {"type": "fallback", "reason": "service_unavailable"})
        await websocket.close(code=1011)
        return

    # Fetch session + candidate-visible ground-truth ticket concurrently to shave startup latency
    session, gt = await asyncio.gather(
        repo.get_session(session_id),
        repo.get_ground_truth(session_id),
    )
    if session is None:
        await _send_json_safe(websocket, {"type": "error", "message": "Session not found."})
        await websocket.close(code=4404)
        return

    api_key = sync_google_api_key_env(settings)
    if not api_key or not _has_genai():
        await _send_json_safe(websocket, {"type": "fallback", "reason": "live_api_unconfigured"})
        await websocket.close(code=1000)
        return

    host_memory = _get_host_memory(session_id)
    raw_mode = (websocket.query_params.get("mode") or "onboarding").strip().lower()
    if raw_mode in {"checkin", "resume"} or host_memory.onboarded:
        mode: Literal["onboarding", "checkin", "resume"] = "resume"
    else:
        mode = "onboarding"

    # Plane A isolation: pass ONLY candidate-visible IncidentTicket (NEVER GroundTruthIncident)
    candidate_ticket = gt.incident_ticket if gt is not None else None
    system_instruction, opening_trigger = build_live_host_system_instruction(
        session=session,
        ticket=candidate_ticket,
        mode=mode,
        prior_turns=host_memory.turns,
    )

    from google import genai  # type: ignore[import-untyped]
    from google.genai import types  # type: ignore[import-untyped]

    live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=system_instruction,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=LIVE_VOICE_NAME)
            )
        ),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        input_audio_transcription=types.AudioTranscriptionConfig(),
    )

    # Try AI Studio v1beta first; for AQ. keys also allow Vertex AI fallback if needed
    client_attempts: list[tuple[bool, str]] = [(False, "v1beta")]
    if api_key.strip().startswith("AQ."):
        client_attempts.append((True, "v1beta1"))

    connected_ctx = None
    live_session = None
    used_model = ""
    last_err: Exception | None = None

    for use_vertex, api_ver in client_attempts:
        client = genai.Client(
            api_key=api_key,
            vertexai=use_vertex,
            http_options={"api_version": api_ver},
        )
        for model_name in LIVE_AUDIO_MODELS:
            ctx = client.aio.live.connect(model=model_name, config=live_config)
            try:
                live_session = await asyncio.wait_for(ctx.__aenter__(), timeout=8.0)
                connected_ctx = ctx
                used_model = model_name
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                with contextlib.suppress(Exception):
                    await ctx.__aexit__(type(exc), exc, exc.__traceback__)
                logger.warning(
                    "Gemini Live connect failed for model=%s (vertex=%s): %s",
                    model_name,
                    use_vertex,
                    exc,
                )
        if live_session is not None:
            break

    if live_session is None or connected_ctx is None:
        logger.warning(
            "All Gemini Live models unavailable for session=%s; falling back to HTTP voice: %s",
            session_id,
            last_err,
        )
        await _send_json_safe(
            websocket,
            {"type": "fallback", "reason": "live_connect_failed"},
        )
        with contextlib.suppress(Exception):
            await websocket.close(code=1000)
        return

    logger.info(
        "Gemini Live Voice Host connected (session=%s, model=%s, mode=%s)",
        session_id,
        used_model,
        mode,
    )

    stop_event = asyncio.Event()
    candidate_signaled_done = False
    opened_instructions_once = False

    try:
        # Fire opening greeting & browser ready concurrently for lowest time-to-first-audio
        await asyncio.gather(
            _send_json_safe(
                websocket,
                {
                    "type": "ready",
                    "model": used_model,
                    "sample_rate": 24000,
                    "mode": mode,
                },
            ),
            live_session.send_realtime_input(text=opening_trigger),
        )
        host_memory.onboarded = True

        async def _browser_to_gemini() -> None:
            try:
                while not stop_event.is_set():
                    frame = await websocket.receive()
                    msg_type = frame.get("type")
                    if msg_type == "websocket.disconnect":
                        stop_event.set()
                        return

                    raw_bytes = frame.get("bytes")
                    if raw_bytes:
                        await live_session.send_realtime_input(
                            audio=types.Blob(
                                data=raw_bytes,
                                mime_type="audio/pcm;rate=16000",
                            )
                        )
                        continue

                    raw_text = frame.get("text")
                    if raw_text:
                        try:
                            data = json.loads(raw_text)
                        except json.JSONDecodeError:
                            continue
                        kind = str(data.get("type") or "")
                        if kind == "stop":
                            stop_event.set()
                            return
                        if kind == "audio_stream_end":
                            await live_session.send_realtime_input(audio_stream_end=True)
                        elif kind == "text" and isinstance(data.get("text"), str):
                            txt = data["text"].strip()
                            if txt:
                                await live_session.send_realtime_input(text=txt)
            except WebSocketDisconnect:
                stop_event.set()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Browser->Gemini Live stream closed (%s): %s", session_id, exc)
                stop_event.set()

        async def _gemini_to_browser() -> None:
            nonlocal candidate_signaled_done, opened_instructions_once
            try:
                while not stop_event.is_set():
                    turn_out_text_parts: list[str] = []
                    turn_in_text_parts: list[str] = []
                    received_any = False

                    async for response in live_session.receive():
                        if stop_event.is_set():
                            return
                        received_any = True
                        sc = response.server_content
                        if sc is None:
                            continue

                        if sc.interrupted:
                            await _send_json_safe(websocket, {"type": "interrupted"})
                            continue

                        if sc.input_transcription and sc.input_transcription.text:
                            turn_in_text_parts.append(sc.input_transcription.text)
                            joined_in = "".join(turn_in_text_parts)
                            if _CANDIDATE_DONE_RE.search(joined_in):
                                candidate_signaled_done = True

                        if sc.output_transcription and sc.output_transcription.text:
                            turn_out_text_parts.append(sc.output_transcription.text)
                            joined_out = "".join(turn_out_text_parts)
                            if not opened_instructions_once and _INSTRUCTIONS_MENTION_RE.search(
                                joined_out
                            ):
                                opened_instructions_once = True
                                await _send_json_safe(
                                    websocket,
                                    {"type": "focus_tab", "tab": "instructions"},
                                )
                            elif _VIVA_MENTION_RE.search(joined_out):
                                # Gently keep problem/instructions visible; don't force-switch to Viva yet
                                pass

                        if sc.model_turn and sc.model_turn.parts:
                            for part in sc.model_turn.parts:
                                if part.inline_data and part.inline_data.data:
                                    await websocket.send_bytes(part.inline_data.data)

                        if sc.turn_complete:
                            joined_in_final = "".join(turn_in_text_parts).strip()
                            joined_out_final = "".join(turn_out_text_parts).strip()
                            if joined_in_final:
                                _append_host_turn(host_memory, "candidate", joined_in_final)
                            if joined_out_final:
                                _append_host_turn(host_memory, "host", joined_out_final)
                            await _send_json_safe(websocket, {"type": "turn_complete"})
                            if candidate_signaled_done and _HOST_CLOSING_RE.search(
                                joined_out_final
                            ):
                                await _send_json_safe(
                                    websocket,
                                    {"type": "focus_tab", "tab": "problem"},
                                )
                                await _send_json_safe(websocket, {"type": "briefing_done"})
                            break

                    if not received_any:
                        stop_event.set()
                        return
            except WebSocketDisconnect:
                stop_event.set()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Gemini->Browser Live stream closed (%s): %s", session_id, exc)
                stop_event.set()

        async def _briefing_time_guard() -> None:
            """Gentle time-budget guardrail during onboarding so candidates maximize coding time."""
            if mode != "onboarding":
                await stop_event.wait()
                return
            warn_after = max(30, BRIEFING_SOFT_LIMIT_SECONDS - 60)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=warn_after)
                return
            except TimeoutError:
                pass
            if stop_event.is_set():
                return
            await _send_json_safe(websocket, {"type": "time_warning", "remaining_seconds": 60})
            with contextlib.suppress(Exception):
                await live_session.send_realtime_input(
                    text=(
                        "[SYSTEM NOTICE: Only 60 seconds remain in the onboarding briefing budget. "
                        "Give a natural, very brief 1-sentence heads-up that briefing time is almost up "
                        "and ask if they have one last quick doubt before diving into coding.]"
                    )
                )

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=60)
                return
            except TimeoutError:
                pass
            if stop_event.is_set():
                return
            nonlocal candidate_signaled_done
            candidate_signaled_done = True
            with contextlib.suppress(Exception):
                await live_session.send_realtime_input(
                    text=(
                        "[SYSTEM NOTICE: Onboarding briefing time is up. Briefly wish the candidate "
                        "good luck in one warm sentence so they can start coding now.]"
                    )
                )
            await asyncio.sleep(6)
            await _send_json_safe(websocket, {"type": "briefing_done"})
            stop_event.set()

        tasks = [
            asyncio.create_task(_browser_to_gemini()),
            asyncio.create_task(_gemini_to_browser()),
            asyncio.create_task(_briefing_time_guard()),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop_event.set()
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        with contextlib.suppress(Exception):
            await connected_ctx.__aexit__(None, None, None)
        with contextlib.suppress(Exception):
            await websocket.close()
        logger.info("Gemini Live Voice Host disconnected (session=%s)", session_id)


def _pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw 16kHz signed 16-bit mono PCM bytes in a standard RIFF WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _safe_candidate_diff_brief(workspace_path: Path) -> str:
    """Collect a compact summary of files the candidate modified (never fails)."""
    try:
        if not workspace_path.exists():
            return ""
        diff = capture_repo_diff(workspace_path)
        files = diff.files_changed[:8]
        if not files:
            return ""
        excerpt = (diff.unified_diff or "").strip()[:1200]
        parts = [f"Candidate Modified Files: {', '.join(files)}"]
        if excerpt:
            parts.append(f"Recent Diff Excerpt:\n{excerpt}")
        return "\n".join(parts)
    except Exception:  # noqa: BLE001
        return ""


def build_live_viva_system_instruction(
    *,
    session: Any,
    questions: list[Any],
    answered_indices: set[int],
    diff_brief: str = "",
    organizer_custom_instructions: str = "",
) -> tuple[str, str]:
    """Build Plane A system instruction & opening trigger for the Real-Time Live Viva Interviewer."""
    raw_name = (getattr(session, "candidate_name", None) or "").strip()
    name = raw_name.split()[0][:30] if raw_name else "there"
    title = (
        getattr(session, "assessment_title", None)
        or f"{str(getattr(session, 'role_track', 'sde')).upper()} Engineering Assessment"
    ).strip()
    max_followups = int(getattr(session, "voice_viva_max_followups", 1) or 0)
    depth = str(getattr(session, "voice_viva_depth", "STANDARD") or "STANDARD")

    q_lines = []
    for q in questions:
        status_tag = " [ALREADY ANSWERED]" if q.index in answered_indices else ""
        q_lines.append(f"- Question {q.index + 1} (question_index={q.index}, category={q.category}){status_tag}: {q.question}")

    first_unanswered = next((q.index for q in questions if q.index not in answered_indices), 0)
    remaining_count = sum(1 for q in questions if q.index not in answered_indices)

    followup_rule = (
        "Do NOT ask follow-up questions; after each answer, acknowledge warmly and move cleanly to the next question once confirmed."
        if max_followups <= 0
        else (
            f"You may ask AT MOST {max_followups} concise, insightful follow-up question per main question "
            "to probe their code understanding, root cause reasoning, or trade-offs, then confirm readiness to move to the next question."
        )
    )

    extra_block = (
        f"\nORGANIZER INTERVIEWER GUIDANCE:\n{organizer_custom_instructions.strip()[:800]}\n"
        if organizer_custom_instructions.strip()
        else ""
    )
    diff_block = f"\nCANDIDATE WORKSPACE SNAPSHOT (use for grounded follow-ups):\n{diff_brief}\n" if diff_brief else ""

    system_instruction = (
        "You are the live CodeFlight Technical Viva Interviewer — a warm, sharp, human senior engineer conducting an oral code-explanation Viva.\n"
        "VOICE & CONVERSATION STYLE:\n"
        "- Speak naturally, clearly, and completely — NEVER cut off a question halfway.\n"
        "- Listen patiently while the candidate explains their reasoning; if they interrupt you, yield immediately.\n"
        "- NEVER reveal ground-truth answers, private scores, or whether they passed/failed. Keep feedback neutral and encouraging ('Thanks for explaining that', 'Got it, makes sense').\n\n"
        "REQUIRED LIVE INTERVIEW WORKFLOW (FOLLOW STRICTLY):\n"
        f"1. LOBBY GREETING FIRST: Warmly greet {name}, introduce yourself as their Technical Viva Interviewer for {title}, "
        f"mention we have {len(questions)} short questions ({remaining_count} remaining) shown in writing and spoken aloud, "
        "and ask: 'Are you ready to start the Viva now?' STOP and wait for their confirmation.\n"
        "2. IF THEY NEED A MOMENT: Respond warmly ('No problem at all, take your time and let me know when you're ready!') and wait.\n"
        "3. ASKING EACH QUESTION (CRITICAL TOOL RULE):\n"
        f"   - Start with question_index={first_unanswered} once they confirm ready, then go in order through all unanswered questions.\n"
        "   - ALWAYS call the tool `set_active_question(question_index=<index>)` BEFORE speaking a question so the matching written question highlights on screen and the previous answer is saved & graded!\n"
        "   - Speak the full question clearly in natural human voice.\n"
        f"   - After the candidate finishes explaining, acknowledge warmly. {followup_rule}\n"
        "   - Before advancing to the next question, briefly confirm ('Ready for Question 2?') or advance smoothly once they confirm.\n"
        "4. COMPLETION: Once all questions are answered, call `finish_viva()` and deliver a warm closing thanking them and reminding them to click 'Submit Assessment' at the top right when ready.\n\n"
        f"VIVA DEPTH: {depth} | MAX FOLLOW-UPS PER QUESTION: {max_followups}\n"
        "VIVA QUESTIONS:\n"
        + "\n".join(q_lines)
        + extra_block
        + diff_block
    )

    if answered_indices and remaining_count > 0:
        opening_trigger = (
            f"The candidate ({name}) just returned to the Voice Viva tab with {remaining_count} unanswered "
            f"questions remaining (next is Question {first_unanswered + 1}). Greet them warmly in 2 short sentences "
            "and ask if they are ready to continue."
        )
    elif remaining_count == 0:
        opening_trigger = (
            f"The candidate ({name}) has already answered all {len(questions)} Viva questions. "
            "Greet them warmly, let them know all questions are recorded, and ask if they want to revisit any question or wrap up."
        )
    else:
        opening_trigger = (
            f"The candidate ({name}) just opened the Voice Viva section. "
            "Greet them warmly in 2 concise sentences and ask if they are ready to start the oral Viva."
        )

    return system_instruction, opening_trigger


@router.websocket("/ws/voice-viva-live/{session_id}")
async def voice_viva_live_websocket(websocket: WebSocket, session_id: str) -> None:
    """Real-time Gemini Live Technical Viva Interviewer with automatic WAV + transcript grading."""
    await websocket.accept()

    try:
        validate_safe_id(session_id, label="session_id")
    except InvalidIdentifierError as exc:
        await _send_json_safe(websocket, {"type": "error", "message": str(exc)})
        await websocket.close(code=4400)
        return

    repo = getattr(websocket.app.state, "repository", None)
    settings = getattr(websocket.app.state, "settings", None)
    collector = getattr(websocket.app.state, "telemetry", None)
    if repo is None or settings is None:
        await _send_json_safe(websocket, {"type": "fallback", "reason": "service_unavailable"})
        await websocket.close(code=1011)
        return

    session = await repo.get_session(session_id)
    if session is None:
        await _send_json_safe(websocket, {"type": "error", "message": "Session not found."})
        await websocket.close(code=4404)
        return

    questions = build_voice_viva_questions(
        session,
        custom_questions=session.voice_viva_questions,
    )
    if not session.voice_viva_enabled or not questions:
        await _send_json_safe(websocket, {"type": "fallback", "reason": "viva_disabled"})
        await websocket.close(code=1000)
        return

    api_key = sync_google_api_key_env(settings)
    if not api_key or not _has_genai():
        await _send_json_safe(websocket, {"type": "fallback", "reason": "live_api_unconfigured"})
        await websocket.close(code=1000)
        return

    existing_responses = load_voice_responses(settings, session_id)
    answered_indices: set[int] = {r.question_index for r in existing_responses}
    ground_truth = await repo.get_ground_truth(session_id)
    agents = await repo.list_agent_configs()
    agent_cfg = next((a for a in agents if a.agent_id == "voice_interviewer"), None)

    workspace_path = settings.plane_b_root / session_id / "repo"
    diff_brief = await asyncio.to_thread(_safe_candidate_diff_brief, workspace_path)

    system_instruction, opening_trigger = build_live_viva_system_instruction(
        session=session,
        questions=questions,
        answered_indices=answered_indices,
        diff_brief=diff_brief,
        organizer_custom_instructions=agent_cfg.system_instructions if agent_cfg else "",
    )

    from google import genai  # type: ignore[import-untyped]
    from google.genai import types  # type: ignore[import-untyped]

    viva_tools = [
        types.Tool(
            function_declarations=[
                types.FunctionDeclaration(
                    name="set_active_question",
                    description=(
                        "Highlight the Viva question on the candidate's screen right before asking it, "
                        "and save/evaluate the candidate's spoken answer to the previous question."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "question_index": types.Schema(
                                type=types.Type.INTEGER,
                                description="Zero-based index of the Viva question to present now.",
                            )
                        },
                        required=["question_index"],
                    ),
                ),
                types.FunctionDeclaration(
                    name="finish_viva",
                    description=(
                        "Save the final Viva question response and mark the oral Viva interview complete "
                        "after all questions have been answered."
                    ),
                    parameters=types.Schema(
                        type=types.Type.OBJECT,
                        properties={},
                    ),
                ),
            ]
        )
    ]

    live_config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=system_instruction,
        tools=viva_tools,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=LIVE_VIVA_VOICE_NAME)
            )
        ),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        input_audio_transcription=types.AudioTranscriptionConfig(),
    )

    client_attempts: list[tuple[bool, str]] = [(False, "v1beta")]
    if api_key.strip().startswith("AQ."):
        client_attempts.append((True, "v1beta1"))

    connected_ctx = None
    live_session = None
    used_model = ""
    last_err: Exception | None = None

    for use_vertex, api_ver in client_attempts:
        client = genai.Client(
            api_key=api_key,
            vertexai=use_vertex,
            http_options={"api_version": api_ver},
        )
        for model_name in LIVE_AUDIO_MODELS:
            ctx = client.aio.live.connect(model=model_name, config=live_config)
            try:
                live_session = await asyncio.wait_for(ctx.__aenter__(), timeout=8.0)
                connected_ctx = ctx
                used_model = model_name
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                with contextlib.suppress(Exception):
                    await ctx.__aexit__(type(exc), exc, exc.__traceback__)
                logger.warning(
                    "Gemini Live Viva connect failed for model=%s (vertex=%s): %s",
                    model_name,
                    use_vertex,
                    exc,
                )
        if live_session is not None:
            break

    if live_session is None or connected_ctx is None:
        logger.warning(
            "All Gemini Live models unavailable for Viva session=%s; falling back: %s",
            session_id,
            last_err,
        )
        await _send_json_safe(websocket, {"type": "fallback", "reason": "live_connect_failed"})
        with contextlib.suppress(Exception):
            await websocket.close(code=1000)
        return

    logger.info(
        "Gemini Live Viva Interviewer connected (session=%s, model=%s, questions=%d)",
        session_id,
        used_model,
        len(questions),
    )

    stop_event = asyncio.Event()
    active_q_index: int | None = None
    q_pcm_buffer = bytearray()
    q_input_transcript_parts: list[str] = []
    q_started_speaking_bytes = 0
    persist_tasks: set[asyncio.Task[Any]] = set()
    persist_lock = asyncio.Lock()

    async def _persist_question_answer(
        *,
        q_idx: int,
        pcm_snapshot: bytes,
        transcript_snapshot: str,
    ) -> None:
        """Persist candidate's live spoken audio (.wav) + transcript and grade in Plane A."""
        clean_transcript = re.sub(r"\s+", " ", transcript_snapshot).strip()
        duration_sec = round(len(pcm_snapshot) / (16000.0 * 2.0), 1)
        # Skip empty/silent buffers (e.g. candidate jumped immediately without speaking yet)
        if not clean_transcript and duration_sec < 1.5:
            return

        q_obj = next((q for q in questions if q.index == q_idx), None)
        if q_obj is None:
            return

        wav_bytes = _pcm16_to_wav_bytes(pcm_snapshot) if len(pcm_snapshot) >= 3200 else None
        is_followup = q_idx in answered_indices

        async with persist_lock:
            try:
                record = await evaluate_voice_response(
                    settings=settings,
                    session=session,
                    question_index=q_idx,
                    question_text=q_obj.question,
                    transcript_hint=clean_transcript,
                    duration_seconds=max(1.0, duration_sec),
                    audio_bytes=wav_bytes,
                    audio_mime_type="audio/wav" if wav_bytes else None,
                    ground_truth=ground_truth,
                    agent_config=agent_cfg,
                    is_follow_up=is_followup,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Live Viva evaluation failed for session=%s q=%d: %s",
                    session_id,
                    q_idx,
                    exc,
                )
                return

            answered_indices.add(q_idx)

            if collector is not None:
                with contextlib.suppress(Exception):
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

            await _send_json_safe(
                websocket,
                {
                    "type": "response_saved",
                    "question_index": record.question_index,
                    "answered_count": len(answered_indices),
                    "total_questions": len(questions),
                    "item": {
                        "response_id": record.response_id,
                        "question_index": record.question_index,
                        "question_text": record.question_text,
                        "transcript": record.transcript,
                        "duration_seconds": record.duration_seconds,
                        "has_audio": record.has_audio,
                        "ai_follow_up_question": record.ai_follow_up_question,
                        "is_follow_up": record.is_follow_up,
                        "followup_number": record.followup_number,
                        "follow_up_limit_reached": record.follow_up_limit_reached,
                        "submitted_at": record.submitted_at.isoformat(),
                    },
                },
            )

    def _schedule_flush_current_question() -> asyncio.Task[Any] | None:
        nonlocal q_pcm_buffer, q_input_transcript_parts, q_started_speaking_bytes
        if active_q_index is None:
            return None
        pcm_snap = bytes(q_pcm_buffer)
        txt_snap = "".join(q_input_transcript_parts)
        q_idx_snap = active_q_index
        q_pcm_buffer = bytearray()
        q_input_transcript_parts = []
        q_started_speaking_bytes = 0

        if not txt_snap.strip() and len(pcm_snap) < 16000 * 2 * 2:
            return None

        task = asyncio.create_task(
            _persist_question_answer(
                q_idx=q_idx_snap,
                pcm_snapshot=pcm_snap,
                transcript_snapshot=txt_snap,
            )
        )
        persist_tasks.add(task)
        task.add_done_callback(persist_tasks.discard)
        return task

    try:
        await _send_json_safe(
            websocket,
            {
                "type": "ready",
                "model": used_model,
                "sample_rate": 24000,
                "answered_count": len(answered_indices),
                "total_questions": len(questions),
            },
        )

        # Immediately trigger warm human Interviewer greeting
        await live_session.send_realtime_input(text=opening_trigger)

        async def _browser_to_gemini() -> None:
            nonlocal active_q_index, q_pcm_buffer, q_input_transcript_parts, q_started_speaking_bytes
            try:
                while not stop_event.is_set():
                    frame = await websocket.receive()
                    if frame.get("type") == "websocket.disconnect":
                        stop_event.set()
                        return

                    raw_bytes = frame.get("bytes")
                    if raw_bytes:
                        # Record candidate PCM only once a Viva question is active (not lobby chatter)
                        if active_q_index is not None and len(q_pcm_buffer) < MAX_VIVA_PCM_BYTES:
                            remaining_cap = MAX_VIVA_PCM_BYTES - len(q_pcm_buffer)
                            q_pcm_buffer.extend(raw_bytes[:remaining_cap])
                            q_started_speaking_bytes += len(raw_bytes)
                        await live_session.send_realtime_input(
                            audio=types.Blob(data=raw_bytes, mime_type="audio/pcm;rate=16000")
                        )
                        continue

                    raw_text = frame.get("text")
                    if raw_text:
                        try:
                            data = json.loads(raw_text)
                        except json.JSONDecodeError:
                            continue
                        kind = str(data.get("type") or "")
                        if kind == "stop":
                            stop_event.set()
                            return
                        if kind == "jump_question":
                            raw_idx = data.get("question_index")
                            if isinstance(raw_idx, int) and 0 <= raw_idx < len(questions):
                                _schedule_flush_current_question()
                                active_q_index = raw_idx
                                q_pcm_buffer = bytearray()
                                q_input_transcript_parts = []
                                q_started_speaking_bytes = 0
                                await _send_json_safe(
                                    websocket,
                                    {"type": "active_question", "question_index": raw_idx},
                                )
                                target_q = questions[raw_idx]
                                await live_session.send_realtime_input(
                                    text=(
                                        f"[SYSTEM: The candidate selected Question {raw_idx + 1} directly. "
                                        f"Ask Question {raw_idx + 1} cleanly and completely now: {target_q.question}]"
                                    )
                                )
                        elif kind == "finish_now":
                            t = _schedule_flush_current_question()
                            if t is not None:
                                await t
                            await _send_json_safe(
                                websocket,
                                {
                                    "type": "viva_complete",
                                    "answered_count": len(answered_indices),
                                    "total_questions": len(questions),
                                },
                            )
                            stop_event.set()
                            return
            except WebSocketDisconnect:
                stop_event.set()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Viva Browser->Gemini closed (%s): %s", session_id, exc)
                stop_event.set()

        async def _gemini_to_browser() -> None:
            nonlocal active_q_index, q_pcm_buffer, q_input_transcript_parts, q_started_speaking_bytes
            try:
                while not stop_event.is_set():
                    received_any = False
                    async for response in live_session.receive():
                        if stop_event.is_set():
                            return
                        received_any = True

                        # Handle structured Interviewer tool calls (highlight active question & save previous answer!)
                        if response.tool_call and response.tool_call.function_calls:
                            func_responses = []
                            for fc in response.tool_call.function_calls:
                                fc_name = fc.name or ""
                                fc_args = fc.args or {}
                                if fc_name == "set_active_question":
                                    raw_idx = fc_args.get("question_index", 0)
                                    try:
                                        next_idx = int(raw_idx)
                                    except (TypeError, ValueError):
                                        next_idx = 0
                                    next_idx = max(0, min(len(questions) - 1, next_idx))

                                    if active_q_index is not None and active_q_index != next_idx:
                                        _schedule_flush_current_question()
                                    active_q_index = next_idx
                                    q_pcm_buffer = bytearray()
                                    q_input_transcript_parts = []
                                    q_started_speaking_bytes = 0

                                    await _send_json_safe(
                                        websocket,
                                        {"type": "active_question", "question_index": next_idx},
                                    )
                                    func_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc_name,
                                            response={
                                                "ok": True,
                                                "active_question_index": next_idx,
                                                "question_text": questions[next_idx].question,
                                            },
                                        )
                                    )
                                elif fc_name == "finish_viva":
                                    _schedule_flush_current_question()
                                    active_q_index = None
                                    await _send_json_safe(
                                        websocket,
                                        {
                                            "type": "viva_complete",
                                            "answered_count": len(answered_indices),
                                            "total_questions": len(questions),
                                        },
                                    )
                                    func_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc_name,
                                            response={"ok": True, "status": "completed"},
                                        )
                                    )
                                else:
                                    func_responses.append(
                                        types.FunctionResponse(
                                            id=fc.id,
                                            name=fc_name,
                                            response={"ok": False, "error": "unknown_tool"},
                                        )
                                    )

                            if func_responses:
                                await live_session.send_tool_response(
                                    function_responses=func_responses
                                )
                            continue

                        sc = response.server_content
                        if sc is None:
                            continue

                        if sc.interrupted:
                            await _send_json_safe(websocket, {"type": "interrupted"})
                            continue

                        if sc.input_transcription and sc.input_transcription.text:
                            if active_q_index is not None:
                                q_input_transcript_parts.append(sc.input_transcription.text)
                            await _send_json_safe(
                                websocket,
                                {
                                    "type": "candidate_transcript",
                                    "text": sc.input_transcription.text,
                                },
                            )

                        if sc.model_turn and sc.model_turn.parts:
                            for part in sc.model_turn.parts:
                                if part.inline_data and part.inline_data.data:
                                    await websocket.send_bytes(part.inline_data.data)

                        if sc.turn_complete:
                            await _send_json_safe(websocket, {"type": "turn_complete"})
                            break

                    if not received_any:
                        stop_event.set()
                        return
            except WebSocketDisconnect:
                stop_event.set()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("Viva Gemini->Browser closed (%s): %s", session_id, exc)
                stop_event.set()

        tasks = [
            asyncio.create_task(_browser_to_gemini()),
            asyncio.create_task(_gemini_to_browser()),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop_event.set()
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

            # Always flush & await any unsaved spoken answer on disconnect so zero work is lost
            final_task = _schedule_flush_current_question()
            if final_task is not None:
                persist_tasks.add(final_task)
            if persist_tasks:
                await asyncio.gather(*list(persist_tasks), return_exceptions=True)
    finally:
        with contextlib.suppress(Exception):
            await connected_ctx.__aexit__(None, None, None)
        with contextlib.suppress(Exception):
            await websocket.close()
        logger.info("Gemini Live Viva Interviewer disconnected (session=%s)", session_id)
