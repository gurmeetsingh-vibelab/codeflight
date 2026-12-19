"""Resilient WebSocket terminal bridge connected to Plane B PTY + tmux."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.schemas.common import utc_now
from app.schemas.session import generate_sandbox_proxy_token, is_scoped_sandbox_token

router = APIRouter(tags=["terminal"])

_IGNORED_ENTRIES = {".git", "__pycache__", ".pytest_cache", "node_modules"}
_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_SS3_RE = re.compile(r"\x1bO.")


def _build_workspace_banner(workspace_repo: Path) -> str:
    """Build a crisp 1-line connect banner showing top-level workspace folders/files."""
    entries: list[str] = []
    if workspace_repo.is_dir():
        children = sorted(
            (p for p in workspace_repo.iterdir() if p.name not in _IGNORED_ENTRIES),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
        for child in children[:8]:
            entries.append(f"{child.name}/" if child.is_dir() else child.name)
        extra = len(children) - len(entries)
        if extra > 0:
            entries.append(f"+{extra} more")
    listing = ", ".join(entries) if entries else "empty workspace"
    return f"\x1b[32mWorkspace ready\x1b[0m ({listing}) — python & pytest available.\r\n"


def _tokenize_local_echo_input(data: str) -> list[tuple[str, str]]:
    """Parse raw xterm.js input chunks into clean control tokens and printable text.

    Handles pasted multi-character/multi-line chunks, bracketed paste wrappers,
    Ctrl+C, Ctrl+L, Ctrl+U, Ctrl+W, Backspace (0x7f / 0x08), Up/Down history,
    and ignores unsupported ANSI escape or stray control sequences so cmd_buffer
    is never corrupted.
    """
    tokens: list[tuple[str, str]] = []
    text_buf: list[str] = []

    def _flush_text() -> None:
        if text_buf:
            tokens.append(("TEXT", "".join(text_buf)))
            text_buf.clear()

    idx = 0
    length = len(data)
    while idx < length:
        ch = data[idx]

        # ANSI escape sequences
        if ch == "\x1b":
            _flush_text()
            if data.startswith("\x1b[200~", idx) or data.startswith("\x1b[201~", idx):
                idx += 6
                continue
            if data.startswith(("\x1b[A", "\x1bOA"), idx):
                tokens.append(("UP", ""))
                idx += 3
                continue
            if data.startswith(("\x1b[B", "\x1bOB"), idx):
                tokens.append(("DOWN", ""))
                idx += 3
                continue
            csi_match = _CSI_RE.match(data, idx)
            if csi_match:
                idx = csi_match.end()
                continue
            ss3_match = _SS3_RE.match(data, idx)
            if ss3_match:
                idx = ss3_match.end()
                continue
            idx += 1
            continue

        # Newlines / Enter (\r\n, \r, \n)
        if ch == "\r":
            _flush_text()
            tokens.append(("ENTER", ""))
            idx += 2 if idx + 1 < length and data[idx + 1] == "\n" else 1
            continue
        if ch == "\n":
            _flush_text()
            tokens.append(("ENTER", ""))
            idx += 1
            continue

        # Control keys
        if ch == "\x03":
            _flush_text()
            tokens.append(("CTRL_C", ""))
            idx += 1
            continue
        if ch == "\x0c":
            _flush_text()
            tokens.append(("CTRL_L", ""))
            idx += 1
            continue
        if ch == "\x15":
            _flush_text()
            tokens.append(("CTRL_U", ""))
            idx += 1
            continue
        if ch == "\x17":
            _flush_text()
            tokens.append(("CTRL_W", ""))
            idx += 1
            continue
        if ch in ("\x7f", "\x08"):
            _flush_text()
            tokens.append(("BACKSPACE", ""))
            idx += 1
            continue

        # Drop any other non-printable control chars so cmd_buffer cannot be poisoned
        if ord(ch) < 32:
            idx += 1
            continue

        text_buf.append(ch)
        idx += 1

    _flush_text()
    return tokens


async def _record_command_telemetry(
    telemetry: Any,
    session_id: str,
    entered: str,
    cwd: str,
) -> None:
    is_test = any(
        tok in entered.lower()
        for tok in (
            "pytest",
            "unittest",
            "npm test",
            "vitest",
            "jest",
            "node --test",
            "go test",
            "cargo test",
            "mvn test",
            "gradle test",
            "dotnet test",
            "ctest",
            "make test",
            "rspec",
            "phpunit",
        )
    )
    if is_test:
        await telemetry.record(
            session_id=session_id,
            event_type="TEST_RUN",
            payload={
                "command": entered,
                "passed": 0,
                "failed": 0,
                "exit_code": 0,
            },
        )
    else:
        await telemetry.record(
            session_id=session_id,
            event_type="TERMINAL_CMD",
            payload={"command": entered, "cwd": cwd},
        )


@router.websocket("/ws/terminal/{session_id}")
async def terminal_websocket(websocket: WebSocket, session_id: str) -> None:
    """Attach xterm.js client to the session's persistent PTY/tmux shell."""
    repo = websocket.app.state.repository
    session = await repo.get_session(session_id)
    if session is None:
        await websocket.close(code=4404, reason="Session not found")
        return
    if session.status in {"EXPIRED", "COMPLETED"} or (
        session.expires_at is not None and utc_now() > session.expires_at
    ):
        await websocket.close(code=4410, reason="Session expired or completed")
        return

    await websocket.accept()
    settings = websocket.app.state.settings
    terminals = websocket.app.state.terminals
    telemetry = websocket.app.state.telemetry

    sandbox_token: str | None = None
    if session.sandbox_gemini_api_enabled:
        if is_scoped_sandbox_token(session.candidate_sandbox_token):
            sandbox_token = (session.candidate_sandbox_token or "").strip()
        elif is_scoped_sandbox_token(session.candidate_api_key):
            sandbox_token = (session.candidate_api_key or "").strip()
        else:
            sandbox_token = generate_sandbox_proxy_token()
            session.candidate_sandbox_token = sandbox_token
            await repo.save_session(session)

    workspace_repo = settings.workspace_repo_dir(session_id)
    term = terminals.get_or_create(
        session_id,
        workspace_repo,
        api_base_url=settings.public_api_base_url,
        candidate_api_key=sandbox_token,
    )
    term.seed_banner_once(_build_workspace_banner(workspace_repo))
    await term.ensure_started()

    # Atomically snapshot scrollback replay and subscribe to live chunks
    replay, output_queue = term.attach_subscriber()
    if replay:
        await websocket.send_json({"type": "replay", "data": replay})

    cmd_buffer: list[str] = []
    cmd_history: list[str] = []
    history_idx: int | None = None
    draft_buffer = ""

    async def pump_output() -> None:
        while True:
            chunk = await output_queue.get()
            if chunk is None:
                break
            await websocket.send_json({"type": "output", "data": chunk})

    reader_task = asyncio.create_task(pump_output())
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                frame = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(frame, dict):
                continue
            msg_type = frame.get("type")

            if msg_type == "input" and session.expires_at is not None and utc_now() > session.expires_at:
                await websocket.send_json(
                    {"type": "output", "data": "\r\n\x1b[31mSession time limit expired.\x1b[0m\r\n"}
                )
                await websocket.close(code=4410, reason="Session expired")
                break

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
            elif msg_type == "resize":
                term.resize(int(frame.get("cols", 120)), int(frame.get("rows", 32)))
            elif msg_type == "input":
                data = str(frame.get("data", ""))
                if term.needs_local_echo:
                    for kind, value in _tokenize_local_echo_input(data):
                        if kind == "CTRL_C":
                            cmd_buffer.clear()
                            history_idx = None
                            draft_buffer = ""
                            echo = f"^C\r\n{term.current_prompt}"
                            term.record_local_echo(echo)
                            await websocket.send_json({"type": "output", "data": echo})
                        elif kind == "CTRL_L":
                            current_line = "".join(cmd_buffer)
                            await websocket.send_json(
                                {
                                    "type": "output",
                                    "data": f"\x1b[2J\x1b[H{term.current_prompt}{current_line}",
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
                                        "data": f"\x1b[2J\x1b[H{term.current_prompt}",
                                    }
                                )
                                continue
                            term.record_local_echo(f"{entered}\r\n")
                            await websocket.send_json({"type": "output", "data": "\r\n"})
                            await term.write_input(f"{entered}\r\n")
                            if entered:
                                await _record_command_telemetry(
                                    telemetry,
                                    session_id,
                                    entered,
                                    cwd=term.current_rel_cwd,
                                )
                else:
                    await term.write_input(data)
                    if "\r" in data or "\n" in data:
                        entered = ("".join(cmd_buffer) + data).strip()
                        cmd_buffer.clear()
                        if entered:
                            await _record_command_telemetry(
                                telemetry,
                                session_id,
                                entered,
                                cwd=".",
                            )
                    else:
                        cmd_buffer.append(data)
    except WebSocketDisconnect:
        pass
    finally:
        term.detach_subscriber(output_queue)
        reader_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reader_task
