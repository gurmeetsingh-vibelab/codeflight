"""Integration tests verifying all 4 role tracks: ingestion, chaos injection, Plane A isolation, and hidden tests."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from app.chaos import inject_incident
from app.config import Settings
from app.ingestion import ingest_repository
from app.schemas.common import RoleTrack

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("track", ["sde", "devops", "security", "qa"])
def test_full_track_ingestion_chaos_isolation_and_hidden_suite(
    track: RoleTrack,
    tmp_path: Path,
) -> None:
    settings = Settings(
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
    )
    session_id = f"test-{track}-001"

    # 1. Ingest clean template -> baseline-clean
    workspace_repo, baseline_sha = ingest_repository(
        session_id=session_id,
        source_type="TEMPLATE",
        source_ref=track,
        settings=settings,
    )
    assert workspace_repo.is_dir()
    assert len(baseline_sha) == 40

    # 2. Inject non-syntax incident -> incident-active + Plane A ground truth
    provisioned = inject_incident(
        session_id=session_id,
        role_track=track,
        workspace_repo_dir=workspace_repo,
        settings=settings,
    )
    assert provisioned.incident_commit_sha != baseline_sha
    assert provisioned.ground_truth_json_path.is_file()
    assert provisioned.hidden_suite_dir.is_dir()

    # 3. Verify strict Two-Plane isolation: Plane A artifacts are NOT inside Plane B workspace
    assert not provisioned.ground_truth_json_path.resolve().is_relative_to(workspace_repo.resolve())
    assert not provisioned.hidden_suite_dir.resolve().is_relative_to(workspace_repo.resolve())

    # 4. Run hidden verification suite against BROKEN incident-active -> MUST FAIL
    hidden_test_file = next(provisioned.hidden_suite_dir.glob("test_hidden_*.py"))
    env = {
        "PYTHONPATH": str(workspace_repo),
        "PATH": subprocess.os.environ.get("PATH", ""),
    }
    for safe_win_var in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP"):
        if safe_win_var in subprocess.os.environ:
            env[safe_win_var] = subprocess.os.environ[safe_win_var]
    broken_run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(hidden_test_file)],
        cwd=str(workspace_repo),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert broken_run.returncode != 0, (
        f"Hidden suite unexpectedly PASSED on broken {track} incident!\n{broken_run.stdout}"
    )

    # 5. Checkout baseline-clean (canonical fix) -> hidden verification suite MUST PASS
    subprocess.run(
        ["git", "checkout", baseline_sha],
        cwd=str(workspace_repo),
        check=True,
        capture_output=True,
    )
    fixed_run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(hidden_test_file)],
        cwd=str(workspace_repo),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert fixed_run.returncode == 0, (
        f"Hidden suite FAILED on clean {track} baseline!\n{fixed_run.stdout}\n{fixed_run.stderr}"
    )
