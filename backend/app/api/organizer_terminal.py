"""Interactive Organizer Studio Terminal WebSocket bridge scoped to the staged repository."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect

from app.api.organizer_workspace import staged_repo_dir
from app.api.terminal import _build_workspace_banner, _tokenize_local_echo_input
from app.ingestion import initialize_clean_baseline
from app.logging_utils import get_logger

logger = get_logger("api.organizer_terminal", plane="PLANE_A")

router = APIRouter(tags=["organizer-terminal"])

_STUDIO_PROMPT_RE = re.compile(
    r"(^|\r\n|\n)codeflight((?:/[^\r\n>]+| \(\.\./[^\r\n>)]+\))?> )"
)


def _format_studio_prompt(prompt: str) -> str:
    """Render SessionTerminal's default candidate prompt as an Organizer 'studio> ' prompt."""
    if prompt.startswith("codeflight"):
        return f"studio{prompt[len('codeflight'):]}"
    return prompt or "studio> "


def _rewrite_studio_prompts(text: str) -> str:
    """Rewrite line-leading candidate shell prompts to 'studio> ' without altering command output."""
    if "codeflight" not in text:
        return text
    return _STUDIO_PROMPT_RE.sub(r"\1studio\2", text)


@router.websocket("/ws/organizer/assessments/{assessment_id}/terminal")
async def organizer_terminal_websocket(websocket: WebSocket, assessment_id: str) -> None:
    """Attach Organizer Studio xterm.js client to an interactive shell in the staged repo."""
    repo = websocket.app.state.repository
    assessments = await repo.list_assessments(limit=500)
    assessment = next((a for a in assessments if a.assessment_id == assessment_id), None)
    if assessment is None:
        await websocket.close(code=4004, reason="Assessment not found")
        return

    settings = websocket.app.state.settings
    try:
        repo_dir = staged_repo_dir(settings, assessment_id)
    except HTTPException:
        await websocket.close(code=4004, reason="Assessment not found")
        return

    # Auto-initialize empty staged repository so organizers can use the terminal on blank projects
    if not repo_dir.is_dir():
        repo_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(initialize_clean_baseline, repo_dir)
        if not assessment.staged_ready:
            assessment.staged_ready = True
            await repo.save_assessment(assessment)

    await websocket.accept()
    terminals = websocket.app.state.terminals
    term = terminals.get_or_create(
        session_id=f"org-{assessment_id}",
        workspace_repo=repo_dir,
        sandboxed=False,
    )
    term.seed_banner_once(_build_workspace_banner(repo_dir))
    await term.ensure_started()

    await websocket.send_json(
        {
            "type": "status",
            "status": "connected",
            "message": "Studio terminal connected",
        }
    )

    # Atomically snapshot scrollback replay (including banner) and subscribe to live chunks
    replay, output_queue = term.attach_subscriber()
    if replay:
        await websocket.send_json(
            {"type": "output", "data": _rewrite_studio_prompts(replay)}
        )

    cmd_buffer: list[str] = []
    cmd_history: list[str] = []
    history_idx: int | None = None
    draft_buffer = ""

    async def pump_output() -> None:
        while True:
            chunk = await output_queue.get()
            if chunk is None:
                break
            try:
                await websocket.send_json(
                    {"type": "output", "data": _rewrite_studio_prompts(chunk)}
                )
            except (WebSocketDisconnect, RuntimeError):
                break

    reader_task = asyncio.create_task(pump_output())
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                frame = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(frame, dict):
                continue
            msg_type = frame.get("type")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg_type == "resize":
                try:
                    cols = int(frame.get("cols", 120))
                    rows = int(frame.get("rows", 32))
                except (TypeError, ValueError):
                    cols, rows = 120, 32
                term.resize(cols, rows)
            elif msg_type == "input":
                data = str(frame.get("data", ""))
                if term.needs_local_echo:
                    for kind, value in _tokenize_local_echo_input(data):
                        studio_prompt = _format_studio_prompt(term.current_prompt)
                        if kind == "CTRL_C":
                            cmd_buffer.clear()
                            history_idx = None
                            draft_buffer = ""
                            echo = f"^C\r\n{studio_prompt}"
                            term.record_local_echo(echo)
                            await websocket.send_json({"type": "output", "data": echo})
                        elif kind == "CTRL_L":
                            current_line = "".join(cmd_buffer)
                            await websocket.send_json(
                                {
                                    "type": "output",
                                    "data": f"\x1b[2J\x1b[H{studio_prompt}{current_line}",
                                }
                            )
                        elif kind == "CTRL_U":
                            if cmd_buffer:
                                erase = "\b \b" * len(cmd_buffer)
                                cmd_buffer.clear()
                                history_idx = None
                                await websocket.send_json({"type": "output", "data": erase})
                        elif kind == "CTRL_W":
                            removed = 0
                            while cmd_buffer and cmd_buffer[-1] == " ":
                                cmd_buffer.pop()
                                removed += 1
                            while cmd_buffer and cmd_buffer[-1] != " ":
                                cmd_buffer.pop()
                                removed += 1
                            if removed:
                                history_idx = None
                                await websocket.send_json(
                                    {"type": "output", "data": "\b \b" * removed}
                                )
                        elif kind == "UP":
                            if not cmd_history:
                                continue
                            if history_idx is None:
                                draft_buffer = "".join(cmd_buffer)
                                history_idx = len(cmd_history) - 1
                            elif history_idx > 0:
                                history_idx -= 1
                            else:
                                continue
                            erase = "\b \b" * len(cmd_buffer)
                            replacement = cmd_history[history_idx]
                            cmd_buffer = list(replacement)
                            await websocket.send_json(
                                {"type": "output", "data": f"{erase}{replacement}"}
                            )
                        elif kind == "DOWN":
                            if history_idx is None:
                                continue
                            erase = "\b \b" * len(cmd_buffer)
                            if history_idx < len(cmd_history) - 1:
                                history_idx += 1
                                replacement = cmd_history[history_idx]
                            else:
                                history_idx = None
                                replacement = draft_buffer
                            cmd_buffer = list(replacement)
                            await websocket.send_json(
                                {"type": "output", "data": f"{erase}{replacement}"}
                            )
                        elif kind == "BACKSPACE":
                            if cmd_buffer:
                                cmd_buffer.pop()
                                history_idx = None
                                await websocket.send_json({"type": "output", "data": "\b \b"})
                        elif kind == "TEXT":
                            cmd_buffer.extend(list(value))
                            history_idx = None
                            await websocket.send_json({"type": "output", "data": value})
                        elif kind == "ENTER":
                            entered = "".join(cmd_buffer).strip()
                            cmd_buffer.clear()
                            history_idx = None
                            draft_buffer = ""
                            if entered and (not cmd_history or cmd_history[-1] != entered):
                                cmd_history.append(entered)
                                if len(cmd_history) > 100:
                                    del cmd_history[:-100]
                            if entered.lower() in ("clear", "cls"):
                                await websocket.send_json(
                                    {
                                        "type": "output",
                                        "data": f"\x1b[2J\x1b[H{studio_prompt}",
                                    }
                                )
                                continue
                            term.record_local_echo(f"{entered}\r\n")
                            await websocket.send_json({"type": "output", "data": "\r\n"})
                            await term.write_input(f"{entered}\r\n")
                else:
                    await term.write_input(data)
    except WebSocketDisconnect:
        pass
    finally:
        term.detach_subscriber(output_queue)
        reader_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reader_task
