"""Security & API tests: EVAL_MODE 403 enforcement, path jail escape prevention, PTY env scrubbing, and E2E API flow."""

from __future__ import annotations

import os
from pathlib import Path

from app.config import Settings
from app.main import create_app
from app.terminal import build_scrubbed_pty_env
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key=None,
        antigravity_api_key=None,
    )
    return TestClient(create_app(settings))


def test_pty_env_scrubber_strips_all_plane_a_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-gemini-123")
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", "secret-agy-456")
    monkeypatch.setenv("GOOGLE_API_KEY", "secret-google-789")
    monkeypatch.setenv("DATABASE_PASSWORD", "super-secret-db")

    scrubbed = build_scrubbed_pty_env(tmp_path / "repo", "sess-sec-1")
    assert "GEMINI_API_KEY" not in scrubbed
    assert "ANTIGRAVITY_API_KEY" not in scrubbed
    assert "GOOGLE_API_KEY" not in scrubbed
    assert "DATABASE_PASSWORD" not in scrubbed
    assert scrubbed["BUGFORGE_PLANE"] == "PLANE_B"
    assert os.environ.get("GEMINI_API_KEY") == "secret-gemini-123"


def test_eval_mode_403_matrix_and_path_jail_and_budget(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Health check
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # Create EVAL_MODE session with prompt budget = 1
        created = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "security",
                "mode": "EVAL_MODE",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "security",
                "ai_prompt_budget": 1,
            },
        )
        assert created.status_code == 201
        session_id = created.json()["session"]["session_id"]

        # 1. EVAL_MODE 403 enforcement matrix (fail-closed middleware)
        assert client.post(f"/api/v1/sessions/{session_id}/coach/hint", json={"level": 1}).status_code == 403
        assert client.get(f"/api/v1/sessions/{session_id}/coach/observer-log").status_code == 403
        assert client.get(f"/api/v1/sessions/{session_id}/ground-truth").status_code == 403

        # 2. Path jail blocks traversal out of Plane B & .git metadata access
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": "../../control/GroundTruthIncident.json"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": ".git/config"},
            ).status_code
            == 403
        )

        # 3. Legitimate Plane B read works and emits telemetry
        ok_read = client.get(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "vault/documents.py"},
        )
        assert ok_read.status_code == 200
        assert "DocumentStore" in ok_read.json()["content"]

        # 4. AI Harness budget enforcement (1st prompt -> 200, 2nd prompt -> 429)
        p1 = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={"prompt_text": "Check tenant isolation in vault/documents.py", "referenced_files": ["vault/documents.py"]},
        )
        assert p1.status_code == 200
        p2 = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={"prompt_text": "Another prompt exceeding budget"},
        )
        assert p2.status_code == 429

        # 5. Submit & fetch scorecard (prep_debrief strictly redacted)
        sub = client.post(f"/api/v1/sessions/{session_id}/submit")
        assert sub.status_code == 200
        verdict = client.get(f"/api/v1/sessions/{session_id}/verdict")
        assert verdict.status_code == 200
        assert verdict.json()["prep_debrief"] is None
        scorecard = client.get(f"/api/v1/sessions/{session_id}/scorecard")
        assert scorecard.status_code == 200
        assert len(scorecard.json()["judge_deliberations"]) == 3


def test_prep_mode_allows_hints_observer_log_and_post_submit_ground_truth(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        created = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "devops",
                "mode": "PREP_MODE",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "devops",
            },
        )
        assert created.status_code == 201
        session_id = created.json()["session"]["session_id"]

        hint = client.post(f"/api/v1/sessions/{session_id}/coach/hint", json={"level": 1})
        assert hint.status_code == 200
        assert hint.json()["hint_level"] == 1

        obs = client.get(f"/api/v1/sessions/{session_id}/coach/observer-log")
        assert obs.status_code == 200

        # Ground truth locked until submission in PREP_MODE
        assert client.get(f"/api/v1/sessions/{session_id}/ground-truth").status_code == 409

        # After submission, ground truth unlocks
        assert client.post(f"/api/v1/sessions/{session_id}/submit").status_code == 200
        gt = client.get(f"/api/v1/sessions/{session_id}/ground-truth")
        assert gt.status_code == 200
        assert gt.json()["role_track"] == "devops"

        # Completed session MUST reject further file edits with 410 Gone
        post_submit_edit = client.put(
            f"/api/v1/sessions/{session_id}/files/content",
            json={"path": "README.md", "content": "post-submit tampering"},
        )
        assert post_submit_edit.status_code == 410


def test_hardened_path_jail_blocks_nested_dotgit_and_pty_rejects_raw_aiza_key(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify nested .git traversal fails closed, raw AIza keys never enter PTY, and subprocess env is scrubbed."""
    from app.adk.hidden_verifier import _copy_workspace_without_escaping_symlinks
    from app.terminal.env_scrubber import build_safe_subprocess_env

    # 1. PTY env scrubber MUST refuse raw AIza... keys (defense-in-depth)
    raw_key_env = build_scrubbed_pty_env(
        tmp_path / "repo",
        "sess-raw-key",
        candidate_api_key="AIzaSy-RAW-ORGANIZER-SECRET-KEY",
    )
    assert "CANDIDATE_GEMINI_API_KEY" not in raw_key_env

    # 2. Safe subprocess env (used by Organizer workspace test runner) strips Plane A secrets
    monkeypatch.setenv("GEMINI_API_KEY", "plane-a-gemini-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "plane-a-google-secret")
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", "plane-a-agy-secret")
    safe_env = build_safe_subprocess_env(tmp_path / "repo")
    assert "GEMINI_API_KEY" not in safe_env
    assert "GOOGLE_API_KEY" not in safe_env
    assert "ANTIGRAVITY_API_KEY" not in safe_env

    # 3. Path jail blocks nested/relative .git bypasses (`sub/../.git/config`, `./.git/hooks/pre-commit`)
    with _make_client(tmp_path) as client:
        created = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "sde",
                "mode": "EVAL_MODE",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
            },
        )
        assert created.status_code == 201
        sid = created.json()["session"]["session_id"]

        for bypass_path in (
            "fulfillment/../.git/config",
            "./.git/config",
            "a/b/../../.git/hooks/pre-commit",
        ):
            r_get = client.get(f"/api/v1/sessions/{sid}/files/content", params={"path": bypass_path})
            assert r_get.status_code == 403, f"Expected 403 reading {bypass_path!r}, got {r_get.status_code}"
            r_put = client.put(
                f"/api/v1/sessions/{sid}/files/content",
                json={"path": bypass_path, "content": "pwned"},
            )
            assert r_put.status_code == 403, f"Expected 403 writing {bypass_path!r}, got {r_put.status_code}"

    # 4. Hidden verifier workspace copy skips escaping symlinks pointing outside workspace
    src = tmp_path / "cand_repo"
    dst = tmp_path / "staged_repo"
    secret = tmp_path / "plane_a_secret.txt"
    src.mkdir()
    (src / "ok.py").write_text("x = 1\n", encoding="utf-8")
    secret.write_text("TOP_SECRET_GROUND_TRUTH", encoding="utf-8")
    link_path = src / "escape.txt"
    try:
        link_path.symlink_to(secret)
        created_symlink = True
    except OSError:
        created_symlink = False

    _copy_workspace_without_escaping_symlinks(src, dst)
    assert (dst / "ok.py").is_file()
    if created_symlink:
        assert not (dst / "escape.txt").exists()
