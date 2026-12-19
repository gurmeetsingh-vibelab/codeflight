"""End-to-end integration test for the Two-Portal Organizer -> Candidate -> Full Trace Report flow."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_organizer_create_assessment_candidate_join_and_full_trace_report(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key=None,
    )

    with TestClient(create_app(settings)) as client:
        # 1. Organizer creates an assessment
        res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Midterm Systems Concurrency Exam",
                "organization_name": "Stanford CS",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 45,
                "ai_prompt_budget": 10,
                "custom_instructions": "Verify concurrency under 25 simultaneous requests.",
            },
        )
        assert res.status_code == 201
        assessment = res.json()["assessment"]
        invite_code = assessment["invite_code"]
        assert invite_code.startswith("CF-")

        # 2. Candidate joins via invite code (auto-provisions EVAL_MODE)
        join = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={
                "candidate_name": "Ada Lovelace",
                "candidate_email": "ada@stanford.edu",
            },
        )
        assert join.status_code == 201
        session_id = join.json()["session"]["session_id"]
        assert join.json()["session"]["mode"] == "EVAL_MODE"

        # 3. Verify candidate CANNOT access hints or ground truth (403 Forbidden)
        assert client.post(f"/api/v1/sessions/{session_id}/coach/hint", json={"level": 1}).status_code == 403
        assert client.get(f"/api/v1/sessions/{session_id}/ground-truth").status_code == 403

        # 4. Candidate reads file, logs hypothesis, asks AI harness, edits code manually, and submits
        assert client.get(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "fulfillment/inventory.py"},
        ).status_code == 200

        assert client.post(
            f"/api/v1/sessions/{session_id}/hypothesis",
            json={
                "hypothesis_text": "reserve() drops asyncio.Lock across await sleep(0) and release() skips cache.invalidate()",
                "suspected_files": ["fulfillment/inventory.py"],
                "supporting_evidence": [],
            },
        ).status_code == 200

        # Direct in-IDE coding agent is disabled by default -> 403 Forbidden
        blocked_agent = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={
                "prompt_text": "Fix fulfillment/inventory.py automatically",
                "mode": "agent",
                "referenced_files": ["fulfillment/inventory.py"],
                "run_tests_tool": True,
            },
        )
        assert blocked_agent.status_code == 403

        # Read-only Gemini Chat Assistant works cleanly
        chat_res = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={
                "prompt_text": "Verify whether reserve() holds _lock_for across await asyncio.sleep(0) in fulfillment/inventory.py",
                "mode": "chat",
                "referenced_files": ["fulfillment/inventory.py"],
            },
        )
        assert chat_res.status_code == 200
        assert chat_res.json()["mode"] == "chat"
        assert len(chat_res.json()["tool_trace"]) >= 1

        flow_res = client.post(
            f"/api/v1/sessions/{session_id}/harness/flow",
            json={
                "flow_name": "Concurrency Diagnosis Loop",
                "goal": "Inspect inventory lock and run pytest",
                "steps": ["INSPECT_FILES", "RUN_TESTS", "AGENT_ANALYZE"],
                "target_files": ["fulfillment/inventory.py"],
                "search_query": "reserve",
                "test_command": "pytest -q",
                "max_iterations": 1,
                "stop_on_tests_pass": True,
                "export_sdk_script": True,
            },
        )
        assert flow_res.status_code == 200
        assert flow_res.json()["exported_script_path"] == "custom_agent_loop.py"

        sandbox_info = client.get(f"/api/v1/sessions/{session_id}/sandbox/info").json()
        sandbox_gemini = client.post(
            f"/api/v1/sessions/{session_id}/sandbox/gemini",
            headers={"X-API-Key": sandbox_info["api_key"]},
            json={
                "prompt": "Analyze concurrency race condition in reserve() because lock is missing",
                "model": "gemini-2.5-flash",
            },
        )
        assert sandbox_gemini.status_code == 200
        assert "text" in sandbox_gemini.json()

        clean_inventory = (
            PROJECT_ROOT / "templates" / "sde" / "fulfillment" / "inventory.py"
        ).read_text(encoding="utf-8")
        assert client.put(
            f"/api/v1/sessions/{session_id}/files/content",
            json={"path": "fulfillment/inventory.py", "content": clean_inventory},
        ).status_code == 200

        assert client.post(f"/api/v1/sessions/{session_id}/submit").status_code == 200

        # 5. Organizer lists submissions & inspects Full Candidate Trace Report
        subs = client.get("/api/v1/organizer/submissions")
        assert subs.status_code == 200
        assert len(subs.json()["submissions"]) == 1
        assert subs.json()["submissions"][0]["candidate_name"] == "Ada Lovelace"

        report = client.get(f"/api/v1/organizer/sessions/{session_id}/report")
        assert report.status_code == 200
        data = report.json()
        assert data["verdict"]["passed"] is True
        assert data["execution_metrics"]["manual_lines_changed"] > 0
        assert data["execution_metrics"]["human_authorship_ratio"] == 1.0
        assert data["ai_collab_metrics"]["total_ai_prompts"] == 2
        assert len(data["timeline"]) >= 4
        assert "async with self._lock_for" in data["final_diff"]["unified_diff"]
        assert data["ground_truth"]["role_track"] == "sde"
