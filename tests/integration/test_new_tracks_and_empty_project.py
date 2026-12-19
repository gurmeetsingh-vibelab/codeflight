"""Integration tests for MLOps, AIOps, Greenfield tracks and EMPTY_PROJECT ingestion."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest
from app.chaos import inject_incident
from app.config import Settings
from app.ingestion import ingest_repository
from app.schemas.common import RoleTrack

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _safe_pytest_env(workspace_repo: Path) -> dict[str, str]:
    env = {
        "PYTHONPATH": str(workspace_repo),
        "PYTHONUTF8": "1",
        "PATH": subprocess.os.environ.get("PATH", ""),
    }
    for safe_win_var in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP"):
        if safe_win_var in subprocess.os.environ:
            env[safe_win_var] = subprocess.os.environ[safe_win_var]
    return env


def _assert_all_python_files_parse_cleanly(repo_dir: Path) -> None:
    """Enforce the Non-Trivial Defect Rule: injected defects must never be syntax errors."""
    py_files = [
        p
        for p in repo_dir.rglob("*.py")
        if ".git" not in p.parts and "__pycache__" not in p.parts
    ]
    assert py_files, f"Expected Python files inside {repo_dir}"
    for py_file in py_files:
        source = py_file.read_text(encoding="utf-8")
        ast.parse(source, filename=str(py_file))


@pytest.mark.parametrize("track", ["mlops", "aiops", "greenfield"])
def test_new_tracks_ingestion_non_syntax_chaos_isolation_and_hidden_suite(
    track: RoleTrack,
    tmp_path: Path,
) -> None:
    settings = Settings(
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
    )
    session_id = f"test-newtrack-{track}-001"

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
        task_type="NEW_PROJECT" if track == "greenfield" else "PIPELINE_FLOW_BUG",
        custom_instructions=f"Verify {track} acceptance criteria rigorously.",
    )
    assert provisioned.incident_commit_sha != baseline_sha
    assert provisioned.ground_truth_json_path.is_file()
    assert provisioned.hidden_suite_dir.is_dir()
    assert any(
        f"Verify {track} acceptance criteria rigorously." in c
        for c in provisioned.ground_truth.incident_ticket.acceptance_criteria
    )

    # 3. Verify non-syntax rule: all Python files in broken workspace parse cleanly
    _assert_all_python_files_parse_cleanly(workspace_repo)

    # 4. Verify strict Two-Plane isolation: Plane A artifacts are NOT inside Plane B workspace
    assert not provisioned.ground_truth_json_path.resolve().is_relative_to(workspace_repo.resolve())
    assert not provisioned.hidden_suite_dir.resolve().is_relative_to(workspace_repo.resolve())

    # 5. Run hidden verification suite against BROKEN incident-active -> MUST FAIL
    hidden_test_file = next(provisioned.hidden_suite_dir.glob("test_hidden_*.py"))
    env = _safe_pytest_env(workspace_repo)
    broken_run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(hidden_test_file)],
        cwd=str(workspace_repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    assert broken_run.returncode != 0, (
        f"Hidden suite unexpectedly PASSED on broken {track} incident!\n{broken_run.stdout}"
    )

    # 6. Checkout baseline-clean (canonical fix) -> hidden verification suite MUST PASS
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
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    assert fixed_run.returncode == 0, (
        f"Hidden suite FAILED on clean {track} baseline!\n{fixed_run.stdout}\n{fixed_run.stderr}"
    )


def test_empty_project_ingestion_isolation_and_greenfield_verification(tmp_path: Path) -> None:
    settings = Settings(
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
    )
    session_id = "test-empty-project-001"

    # 1. Ingest EMPTY_PROJECT -> creates clean README.md + .gitignore and commits baseline-clean
    workspace_repo, baseline_sha = ingest_repository(
        session_id=session_id,
        source_type="EMPTY_PROJECT",
        source_ref="",
        settings=settings,
    )
    assert workspace_repo.is_dir()
    assert len(baseline_sha) == 40
    assert (workspace_repo / "README.md").is_file()
    assert (workspace_repo / ".gitignore").is_file()
    top_entries = {p.name for p in workspace_repo.iterdir() if p.name != ".git"}
    assert top_entries == {"README.md", ".gitignore"}

    # 2. Inject greenfield exam on EMPTY_PROJECT -> Plane A ground truth + hidden suite
    provisioned = inject_incident(
        session_id=session_id,
        role_track="greenfield",
        workspace_repo_dir=workspace_repo,
        settings=settings,
        task_type="NEW_PROJECT",
        custom_instructions="Build starter_app/service.py from scratch.",
    )
    assert provisioned.ground_truth_json_path.is_file()
    assert provisioned.hidden_suite_dir.is_dir()
    assert not provisioned.ground_truth_json_path.resolve().is_relative_to(workspace_repo.resolve())
    assert not provisioned.hidden_suite_dir.resolve().is_relative_to(workspace_repo.resolve())

    # 3. Hidden suite MUST FAIL on empty project before candidate implements anything
    hidden_test_file = next(provisioned.hidden_suite_dir.glob("test_hidden_*.py"))
    env = _safe_pytest_env(workspace_repo)
    empty_run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(hidden_test_file)],
        cwd=str(workspace_repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    assert empty_run.returncode != 0, (
        f"Hidden suite unexpectedly PASSED on empty project!\n{empty_run.stdout}"
    )

    # 4. Simulate candidate implementing clean solution from scratch -> hidden suite MUST PASS
    (workspace_repo / "starter_app").mkdir(parents=True, exist_ok=True)
    (workspace_repo / "tests").mkdir(parents=True, exist_ok=True)
    for rel in ("starter_app/__init__.py", "starter_app/service.py", "tests/test_service.py"):
        src = PROJECT_ROOT / "templates" / "greenfield" / rel
        (workspace_repo / rel).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    implemented_run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(hidden_test_file)],
        cwd=str(workspace_repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=False,
    )
    assert implemented_run.returncode == 0, (
        f"Hidden suite FAILED after candidate greenfield implementation!\n"
        f"{implemented_run.stdout}\n{implemented_run.stderr}"
    )
