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
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.adk.adk_bridge import sync_google_api_key_env
from app.logging_utils import get_logger
from app.multimodal import (
    BRIEFING_SOFT_LIMIT_SECONDS,
    InvalidIdentifierError,
    build_live_host_system_instruction,
    validate_safe_id,
)

logger = get_logger("api.voice_live", plane="PLANE_A")

router = APIRouter(tags=["voice-live"])

LIVE_AUDIO_MODELS: tuple[str, ...] = (
    "gemini-4-live",
    "gemini-3.8-live",
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-latest",
)
LIVE_VOICE_NAME = "Aoede"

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

    session = await repo.get_session(session_id)
    if session is None:
        await _send_json_safe(websocket, {"type": "error", "message": "Session not found."})
        await websocket.close(code=4404)
        return

    api_key = sync_google_api_key_env(settings)
    if not api_key or not _has_genai():
        await _send_json_safe(websocket, {"type": "fallback", "reason": "live_api_unconfigured"})
        await websocket.close(code=1000)
        return

    raw_mode = (websocket.query_params.get("mode") or "onboarding").strip().lower()
    mode: Literal["onboarding", "checkin"] = "checkin" if raw_mode == "checkin" else "onboarding"

    # Plane A isolation: pass ONLY candidate-visible IncidentTicket (NEVER GroundTruthIncident)
    gt = await repo.get_ground_truth(session_id)
    candidate_ticket = gt.incident_ticket if gt is not None else None
    system_instruction, opening_trigger = build_live_host_system_instruction(
        session=session,
        ticket=candidate_ticket,
        mode=mode,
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
        await _send_json_safe(
            websocket,
            {
                "type": "ready",
                "model": used_model,
                "sample_rate": 24000,
                "mode": mode,
            },
        )

        # Immediately trigger warm opening greeting from Gemini Live
        await live_session.send_realtime_input(text=opening_trigger)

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
                            joined_out_final = "".join(turn_out_text_parts)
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
