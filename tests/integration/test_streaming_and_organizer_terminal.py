"""Integration tests for Organizer Workspace Agent SSE streaming, Gemini Chat AFC fix,
cooperative stream cancellation, and the Plane A Organizer Studio Terminal WebSocket.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from app.api.organizer_workspace import staged_repo_dir
from app.config import Settings
from app.main import create_app
from app.memory.schemas import ContextMetrics
from app.organizer_agent.cancellation import run_cancellation_registry
from app.organizer_agent.dossier import AssessmentDossier
from app.organizer_agent.orchestrator import _run_gemini_tool_loop
from app.organizer_agent.schemas import AgentStepCitation
from app.organizer_agent.tools import StagedWorkspaceToolbox
from app.schemas.assessment import AssessmentConfig
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_settings(
    tmp_path: Path,
    *,
    gemini_api_key: str | None = None,
    antigravity_api_key: str | None = None,
) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "streaming_terminal.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key=gemini_api_key,
        antigravity_api_key=antigravity_api_key,
    )


def _create_empty_assessment(client: TestClient, title: str) -> dict[str, Any]:
    created = client.post(
        "/api/v1/organizer/assessments",
        json={
            "title": title,
            "organization_name": "CodeFlight QA",
            "role_track": "sde",
            "task_type": "BUG_FIX",
            "repo_source_type": "EMPTY_PROJECT",
            "repo_source_ref": "empty",
            "time_limit_minutes": 45,
        },
    )
    assert created.status_code == 201
    return created.json()["assessment"]


def _parse_sse_events(raw_body: str) -> list[dict[str, Any]]:
    """Parse `data: <json>` lines from an SSE response body into ordered dicts."""
    events: list[dict[str, Any]] = []
    for raw_line in raw_body.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(":"):
            continue
        assert line.startswith("data:"), f"Unexpected non-SSE line: {line!r}"
        payload_str = line[len("data:") :].strip()
        if not payload_str or payload_str == "[DONE]":
            continue
        parsed = json.loads(payload_str)
        assert isinstance(parsed, dict)
        events.append(parsed)
    return events


def _collect_ws_until(
    ws: Any,
    *,
    stop_fn: Any,
    max_frames: int = 80,
    timeout_s: float = 12.0,
) -> list[dict[str, Any]]:
    """Receive JSON WebSocket frames until `stop_fn(frames)` returns True."""
    frames: list[dict[str, Any]] = []
    deadline = time.monotonic() + timeout_s
    for _ in range(max_frames):
        if time.monotonic() > deadline:
            break
        frame = ws.receive_json()
        assert isinstance(frame, dict)
        frames.append(frame)
        if stop_fn(frames):
            break
    return frames


def _joined_output(frames: list[dict[str, Any]]) -> str:
    return "".join(
        str(f.get("data", ""))
        for f in frames
        if f.get("type") in ("output", "replay")
    )


def test_organizer_agent_chat_stream_sse_events_ordering_and_persistence(
    tmp_path: Path,
) -> None:
    """Verify POST /agent/chat/stream SSE headers, event ordering, complete payload, and persistence."""
    settings = _make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        # Unknown assessment returns 404
        missing = client.post(
            "/api/v1/organizer/assessments/nonexistent-id/agent/chat/stream",
            json={"mode": "agent", "message": "hello"},
        )
        assert missing.status_code == 404

        assessment = _create_empty_assessment(client, "SSE Streaming Verification")
        aid = assessment["assessment_id"]
        assert client.post(f"/api/v1/organizer/assessments/{aid}/stage/init").status_code == 200

        # 1. Read-only Chat & Plan mode SSE stream
        chat_res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat/stream",
            json={
                "mode": "chat",
                "message": "What files are currently staged in this workspace?",
            },
        )
        assert chat_res.status_code == 200
        assert chat_res.headers["content-type"].startswith("text/event-stream")
        assert chat_res.headers.get("x-accel-buffering") == "no"
        assert chat_res.headers.get("cache-control") == "no-cache"

        chat_events = _parse_sse_events(chat_res.text)
        assert len(chat_events) >= 4
        assert chat_events[0]["type"] == "status"
        assert chat_events[0]["message"] == "Thinking..."
        chat_steps = [e["step"] for e in chat_events if e["type"] == "step"]
        assert any(s["action"] == "LIST_FILES" for s in chat_steps)
        assert any(e["type"] == "delta" and e["text"].strip() for e in chat_events)
        assert chat_events[-1]["type"] == "complete"
        assert chat_events[-1]["payload"]["mode"] == "chat"
        assert chat_events[-1]["payload"]["files_changed"] == []

        # 2. Autonomous Coding Agent mode SSE stream
        agent_res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat/stream",
            json={
                "mode": "agent",
                "message": "Build a buggy billing ledger service with baseline tests and scenario",
            },
        )
        assert agent_res.status_code == 200
        assert agent_res.headers["content-type"].startswith("text/event-stream")
        assert agent_res.headers.get("x-accel-buffering") == "no"
        assert agent_res.headers.get("cache-control") == "no-cache"

        events = _parse_sse_events(agent_res.text)
        types_seq = [e["type"] for e in events]

        # Strict ordering: status first -> multiple steps -> delta(s) -> final complete
        assert types_seq[0] == "status"
        assert events[0]["message"] == "Inspecting staged workspace..."
        assert types_seq[-1] == "complete"
        assert "error" not in types_seq
        assert "cancelled" not in types_seq

        step_indices = [i for i, t in enumerate(types_seq) if t == "step"]
        delta_indices = [i for i, t in enumerate(types_seq) if t == "delta"]
        complete_idx = len(types_seq) - 1

        assert len(step_indices) >= 5
        assert len(delta_indices) >= 1
        assert min(step_indices) > 0
        assert max(step_indices) < min(delta_indices)
        assert max(delta_indices) < complete_idx

        # Cited step actions include CREATE_FILE, RUN_TESTS, SCENARIO_SAVED
        step_actions = [events[i]["step"]["action"] for i in step_indices]
        assert step_actions.count("CREATE_FILE") >= 2
        assert "RUN_TESTS" in step_actions
        assert "SCENARIO_SAVED" in step_actions
        assert step_actions.index("CREATE_FILE") < step_actions.index("RUN_TESTS")
        assert step_actions.index("RUN_TESTS") < step_actions.index("SCENARIO_SAVED")

        # Validate every streamed step matches Pydantic AgentStepCitation schema
        for i in step_indices:
            AgentStepCitation.model_validate(events[i]["step"])

        # Validate complete payload contents
        payload = events[-1]["payload"]
        streamed_text = "".join(events[i]["text"] for i in delta_indices)
        assert streamed_text.strip() != ""
        assert payload["reply_markdown"] == streamed_text
        assert payload["mode"] == "agent"
        assert payload["cancelled"] is False
        assert payload["scenario_injected"] is True

        assert "src/billing_ledger.py" in payload["files_changed"]
        assert "tests/test_billing_ledger.py" in payload["files_changed"]
        assert not any(
            "__pycache__" in fp or fp.endswith(".pyc") for fp in payload["files_changed"]
        )

        assert payload["dossier"] is not None
        validated_dossier = AssessmentDossier.model_validate(payload["dossier"])
        assert validated_dossier.executive_overview.strip() != ""
        assert len(validated_dossier.proficiency_rubric) >= 3

        assert payload["context_metrics"] is not None
        validated_metrics = ContextMetrics.model_validate(payload["context_metrics"])
        assert validated_metrics.estimated_context_tokens > 0
        assert validated_metrics.repo_files_count >= 3

        tree = payload["tree"]
        assert isinstance(tree, list) and len(tree) >= 2
        top_names = {node["name"] for node in tree}
        assert "src" in top_names
        assert "tests" in top_names

        # 3. Persistence: GET /agent/history and GET /agent/memory reflect completed streamed turns
        hist_res = client.get(f"/api/v1/organizer/assessments/{aid}/agent/history")
        assert hist_res.status_code == 200
        messages = hist_res.json()["messages"]
        assert len(messages) == 4
        assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
        assert messages[-1]["content"] == streamed_text
        assert messages[-1]["scenario_updated"] is True
        assert len(messages[-1]["steps"]) == len(step_indices)
        assert "src/billing_ledger.py" in messages[-1]["files_changed"]

        mem_res = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory")
        assert mem_res.status_code == 200
        mem_body = mem_res.json()
        assert "src/billing_ledger.py" in mem_body["memory"]["active_files_context"]
        assert "tests/test_billing_ledger.py" in mem_body["memory"]["active_files_context"]
        persisted_metrics = ContextMetrics.model_validate(mem_body["metrics"])
        assert persisted_metrics.recent_turns_in_window == 4
        assert persisted_metrics.active_files_count >= 2


def test_run_gemini_tool_loop_uses_chats_stream_not_generate_content_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify _run_gemini_tool_loop uses client.chats.create(...).send_message_stream(...)
    with real-time on_text_delta chunking, NOT_FOUND fallback retry, and NEVER calls
    models.generate_content (eliminating the AFC deprecation warning).
    """
    from google import genai  # type: ignore[import-untyped]

    repo_dir = (tmp_path / "repo").resolve()
    gt_dir = (tmp_path / "gt").resolve()
    repo_dir.mkdir(parents=True)
    gt_dir.mkdir(parents=True)
    (repo_dir / "README.md").write_text("# Demo\n", encoding="utf-8")

    assessment = AssessmentConfig(
        title="Gemini Chats AFC Stream Test",
        role_track="sde",
        task_type="BUG_FIX",
        repo_source_type="EMPTY_PROJECT",
        repo_source_ref="empty",
    )

    class _ToolOnlyChunk:
        """Simulates a tool-call-only chunk whose `.text` property raises ValueError."""

        candidates: tuple[Any, ...] = ()

        @property
        def text(self) -> str:
            raise ValueError("No text part on function_call chunk")

    def _thought_chunk(text: str) -> Any:
        return SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(parts=[SimpleNamespace(text=text, thought=True)])
                )
            ]
        )

    def _text_chunk(text: str) -> Any:
        return SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(parts=[SimpleNamespace(text=text, thought=False)])
                )
            ]
        )

    recorded_create_calls: list[dict[str, Any]] = []
    recorded_send_messages: list[str] = []
    generate_content_calls: list[Any] = []
    fail_models: set[str] = set()
    invoke_tool_during_stream = {"enabled": True}

    class _FakeModels:
        def generate_content(self, *args: Any, **kwargs: Any) -> Any:
            generate_content_calls.append((args, kwargs))
            raise AssertionError("models.generate_content must NOT be used; use chats.create!")

        def generate_content_stream(self, *args: Any, **kwargs: Any) -> Any:
            generate_content_calls.append((args, kwargs))
            raise AssertionError("models.generate_content_stream must NOT be used; use chats.create!")

    class _FakeChat:
        def __init__(self, target_model: str, config: Any) -> None:
            self._model = target_model
            self._config = config

        def send_message_stream(self, message: str) -> Any:
            recorded_send_messages.append(message)
            if self._model in fail_models:
                raise RuntimeError(f"404 NOT_FOUND: models/{self._model} is not found")

            def _gen() -> Any:
                # Tool-call-only chunk whose .text raises ValueError must be safely ignored
                yield _ToolOnlyChunk()
                # Model reasoning/thought part must NOT leak into visible deltas
                yield _thought_chunk("internal chain of thought")
                # Simulate AFC invoking a workspace tool right before streaming response tokens
                if invoke_tool_during_stream["enabled"]:
                    list_tool = next(
                        (t for t in self._config.tools if getattr(t, "__name__", "") == "list_files"),
                        None,
                    )
                    assert list_tool is not None
                    list_tool()
                yield _text_chunk("### Analysis\n\n")
                yield _text_chunk("- Checked workspace files.\n")
                yield _text_chunk("- Ready for edits.")

            return _gen()

    class _FakeChats:
        def create(self, *, model: str, config: Any, history: Any) -> _FakeChat:
            recorded_create_calls.append(
                {"model": model, "config": config, "history": list(history)}
            )
            return _FakeChat(model, config)

    class _FakeClient:
        def __init__(self, *, api_key: str) -> None:
            self.api_key = api_key
            self.models = _FakeModels()
            self.chats = _FakeChats()

    monkeypatch.setattr(genai, "Client", _FakeClient)

    # --- Part A: Direct _run_gemini_tool_loop verification ---
    live_steps: list[AgentStepCitation] = []
    live_deltas: list[str] = []
    toolbox = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        assessment=assessment,
        allow_writes=True,
        on_step=live_steps.append,
    )

    prior_history = [
        {"role": "user", "text": "Earlier question about the billing repo."},
        {"role": "model", "text": "Earlier assistant answer.\n[Actions: listed files]"},
    ]

    reply = asyncio.run(
        _run_gemini_tool_loop(
            api_key="fake-gemini-key-for-test",
            model="gemini-3.8-flash",
            system_instruction="You are the CodeFlight Workspace Agent.",
            history_contents=prior_history,
            current_user_message="Inspect the workspace and summarize.",
            toolbox=toolbox,
            allow_writes=True,
            on_text_delta=live_deltas.append,
        )
    )

    assert generate_content_calls == []
    assert len(recorded_create_calls) == 1
    call = recorded_create_calls[0]
    assert call["model"] == "gemini-3.8-flash"
    assert call["config"].automatic_function_calling.disable is False
    assert call["config"].automatic_function_calling.maximum_remote_calls == 28
    assert len(call["history"]) == 2
    assert call["history"][0].role == "user"
    assert call["history"][1].role == "model"
    assert recorded_send_messages == ["Inspect the workspace and summarize."]

    # Real-time callbacks fired chunk-by-chunk and step-by-step
    assert live_deltas == [
        "### Analysis\n\n",
        "- Checked workspace files.\n",
        "- Ready for edits.",
    ]
    assert reply == "### Analysis\n\n- Checked workspace files.\n- Ready for edits."
    assert any(s.action == "LIST_FILES" for s in live_steps)

    # --- Part B: NOT_FOUND fallback retry uses chats.create + send_message_stream ---
    recorded_create_calls.clear()
    recorded_send_messages.clear()
    fail_models.add("gemini-99-unavailable")
    fallback_deltas: list[str] = []
    fallback_tb = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        assessment=assessment,
        allow_writes=False,
    )
    fallback_reply = asyncio.run(
        _run_gemini_tool_loop(
            api_key="fake-gemini-key-for-test",
            model="gemini-99-unavailable",
            system_instruction="Chat mode",
            history_contents=[],
            current_user_message="Brainstorm scenarios",
            toolbox=fallback_tb,
            allow_writes=False,
            on_text_delta=fallback_deltas.append,
        )
    )
    assert generate_content_calls == []
    assert [c["model"] for c in recorded_create_calls] == [
        "gemini-99-unavailable",
        "gemini-3.5-flash-lite",
    ]
    assert fallback_deltas == [
        "### Analysis\n\n",
        "- Checked workspace files.\n",
        "- Ready for edits.",
    ]
    assert fallback_reply == "### Analysis\n\n- Checked workspace files.\n- Ready for edits."
    assert any("retrying with gemini-3.5-flash-lite" in s.summary for s in fallback_tb.steps)

    # --- Part C: End-to-end HTTP /agent/chat/stream emits multi-chunk live deltas ---
    fail_models.clear()
    recorded_create_calls.clear()
    recorded_send_messages.clear()

    settings = _make_settings(tmp_path / "http_stream", gemini_api_key="fake-live-key")
    with TestClient(create_app(settings)) as client:
        created = _create_empty_assessment(client, "Live Mocked Gemini SSE Stream")
        aid = created["assessment_id"]
        assert client.post(f"/api/v1/organizer/assessments/{aid}/stage/init").status_code == 200

        res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat/stream",
            json={"mode": "agent", "message": "Analyze staged project"},
        )
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        assert res.headers.get("x-accel-buffering") == "no"

        sse_events = _parse_sse_events(res.text)
        delta_chunks = [e["text"] for e in sse_events if e["type"] == "delta"]
        assert delta_chunks == [
            "### Analysis\n\n",
            "- Checked workspace files.\n",
            "- Ready for edits.",
        ]
        assert any(e["type"] == "step" and e["step"]["action"] == "LIST_FILES" for e in sse_events)
        assert sse_events[-1]["type"] == "complete"
        assert sse_events[-1]["payload"]["engine"] == "gemini_agent_loop"
        assert generate_content_calls == []


def test_organizer_agent_chat_stream_cooperative_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify cooperative cancellation mid-stream emits a clean `cancelled` SSE event without crashing."""
    settings = _make_settings(tmp_path)
    run_id = "stream-cancel-run-001"

    with TestClient(create_app(settings)) as client:
        assessment = _create_empty_assessment(client, "SSE Cooperative Cancellation")
        aid = assessment["assessment_id"]
        assert client.post(f"/api/v1/organizer/assessments/{aid}/stage/init").status_code == 200

        orig_run_tests = StagedWorkspaceToolbox.run_tests
        cancel_triggered = threading.Event()

        def _cancel_mid_stream(self: StagedWorkspaceToolbox, command: str = "pytest -q") -> dict[str, Any]:
            cancelled = run_cancellation_registry.cancel_run(aid, run_id)
            assert cancelled is True
            cancel_triggered.set()
            return orig_run_tests(self, command=command)

        monkeypatch.setattr(StagedWorkspaceToolbox, "run_tests", _cancel_mid_stream)

        res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat/stream",
            json={
                "mode": "agent",
                "message": "Build a buggy service so we can test mid-stream cancellation",
                "run_id": run_id,
            },
        )
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/event-stream")
        assert res.headers.get("x-accel-buffering") == "no"
        assert cancel_triggered.is_set()

        events = _parse_sse_events(res.text)
        types_seq = [e["type"] for e in events]
        assert types_seq[0] == "status"
        assert types_seq[-1] == "cancelled"
        assert "complete" not in types_seq
        assert "error" not in types_seq

        step_actions = [e["step"]["action"] for e in events if e["type"] == "step"]
        assert "CREATE_FILE" in step_actions
        assert "CANCELLED" in step_actions
        assert "SCENARIO_SAVED" not in step_actions

        cancel_payload = events[-1]["payload"]
        assert cancel_payload["cancelled"] is True
        assert cancel_payload["reply_markdown"] == "Run stopped by organizer."
        assert cancel_payload["message"]["cancelled"] is True
        assert cancel_payload["scenario_injected"] is False
        assert isinstance(cancel_payload["tree"], list)

        # Cancellation registry was cleaned up after stream exit
        after_cancel = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/cancel",
            json={"run_id": run_id},
        )
        assert after_cancel.status_code == 200
        assert after_cancel.json()["cancelled"] is False

        # Persisted history reflects the cancelled turn cleanly
        hist = client.get(f"/api/v1/organizer/assessments/{aid}/agent/history").json()["messages"]
        assert len(hist) == 2
        assert hist[-1]["cancelled"] is True
        assert hist[-1]["content"] == "Run stopped by organizer."
        assert any(s["action"] == "CANCELLED" for s in hist[-1]["steps"])


def test_organizer_terminal_websocket_rejection_auto_init_commands_and_secret_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify WS /ws/organizer/assessments/{id}/terminal rejects unknown IDs with 4004,
    auto-initializes blank staged workspaces, handles ping/pong & resize, executes real
    commands inside the staged repo, and strips GEMINI_API_KEY/GOOGLE_API_KEY/ANTIGRAVITY_API_KEY.
    """
    secret_gemini = "AIzaSy-QA-SECRET-GEMINI-KEY-NEVER-LEAK"
    secret_google = "AIzaSy-QA-SECRET-GOOGLE-KEY-NEVER-LEAK"
    secret_antigravity = "agy-QA-SECRET-PLATFORM-KEY-NEVER-LEAK"
    monkeypatch.setenv("GEMINI_API_KEY", secret_gemini)
    monkeypatch.setenv("GOOGLE_API_KEY", secret_google)
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", secret_antigravity)

    settings = _make_settings(
        tmp_path,
        gemini_api_key=secret_gemini,
        antigravity_api_key=secret_antigravity,
    )

    with TestClient(create_app(settings)) as client:
        # 1. Unknown assessment_id MUST close with code 4004
        with (
            pytest.raises(WebSocketDisconnect) as exc_info,
            client.websocket_connect("/ws/organizer/assessments/does-not-exist/terminal"),
        ):
            pass
        assert exc_info.value.code == 4004

        # 2. Create a blank assessment WITHOUT calling /stage/init first
        assessment = _create_empty_assessment(client, "Organizer Studio Terminal QA")
        aid = assessment["assessment_id"]
        repo_dir = staged_repo_dir(settings, aid)
        assert not repo_dir.exists()

        # 3. Connect Organizer Studio Terminal WebSocket
        with client.websocket_connect(f"/ws/organizer/assessments/{aid}/terminal") as ws:
            # Initial status + banner output frames
            status_frame = ws.receive_json()
            assert status_frame["type"] == "status"
            assert status_frame["status"] == "connected"

            banner_frame = ws.receive_json()
            assert banner_frame["type"] == "output"
            assert "Workspace ready" in banner_frame["data"]

            # Blank workspace was auto-initialized as a git repository
            assert repo_dir.is_dir()
            assert (repo_dir / ".git").is_dir()

            # ping -> pong keepalive
            ws.send_json({"type": "ping"})
            ping_frames = _collect_ws_until(
                ws,
                stop_fn=lambda fs: any(f.get("type") == "pong" for f in fs),
            )
            assert any(f.get("type") == "pong" for f in ping_frames)

            # resize frame handled cleanly
            ws.send_json({"type": "resize", "cols": 110, "rows": 28})

            # Execute real Python command checking secret isolation inside the staged repo
            secret_check_cmd = (
                "python -c \"import os; print('STUDIO_OK', "
                "'GEMINI_API_KEY' in os.environ, 'GOOGLE_API_KEY' in os.environ)\""
            )
            ws.send_json({"type": "input", "data": f"{secret_check_cmd}\r"})

            cmd_frames = _collect_ws_until(
                ws,
                stop_fn=lambda fs: "STUDIO_OK False False" in _joined_output(fs),
                max_frames=100,
                timeout_s=12.0,
            )
            cmd_output = _joined_output([banner_frame, *ping_frames, *cmd_frames])
            assert "STUDIO_OK False False" in cmd_output

            # Verify CWD is the staged repo directory and ANTIGRAVITY_API_KEY is also absent
            cwd_check_cmd = (
                "python -c \"import os, pathlib; print('CWD_CHECK', "
                "pathlib.Path.cwd().resolve(), 'AGY_PRESENT', 'ANTIGRAVITY_API_KEY' in os.environ)\""
            )
            ws.send_json({"type": "input", "data": f"{cwd_check_cmd}\r"})
            cwd_frames = _collect_ws_until(
                ws,
                stop_fn=lambda fs: "AGY_PRESENT False" in _joined_output(fs),
                max_frames=100,
                timeout_s=12.0,
            )
            all_output = cmd_output + _joined_output(cwd_frames)
            assert "AGY_PRESENT False" in all_output
            assert str(repo_dir.resolve()).lower() in all_output.lower()

            # Zero Plane A secret values ever leak into terminal output
            assert secret_gemini not in all_output
            assert secret_google not in all_output
            assert secret_antigravity not in all_output

            # On Windows local-echo mode, prompt is rewritten to 'studio> ' (never 'codeflight> ')
            if os.name == "nt":
                assert "studio> " in all_output
                assert "codeflight> " not in all_output

        # Staged readiness flag was persisted by auto-initialization
        ws_files = client.get(f"/api/v1/organizer/assessments/{aid}/workspace/files")
        assert ws_files.status_code == 200
        assert ws_files.json()["staged_ready"] is True
