"""Plane B workspace path containment guard blocking directory traversal & symlink escapes."""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException


def resolve_jailed_path(workspace_repo: Path, relative_path: str) -> Path:
    """Resolve relative_path strictly inside workspace_repo or raise HTTP 403."""
    if not relative_path or "\x00" in relative_path:
        raise HTTPException(status_code=403, detail="Invalid workspace file path")

    cleaned = relative_path.replace("\\", "/").lstrip("/")
    root = workspace_repo.resolve()
    candidate = (root / cleaned).resolve()
    if not candidate.is_relative_to(root):
        raise HTTPException(
            status_code=403,
            detail="Path traversal outside Plane B workspace is strictly forbidden",
        )
    # Check `.git` AFTER `.resolve()` so `sub/../.git/config` or `./.git/hooks/...` cannot bypass!
    rel_parts = candidate.relative_to(root).parts
    if ".git" in rel_parts:
        raise HTTPException(status_code=403, detail="Direct access to .git metadata is forbidden")
    return candidate
