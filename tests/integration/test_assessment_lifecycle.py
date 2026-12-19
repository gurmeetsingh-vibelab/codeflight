"""End-to-end integration tests for Assessment & Session Lifecycle, Upload Normalization, and Cascade Delete."""

from __future__ import annotations

import io
import sqlite3
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key="",
        antigravity_api_key="",
    )


def _collect_tree_paths(nodes: list[dict[str, object]]) -> set[str]:
    paths: set[str] = set()
    for node in nodes:
        paths.add(str(node["path"]))
        children = node.get("children")
        if isinstance(children, list):
            paths.update(_collect_tree_paths(children))
    return paths


def _parse_iso_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _count_rows(db_path: Path, table: str, column: str, value: str) -> int:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE {column} = ?",
            (value,),
        ).fetchone()
    return int(row[0]) if row else 0


def test_folder_and_zip_upload_wrapper_stripping_and_clear_stage(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Upload Wrapper Stripping Assessment",
                "organization_name": "BugForge QA",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "UPLOADED_FOLDER",
                "repo_source_ref": "",
                "time_limit_minutes": 60,
            },
        )
        assert create_res.status_code == 201
        assessment_id = create_res.json()["assessment"]["assessment_id"]

        # 1. Single redundant top-level wrapper folder is stripped on multi-file upload
        single_wrapper_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
            files=[
                ("files", ("app.py", b"def value() -> int:\n    return 42\n", "text/x-python")),
                (
                    "files",
                    (
                        "test_app.py",
                        b"from app import value\n\ndef test_value():\n    assert value() == 42\n",
                        "text/x-python",
                    ),
                ),
            ],
            data={"relative_paths": ["my_project/app.py", "my_project/tests/test_app.py"]},
        )
        assert single_wrapper_res.status_code == 200
        body = single_wrapper_res.json()
        assert body["staged_ready"] is True
        assert body["file_count"] == 2
        tree_paths = _collect_tree_paths(body["tree"])
        assert "app.py" in tree_paths
        assert "tests/test_app.py" in tree_paths
        assert "my_project" not in tree_paths
        assert "my_project/app.py" not in tree_paths

        read_app = client.get(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
            params={"path": "app.py"},
        )
        assert read_app.status_code == 200
        assert "return 42" in read_app.json()["content"]
        assert (
            client.get(
                f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
                params={"path": "my_project/app.py"},
            ).status_code
            == 404
        )

        # 2. Single redundant wrapper folder inside a .zip archive is also stripped
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr("wrapped-repo/app.py", "def zipped() -> bool:\n    return True\n")
            zf.writestr("wrapped-repo/tests/test_app.py", "def test_zipped():\n    assert True\n")
        zip_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
            files=[("files", ("wrapped-repo.zip", zip_buf.getvalue(), "application/zip"))],
        )
        assert zip_res.status_code == 200
        zip_paths = _collect_tree_paths(zip_res.json()["tree"])
        assert "app.py" in zip_paths
        assert "tests/test_app.py" in zip_paths
        assert "wrapped-repo" not in zip_paths

        # 3. Multi-root uploads preserve their top-level folders untouched
        multi_root_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
            files=[
                ("files", ("main.py", b"def run() -> str:\n    return 'ok'\n", "text/x-python")),
                (
                    "files",
                    (
                        "test_main.py",
                        b"from app.main import run\n\ndef test_run():\n    assert run() == 'ok'\n",
                        "text/x-python",
                    ),
                ),
            ],
            data={"relative_paths": ["app/main.py", "tests/test_main.py"]},
        )
        assert multi_root_res.status_code == 200
        multi_paths = _collect_tree_paths(multi_root_res.json()["tree"])
        assert "app/main.py" in multi_paths
        assert "tests/test_main.py" in multi_paths
        assert "main.py" not in multi_paths

        # 4. DELETE /stage clears staged files & resets staged_ready=False
        staged_dir = settings.plane_a_root / "assessments" / assessment_id
        assert staged_dir.is_dir()

        clear_res = client.delete(f"/api/v1/organizer/assessments/{assessment_id}/stage")
        assert clear_res.status_code == 200
        clear_body = clear_res.json()
        assert clear_body["cleared"] is True
        assert clear_body["staged_ready"] is False
        assert clear_body["scenario_injected"] is False
        assert clear_body["tree"] == []
        assert not staged_dir.exists()

        files_after = client.get(f"/api/v1/organizer/assessments/{assessment_id}/workspace/files")
        assert files_after.status_code == 200
        assert files_after.json()["staged_ready"] is False
        assert files_after.json()["tree"] == []

        assessments_res = client.get("/api/v1/organizer/assessments")
        assert assessments_res.status_code == 200
        matched = next(
            a for a in assessments_res.json()["assessments"] if a["assessment_id"] == assessment_id
        )
        assert matched["staged_ready"] is False
        assert matched["scenario_injected"] is False


def test_assessment_stop_and_restart_lifecycle(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Lifecycle Stop & Restart Exam",
                "organization_name": "Acme Corp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 60,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]
        assert assessment["status"] == "ACTIVE"

        # Candidate 1 joins while assessment is ACTIVE
        join_1 = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Ada Lovelace", "candidate_email": "ada@acme.dev"},
        )
        assert join_1.status_code == 201
        session_1_id = join_1.json()["session"]["session_id"]
        assert join_1.json()["session"]["status"] == "ACTIVE"

        # Stop assessment -> status=STOPPED, active sessions EXPIRED, new joins return 403
        stop_res = client.post(f"/api/v1/organizer/assessments/{assessment_id}/stop")
        assert stop_res.status_code == 200
        stop_body = stop_res.json()
        assert stop_body["assessment"]["status"] == "STOPPED"
        assert stop_body["stopped_sessions"] == 1

        s1_stopped = client.get(f"/api/v1/sessions/{session_1_id}")
        assert s1_stopped.status_code == 200
        assert s1_stopped.json()["session"]["status"] == "EXPIRED"
        assert s1_stopped.json()["remaining_seconds"] == 0
        stopped_expires_at = _parse_iso_utc(s1_stopped.json()["session"]["expires_at"])

        blocked_join = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Grace Hopper", "candidate_email": "grace@acme.dev"},
        )
        assert blocked_join.status_code == 403
        assert "stopped" in blocked_join.json()["detail"].lower()

        # Restart assessment with 90m limit and reopen_stopped_sessions=True
        before_restart = datetime.now(UTC)
        restart_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/restart",
            json={"time_limit_minutes": 90, "reopen_stopped_sessions": True},
        )
        assert restart_res.status_code == 200
        restart_body = restart_res.json()
        assert restart_body["assessment"]["status"] == "ACTIVE"
        assert restart_body["assessment"]["time_limit_minutes"] == 90
        assert restart_body["restarted_sessions"] == 1

        # Candidate 1 session reopened with updated time limit & expires_at
        s1_reopened = client.get(f"/api/v1/sessions/{session_1_id}")
        assert s1_reopened.status_code == 200
        s1_data = s1_reopened.json()["session"]
        assert s1_data["status"] == "ACTIVE"
        assert s1_data["time_limit_minutes"] == 90
        reopened_expires_at = _parse_iso_utc(s1_data["expires_at"])
        assert reopened_expires_at > stopped_expires_at
        assert reopened_expires_at >= before_restart + timedelta(minutes=88)

        # Candidate joins are re-enabled and inherit the new 90m time limit
        join_2 = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Grace Hopper", "candidate_email": "grace@acme.dev"},
        )
        assert join_2.status_code == 201
        assert join_2.json()["session"]["status"] == "ACTIVE"
        assert join_2.json()["session"]["time_limit_minutes"] == 90


def test_individual_session_stop_and_restart_including_10m_timer(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Individual Session Controls",
                "organization_name": "Acme Corp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 60,
            },
        )
        assert create_res.status_code == 201
        invite_code = create_res.json()["assessment"]["invite_code"]

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Linus Torvalds", "candidate_email": "linus@kernel.org"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]

        # 1. Stop individual session
        stop_res = client.post(f"/api/v1/organizer/sessions/{session_id}/stop")
        assert stop_res.status_code == 200
        assert stop_res.json()["session"]["status"] == "EXPIRED"
        stopped_expiry = _parse_iso_utc(stop_res.json()["session"]["expires_at"])

        # 2. Restart individual session with 45 minutes
        before_45 = datetime.now(UTC)
        restart_45 = client.post(
            f"/api/v1/organizer/sessions/{session_id}/restart",
            json={"time_limit_minutes": 45},
        )
        assert restart_45.status_code == 200
        s45 = restart_45.json()["session"]
        assert s45["status"] == "ACTIVE"
        assert s45["time_limit_minutes"] == 45
        expiry_45 = _parse_iso_utc(s45["expires_at"])
        assert expiry_45 > stopped_expiry
        assert expiry_45 >= before_45 + timedelta(minutes=43)

        # Verify persisted reload from SQLite
        reloaded_45 = client.get(f"/api/v1/sessions/{session_id}")
        assert reloaded_45.status_code == 200
        assert reloaded_45.json()["session"]["time_limit_minutes"] == 45
        assert reloaded_45.json()["session"]["status"] == "ACTIVE"

        # 3. Restart individual session with 10 minutes (verifies widened ge=5..le=300 on SessionConfig)
        before_10 = datetime.now(UTC)
        restart_10 = client.post(
            f"/api/v1/organizer/sessions/{session_id}/restart",
            json={"time_limit_minutes": 10},
        )
        assert restart_10.status_code == 200
        s10 = restart_10.json()["session"]
        assert s10["status"] == "ACTIVE"
        assert s10["time_limit_minutes"] == 10
        expiry_10 = _parse_iso_utc(s10["expires_at"])
        assert before_10 + timedelta(minutes=8) <= expiry_10 <= before_10 + timedelta(minutes=12)

        # Verify reloading 10-minute session from SQLite succeeds cleanly across endpoints
        reloaded_10 = client.get(f"/api/v1/sessions/{session_id}")
        assert reloaded_10.status_code == 200
        assert reloaded_10.json()["session"]["time_limit_minutes"] == 10
        assert 480 <= reloaded_10.json()["remaining_seconds"] <= 600

        subs_res = client.get("/api/v1/organizer/submissions")
        assert subs_res.status_code == 200
        row = next(r for r in subs_res.json()["submissions"] if r["session_id"] == session_id)
        assert row["time_limit_minutes"] == 10
        assert row["status"] == "ACTIVE"


def test_delete_session_removes_db_records_and_plane_directories(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Session Delete Cleanup",
                "organization_name": "Acme Corp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 45,
            },
        )
        assert create_res.status_code == 201
        invite_code = create_res.json()["assessment"]["invite_code"]

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Margaret Hamilton", "candidate_email": "margaret@nasa.gov"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]

        # Generate trajectory events and a Jury verdict
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": "fulfillment/inventory.py"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/sessions/{session_id}/hypothesis",
                json={
                    "hypothesis_text": "Lock scope and cache invalidation defect in inventory service.",
                    "suspected_files": ["fulfillment/inventory.py"],
                    "supporting_evidence": [],
                },
            ).status_code
            == 200
        )
        submit_res = client.post(f"/api/v1/sessions/{session_id}/submit")
        assert submit_res.status_code == 200

        control_dir = settings.control_session_dir(session_id)
        workspace_dir = settings.workspace_session_dir(session_id)
        assert control_dir.is_dir()
        assert workspace_dir.is_dir()
        assert _count_rows(settings.sqlite_db_path, "sessions", "session_id", session_id) == 1
        assert _count_rows(settings.sqlite_db_path, "trajectory_events", "session_id", session_id) >= 2
        assert _count_rows(settings.sqlite_db_path, "verdicts", "session_id", session_id) == 1

        # Delete the session
        del_res = client.delete(f"/api/v1/organizer/sessions/{session_id}")
        assert del_res.status_code == 200
        assert del_res.json() == {"deleted": True, "session_id": session_id}

        # Subsequent GETs & repeat DELETE return 404
        assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404
        assert client.get(f"/api/v1/sessions/{session_id}/verdict").status_code == 404
        assert client.get(f"/api/v1/organizer/sessions/{session_id}/report").status_code == 404
        assert client.delete(f"/api/v1/organizer/sessions/{session_id}").status_code == 404

        # SQLite rows and Plane A/B directories are completely cleaned up
        assert _count_rows(settings.sqlite_db_path, "sessions", "session_id", session_id) == 0
        assert _count_rows(settings.sqlite_db_path, "trajectory_events", "session_id", session_id) == 0
        assert _count_rows(settings.sqlite_db_path, "verdicts", "session_id", session_id) == 0
        assert not control_dir.exists()
        assert not workspace_dir.exists()


def test_delete_assessment_cascade_removes_staged_dir_and_linked_sessions(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        # Target assessment A with staged files and 2 candidate sessions
        create_a = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Cascade Delete Target Assessment",
                "organization_name": "Acme Corp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "UPLOADED_FOLDER",
                "repo_source_ref": "",
                "time_limit_minutes": 45,
            },
        )
        assert create_a.status_code == 201
        assessment_a = create_a.json()["assessment"]
        assessment_a_id = assessment_a["assessment_id"]
        invite_a = assessment_a["invite_code"]

        upload_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_a_id}/stage/upload",
            files=[
                ("files", ("app.py", b"def ping() -> str:\n    return 'pong'\n", "text/x-python")),
                ("files", ("README.md", b"# Cascade Target\n", "text/markdown")),
            ],
            data={"relative_paths": ["pkg/app.py", "pkg/README.md"]},
        )
        assert upload_res.status_code == 200

        join_a1 = client.post(
            f"/api/v1/organizer/assessments/{invite_a}/join",
            json={"candidate_name": "Candidate One", "candidate_email": "one@acme.dev"},
        )
        assert join_a1.status_code == 201
        session_a1_id = join_a1.json()["session"]["session_id"]

        join_a2 = client.post(
            f"/api/v1/organizer/assessments/{invite_a}/join",
            json={"candidate_name": "Candidate Two", "candidate_email": "two@acme.dev"},
        )
        assert join_a2.status_code == 201
        session_a2_id = join_a2.json()["session"]["session_id"]

        # Unrelated assessment B + 1 session (must NOT be touched)
        create_b = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Unrelated Preserved Assessment",
                "organization_name": "Beta Labs",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 45,
            },
        )
        assert create_b.status_code == 201
        assessment_b_id = create_b.json()["assessment"]["assessment_id"]
        invite_b = create_b.json()["assessment"]["invite_code"]

        join_b1 = client.post(
            f"/api/v1/organizer/assessments/{invite_b}/join",
            json={"candidate_name": "Preserved Candidate", "candidate_email": "keep@beta.dev"},
        )
        assert join_b1.status_code == 201
        session_b1_id = join_b1.json()["session"]["session_id"]

        # Verify target artifacts exist before delete
        staged_a_dir = settings.plane_a_root / "assessments" / assessment_a_id
        assert staged_a_dir.is_dir()
        for sid in (session_a1_id, session_a2_id):
            assert settings.control_session_dir(sid).is_dir()
            assert settings.workspace_session_dir(sid).is_dir()

        # Cascade-delete assessment A
        del_res = client.delete(
            f"/api/v1/organizer/assessments/{assessment_a_id}",
            params={"cascade_sessions": "true"},
        )
        assert del_res.status_code == 200
        assert del_res.json() == {
            "deleted": True,
            "assessment_id": assessment_a_id,
            "deleted_sessions": 2,
        }

        # Target assessment, staged directory, and linked sessions are completely removed
        assert not staged_a_dir.exists()
        assert _count_rows(settings.sqlite_db_path, "assessments", "assessment_id", assessment_a_id) == 0
        assert (
            client.post(
                f"/api/v1/organizer/assessments/{invite_a}/join",
                json={"candidate_name": "Late Joiner", "candidate_email": "late@acme.dev"},
            ).status_code
            == 404
        )
        assert client.delete(f"/api/v1/organizer/assessments/{assessment_a_id}").status_code == 404

        for sid in (session_a1_id, session_a2_id):
            assert client.get(f"/api/v1/sessions/{sid}").status_code == 404
            assert _count_rows(settings.sqlite_db_path, "sessions", "session_id", sid) == 0
            assert _count_rows(settings.sqlite_db_path, "trajectory_events", "session_id", sid) == 0
            assert _count_rows(settings.sqlite_db_path, "verdicts", "session_id", sid) == 0
            assert not settings.control_session_dir(sid).exists()
            assert not settings.workspace_session_dir(sid).exists()

        # Unrelated assessment B and its candidate session remain completely intact
        remaining_ids = {
            a["assessment_id"] for a in client.get("/api/v1/organizer/assessments").json()["assessments"]
        }
        assert assessment_a_id not in remaining_ids
        assert assessment_b_id in remaining_ids
        assert client.get(f"/api/v1/sessions/{session_b1_id}").status_code == 200
        assert settings.control_session_dir(session_b1_id).is_dir()
        assert settings.workspace_session_dir(session_b1_id).is_dir()
