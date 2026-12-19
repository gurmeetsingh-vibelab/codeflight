"""Integration tests for the Organizer Workspace Coding & Planning Agent."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "workspace_agent.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=Path(__file__).resolve().parents[2] / "templates",
        gemini_api_key=None,
    )


def test_blank_workspace_coding_agent_builds_files_cites_steps_and_chat_is_readonly(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        # 1. Create a Blank Workspace assessment
        created = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Blank Workspace Coding Agent Test",
                "organization_name": "CodeFlight Labs",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "EMPTY_PROJECT",
                "repo_source_ref": "empty",
                "time_limit_minutes": 45,
            },
        )
        assert created.status_code == 201
        assessment = created.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]

        init_res = client.post(f"/api/v1/organizer/assessments/{assessment_id}/stage/init")
        assert init_res.status_code == 200

        # 2. Chat & Plan mode inspects workspace read-only without changing files
        chat_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/agent/chat",
            json={
                "mode": "chat",
                "message": "What files are currently in this workspace and what should we build?",
            },
        )
        assert chat_res.status_code == 200
        chat_body = chat_res.json()
        assert chat_body["mode"] == "chat"
        assert chat_body["files_changed"] == []
        assert any(s["action"] == "LIST_FILES" for s in chat_body["steps"])

        # 3. Coding Agent mode builds runnable buggy service + tests + scenario from scratch
        agent_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/agent/chat",
            json={
                "mode": "agent",
                "message": "create a script where some bugs is present",
            },
        )
        assert agent_res.status_code == 200
        agent_body = agent_res.json()
        assert agent_body["mode"] == "agent"
        assert agent_body["scenario_injected"] is True
        assert "src/billing_ledger.py" in agent_body["files_changed"]
        assert "tests/test_billing_ledger.py" in agent_body["files_changed"]
        # Regression check: no __pycache__ or .pyc binaries ever enter files_changed or diff
        assert not any(
            "__pycache__" in f or f.endswith(".pyc") for f in agent_body["files_changed"]
        )
        assert "__pycache__" not in agent_body["diff_text"]
        assert agent_body["diff_text"].strip() != ""
        assert agent_body["ticket"] is not None
        assert agent_body["ground_truth"] is not None
        assert (agent_body.get("problem_statement_md") or "").strip() != ""

        actions = {s["action"] for s in agent_body["steps"]}
        assert "CREATE_FILE" in actions
        assert "RUN_TESTS" in actions
        assert "SCENARIO_SAVED" in actions

        # 4. History persists both user & assistant turns with cited steps
        hist_res = client.get(f"/api/v1/organizer/assessments/{assessment_id}/agent/history")
        assert hist_res.status_code == 200
        messages = hist_res.json()["messages"]
        assert len(messages) == 4
        assert messages[-1]["role"] == "assistant"
        assert len(messages[-1]["steps"]) >= 3

        # 5. Candidate joining receives the agent-built files, NEVER Plane A history/ground truth
        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Grace Hopper", "candidate_email": "grace@example.com"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]
        cand_repo = settings.workspace_repo_dir(session_id)
        assert (cand_repo / "src" / "billing_ledger.py").is_file()
        assert (cand_repo / "tests" / "test_billing_ledger.py").is_file()
        assert not (cand_repo / "agent_history.json").exists()
        assert not (cand_repo / "GroundTruthIncident.json").exists()
        assert not any(p.name == "__pycache__" for p in cand_repo.rglob("*"))

        # 6. Clear agent history cleanly
        del_res = client.delete(f"/api/v1/organizer/assessments/{assessment_id}/agent/history")
        assert del_res.status_code == 200
        hist_after = client.get(f"/api/v1/organizer/assessments/{assessment_id}/agent/history")
        assert hist_after.json()["messages"] == []


def test_toolbox_blocks_writing_hidden_tests_into_candidate_workspace(tmp_path: Path) -> None:
    from app.organizer_agent.tools import StagedWorkspaceToolbox
    from app.schemas.assessment import AssessmentConfig

    repo_dir = tmp_path / "repo"
    gt_dir = tmp_path / "gt"
    repo_dir.mkdir(parents=True)
    gt_dir.mkdir(parents=True)

    assessment = AssessmentConfig(
        title="Isolation Guard Test",
        role_track="sde",
        task_type="BUG_FIX",
        repo_source_type="EMPTY_PROJECT",
        repo_source_ref="empty",
    )
    toolbox = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        assessment=assessment,
        allow_writes=True,
    )

    blocked = toolbox.write_file("test_hidden_verification.py", "def test_secret(): assert True\n")
    assert "error" in blocked
    assert not (repo_dir / "test_hidden_verification.py").exists()

    blocked_gt = toolbox.write_file("GroundTruthIncident.json", "{}")
    assert "error" in blocked_gt
    assert not (repo_dir / "GroundTruthIncident.json").exists()
