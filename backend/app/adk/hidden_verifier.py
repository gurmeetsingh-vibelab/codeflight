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
from app.terminal.sandbox_posix import (
    posix_subprocess_sandbox_kwargs,
    prepare_sandbox_dir,
)

logger = get_logger("adk.hidden_verifier", plane="PLANE_A")


def _copy_workspace_without_escaping_symlinks(src_root: Path, dst_root: Path) -> None:
    """Copy candidate workspace into staging while rejecting/skipping any symlink escape."""
    resolved_root = src_root.resolve()
    ignored_dirs = {".git", "__pycache__", ".pytest_cache"}
    dst_root.mkdir(parents=True, exist_ok=True)

    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        current = Path(dirpath)
        rel_dir = current.relative_to(resolved_root)
        # Prune ignored directories and any symlinked directories
        kept_dirs: list[str] = []
        for d in dirnames:
            if d in ignored_dirs:
                continue
            cand_dir = current / d
            if cand_dir.is_symlink():
                logger.warning("Skipping symlink directory during hidden verification: %s", rel_dir / d)
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        target_dir = dst_root / rel_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        for fname in filenames:
            src_file = current / fname
            if src_file.is_symlink():
                try:
                    target = src_file.resolve()
                    if not target.is_relative_to(resolved_root):
                        logger.warning(
                            "Blocked escaping symlink during hidden verification: %s -> %s",
                            rel_dir / fname,
                            target,
                        )
                        continue
                except OSError:
                    continue
                if not target.is_file():
                    continue
                shutil.copy2(target, target_dir / fname)
            elif src_file.is_file():
                shutil.copy2(src_file, target_dir / fname)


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
    """Use active Python interpreter for python/pytest and resolve PATH binaries safely."""
    if not cmd:
        return []
    head = cmd[0]
    if head in {"python", "python3"}:
        return [sys.executable, "-B", *cmd[1:]]
    if head == "pytest":
        return [sys.executable, "-B", "-m", "pytest", *cmd[1:]]
    resolved = shutil.which(head)
    return [resolved or head, *cmd[1:]]


def _execute_single_command(
    spec: HiddenTestCommand,
    staging_dir: Path,
    env: dict[str, str],
) -> HiddenTestResult:
    start = time.perf_counter()
    sandbox_kwargs = posix_subprocess_sandbox_kwargs()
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
            **sandbox_kwargs,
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
    except FileNotFoundError:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return HiddenTestResult(
            test_id=spec.test_id,
            passed=False,
            exit_code=127,
            output_excerpt=(
                f"Runtime executable '{spec.command[0]}' not found on evaluation host."
            ),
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

    if not workspace_repo.is_dir() or not hidden_suite_src.is_dir():
        missing_label = (
            "Candidate workspace directory" if not workspace_repo.is_dir() else "Hidden verification suite"
        )
        logger.warning(
            "%s missing during submission verification for session=%s (likely container redeploy)",
            missing_label,
            session_id,
            extra={"session_id": session_id},
        )
        return [
            HiddenTestResult(
                test_id=cmd_spec.test_id,
                passed=False,
                exit_code=1,
                output_excerpt=(
                    f"{missing_label} was unavailable on the active instance during submission "
                    "(for example after a mid-session container restart)."
                ),
                duration_ms=0,
                must_pass=cmd_spec.must_pass,
            )
            for cmd_spec in ground_truth.hidden_verification_commands
        ]

    results: list[HiddenTestResult] = []
    with tempfile.TemporaryDirectory(prefix=f"bf-verify-{session_id[:8]}-") as tmp:
        tmp_path = Path(tmp)
        staging_repo = tmp_path / "repo"
        _copy_workspace_without_escaping_symlinks(workspace_repo, staging_repo)
        shutil.copytree(hidden_suite_src, staging_repo / "hidden_verification_suite", symlinks=False)
        prepare_sandbox_dir(tmp_path, mode=0o700)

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
