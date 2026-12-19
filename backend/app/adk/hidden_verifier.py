"""Plane A isolated runner for hidden_verification_suite/ against candidate patches."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.config import Settings
from app.logging_utils import get_logger
from app.schemas.incident import GroundTruthIncident, HiddenTestCommand
from app.schemas.verdict import HiddenTestResult

logger = get_logger("adk.hidden_verifier", plane="PLANE_A")


def _build_safe_runner_env(staging_dir: Path) -> dict[str, str]:
    """Construct a minimal, secret-free environment for hidden test execution."""
    env: dict[str, str] = {
        "PYTHONPATH": str(staging_dir),
        "PATH": os.environ.get("PATH", ""),
    }
    for safe_var in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP", "HOME", "LANG"):
        if safe_var in os.environ:
            env[safe_var] = os.environ[safe_var]
    return env


def _normalize_command(cmd: list[str]) -> list[str]:
    """Use the active Python interpreter when a hidden test command invokes 'python'."""
    if cmd and cmd[0] in {"python", "python3"}:
        return [sys.executable, *cmd[1:]]
    return list(cmd)


def _execute_single_command(
    spec: HiddenTestCommand,
    staging_dir: Path,
    env: dict[str, str],
) -> HiddenTestResult:
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            _normalize_command(spec.command),
            cwd=str(staging_dir),
            capture_output=True,
            text=True,
            shell=False,
            env=env,
            timeout=spec.timeout_seconds,
            check=False,
        )
        duration_ms = int((time.perf_counter() - start) * 1000)
        combined = f"{proc.stdout}\n{proc.stderr}".strip()[:4000]
        return HiddenTestResult(
            test_id=spec.test_id,
            passed=proc.returncode == 0,
            exit_code=proc.returncode,
            output_excerpt=combined,
            duration_ms=duration_ms,
            must_pass=spec.must_pass,
        )
    except subprocess.TimeoutExpired:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return HiddenTestResult(
            test_id=spec.test_id,
            passed=False,
            exit_code=124,
            output_excerpt=f"Hidden verification timed out after {spec.timeout_seconds}s",
            duration_ms=duration_ms,
            must_pass=spec.must_pass,
        )


def run_hidden_verification_suite(
    *,
    session_id: str,
    ground_truth: GroundTruthIncident,
    settings: Settings,
) -> list[HiddenTestResult]:
    """Stage candidate repo + Plane A hidden suite in a temp dir and execute all hidden checks."""
    workspace_repo = settings.workspace_repo_dir(session_id)
    hidden_suite_src = settings.ground_truth_dir(session_id) / "hidden_verification_suite"

    if not workspace_repo.is_dir():
        raise FileNotFoundError(f"Candidate workspace not found: {workspace_repo}")
    if not hidden_suite_src.is_dir():
        raise FileNotFoundError(f"Hidden verification suite not found: {hidden_suite_src}")

    results: list[HiddenTestResult] = []
    with tempfile.TemporaryDirectory(prefix=f"bf-verify-{session_id[:8]}-") as tmp:
        staging_repo = Path(tmp) / "repo"
        shutil.copytree(
            workspace_repo,
            staging_repo,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"),
        )
        shutil.copytree(hidden_suite_src, staging_repo / "hidden_verification_suite")

        env = _build_safe_runner_env(staging_repo)
        for cmd_spec in ground_truth.hidden_verification_commands:
            res = _execute_single_command(cmd_spec, staging_repo, env)
            results.append(res)
            logger.info(
                "Hidden test %s -> passed=%s (exit=%d, %dms)",
                res.test_id,
                res.passed,
                res.exit_code,
                res.duration_ms,
                extra={"session_id": session_id},
            )
    return results
