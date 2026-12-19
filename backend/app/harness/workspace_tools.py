"""Jailed Plane B workspace tools for the Candidate Coding Agent and Agent Flow runner."""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

from app.terminal.env_scrubber import build_scrubbed_pty_env
from app.terminal.sandbox_posix import (
    posix_subprocess_sandbox_kwargs,
    prepare_sandbox_dir,
)

IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}


def list_workspace_files(workspace_repo: Path, max_files: int = 60) -> list[str]:
    """List relative paths strictly inside the Plane B workspace."""
    root = workspace_repo.resolve()
    files: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(part in IGNORED_DIRS for part in path.parts):
            continue
        files.append(path.relative_to(root).as_posix())
        if len(files) >= max_files:
            break
    return files


def read_jailed_file(workspace_repo: Path, rel_path: str, max_chars: int = 6000) -> str | None:
    """Safely read a single file strictly inside workspace_repo."""
    root = workspace_repo.resolve()
    target = (root / rel_path.replace("\\", "/").lstrip("/")).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    if ".git" in target.relative_to(root).parts:
        return None
    return target.read_text(encoding="utf-8", errors="replace")[:max_chars]


def search_workspace_code(
    workspace_repo: Path, query: str, max_hits: int = 12
) -> list[str]:
    """Case-insensitive substring search across workspace source files."""
    if not query.strip():
        return []
    needle = query.strip().lower()
    hits: list[str] = []
    for rel in list_workspace_files(workspace_repo):
        content = read_jailed_file(workspace_repo, rel, max_chars=24000)
        if not content:
            continue
        for idx, line in enumerate(content.splitlines(), start=1):
            if needle in line.lower():
                hits.append(f"{rel}:{idx}: {line.strip()[:120]}")
                if len(hits) >= max_hits:
                    return hits
    return hits


def run_workspace_test_cmd(
    workspace_repo: Path,
    session_id: str,
    command: str = "pytest -q",
    timeout_seconds: int = 20,
) -> tuple[bool, int, str]:
    """Run an allowlisted test command inside Plane B with a secret-free scrubbed environment."""
    parts = shlex.split(command.strip() or "pytest -q")
    if not parts:
        return False, 2, "Empty test command"

    head = parts[0].lower()
    if head in {"pytest", "pytest.exe"}:
        argv = [sys.executable, "-m", "pytest", *parts[1:]]
    elif head in {"python", "python3"}:
        argv = [sys.executable, *parts[1:]]
    else:
        return False, 126, f"Only pytest or python commands are permitted in Agent Flow runner (got: {parts[0]})"

    env = build_scrubbed_pty_env(workspace_repo, session_id)
    prepare_sandbox_dir(workspace_repo.parent, mode=0o700)
    sandbox_kwargs = posix_subprocess_sandbox_kwargs()
    try:
        proc = subprocess.run(
            argv,
            cwd=str(workspace_repo),
            capture_output=True,
            text=True,
            shell=False,
            env=env,
            timeout=timeout_seconds,
            check=False,
            **sandbox_kwargs,
        )
        out = f"{proc.stdout}\n{proc.stderr}".strip()[:2500]
        return proc.returncode == 0, proc.returncode, out or "(no output)"
    except subprocess.TimeoutExpired:
        return False, 124, f"Command timed out after {timeout_seconds}s"
