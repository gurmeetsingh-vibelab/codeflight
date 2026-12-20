"""Safe git checkpoint operations (shell=False, credential stripping)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path


class GitOperationError(RuntimeError):
    """Raised when a git subprocess fails."""


def _run_git(args: list[str], cwd: Path, timeout: int = 30) -> str:
    """Execute git with an explicit argument list (never shell=True).

    Passes `-c safe.directory=*` so Plane A (`root`) can safely inspect diffs inside
    Plane B candidate repositories owned by unprivileged OS user `sandbox` (UID 1001)
    on Cloud Run Linux without triggering Git 2.35+ dubious-ownership errors (exit 128).
    """
    result = subprocess.run(
        ["git", "-c", "safe.directory=*", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        shell=False,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        raise GitOperationError(
            f"git {' '.join(args)} failed (code {result.returncode}): {result.stderr.strip()}"
        )
    return result.stdout.strip()


def remove_tree_safely(target: Path) -> None:
    """Recursively remove a directory tree, clearing Windows read-only bits first."""
    if not target.exists():
        return
    for attempt in range(4):
        for walk_root, dirs, files in os.walk(target):
            for name in (*dirs, *files):
                item = Path(walk_root) / name
                try:
                    os.chmod(item, item.stat().st_mode | stat.S_IWRITE)
                except OSError:
                    pass
        try:
            shutil.rmtree(target, ignore_errors=False)
            return
        except PermissionError:
            if attempt == 3:
                raise
            time.sleep(0.08 * (attempt + 1))


def copy_git_repo_safely(src: Path, dst: Path) -> None:
    """Copy a staged git repository verbatim (preserving .git commits) without following symlinks."""
    remove_tree_safely(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        src,
        dst,
        symlinks=False,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
    )


def strip_existing_git_metadata(repo_dir: Path) -> None:
    """Remove any inherited .git directory so remote credentials/history never leak."""
    git_dir = repo_dir / ".git"
    if git_dir.exists():
        remove_tree_safely(git_dir)


def initialize_clean_baseline(repo_dir: Path) -> str:
    """Initialize a fresh local git repo and commit the clean baseline."""
    strip_existing_git_metadata(repo_dir)
    _run_git(["init", "-b", "main"], cwd=repo_dir)
    _run_git(["config", "user.name", "CodeFlight Platform"], cwd=repo_dir)
    _run_git(["config", "user.email", "platform@codeflight.local"], cwd=repo_dir)
    return commit_checkpoint(repo_dir, message="baseline-clean")


_EPHEMERAL_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"})
_EPHEMERAL_SUFFIXES = (".pyc", ".pyo", ".pyd")


def is_ephemeral_artifact_path(rel_path: str) -> bool:
    """Return True for bytecode/cache paths that must never pollute git diffs or editor trees."""
    norm = (rel_path or "").replace("\\", "/").strip()
    parts = [p for p in norm.split("/") if p]
    if any(p in _EPHEMERAL_DIRS for p in parts):
        return True
    return norm.lower().endswith(_EPHEMERAL_SUFFIXES)


def cleanup_ephemeral_build_artifacts(repo_dir: Path) -> None:
    """Remove Python bytecode and pytest cache folders so they are never committed into git."""
    if not repo_dir.is_dir():
        return
    for item in list(repo_dir.rglob("*")):
        if ".git" in item.parts:
            continue
        if item.is_dir() and item.name in _EPHEMERAL_DIRS:
            remove_tree_safely(item)
        elif item.is_file() and item.suffix.lower() in _EPHEMERAL_SUFFIXES:
            try:
                item.unlink(missing_ok=True)
            except OSError:
                pass


def commit_checkpoint(repo_dir: Path, message: str) -> str:
    """Stage all files (excluding Python bytecode/caches) and create a checkpoint commit."""
    cleanup_ephemeral_build_artifacts(repo_dir)
    _run_git(["add", "-A"], cwd=repo_dir)
    status = _run_git(["status", "--porcelain"], cwd=repo_dir)
    if status:
        _run_git(["commit", "-m", message], cwd=repo_dir)
    else:
        _run_git(["commit", "--allow-empty", "-m", message], cwd=repo_dir)
    return _run_git(["rev-parse", "HEAD"], cwd=repo_dir)


def has_uncommitted_changes(repo_dir: Path) -> bool:
    """Return True if the git working tree has uncommitted or untracked changes."""
    if not (repo_dir / ".git").is_dir():
        return True
    return bool(_run_git(["status", "--porcelain"], cwd=repo_dir))


def get_commit_sha(repo_dir: Path, rev: str = "HEAD") -> str | None:
    """Resolve a git revision to a full commit SHA, or None if unavailable."""
    if not (repo_dir / ".git").is_dir():
        return None
    result = subprocess.run(
        ["git", "-c", "safe.directory=*", "rev-parse", "--verify", rev],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def get_unified_diff(repo_dir: Path, base_ref: str = "HEAD") -> str:
    """Return the unified diff of working tree changes against base_ref."""
    return _run_git(["diff", base_ref], cwd=repo_dir)


def get_commit_diff(
    repo_dir: Path, base_ref: str = "HEAD~1", head_ref: str = "HEAD"
) -> tuple[str, list[str]]:
    """Return (unified_diff, files_changed) between two commits, excluding ephemeral caches."""
    if get_commit_sha(repo_dir, base_ref) is None or get_commit_sha(repo_dir, head_ref) is None:
        return "", []
    names_raw = _run_git(["diff", "--name-only", base_ref, head_ref], cwd=repo_dir)
    files_changed = [
        line.strip()
        for line in names_raw.splitlines()
        if line.strip() and not is_ephemeral_artifact_path(line.strip())
    ]
    if not files_changed:
        return "", []
    diff_text = _run_git(["diff", base_ref, head_ref, "--", *files_changed], cwd=repo_dir)
    return diff_text, files_changed


def reset_to_baseline_commit(repo_dir: Path, message: str = "baseline-clean") -> str | None:
    """Reset repository to the latest commit matching message and clean untracked files."""
    if not (repo_dir / ".git").is_dir():
        return None
    result = subprocess.run(
        ["git", "log", f"--grep=^{message}$", "--format=%H", "-n", "1"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
        check=False,
    )
    sha = result.stdout.strip() if result.returncode == 0 else ""
    if not sha:
        return None
    _run_git(["reset", "--hard", sha], cwd=repo_dir)
    _run_git(["clean", "-fd"], cwd=repo_dir)
    return sha
