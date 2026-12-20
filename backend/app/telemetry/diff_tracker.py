"""Incremental git diff tracking against the incident-active checkpoint."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path

from app.ingestion.git_ops import GitOperationError, get_unified_diff
from app.logging_utils import get_logger

logger = get_logger("telemetry.diff_tracker", plane="PLANE_A")


@dataclass(frozen=True)
class DiffSnapshot:
    """Summary of workspace modifications relative to incident-active."""

    unified_diff: str
    files_changed: list[str]
    lines_added: int
    lines_removed: int


def compute_text_diff(path: str, before: str, after: str) -> tuple[str, int, int]:
    """Compute unified diff and added/removed line counts between two file versions."""
    diff_lines = list(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
    )
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return "".join(diff_lines)[:32000], added, removed


def capture_repo_diff(repo_dir: Path, base_ref: str = "HEAD") -> DiffSnapshot:
    """Capture current workspace unified diff and change statistics safely."""
    if not repo_dir.is_dir() or not (repo_dir / ".git").exists():
        return DiffSnapshot(unified_diff="", files_changed=[], lines_added=0, lines_removed=0)
    try:
        raw_diff = get_unified_diff(repo_dir, base_ref=base_ref)
    except (GitOperationError, OSError) as exc:
        logger.warning("Failed to capture git diff for %s: %s", repo_dir, exc)
        return DiffSnapshot(unified_diff="", files_changed=[], lines_added=0, lines_removed=0)
    files_changed: list[str] = []
    added = 0
    removed = 0
    for line in raw_diff.splitlines():
        if line.startswith("+++ b/"):
            files_changed.append(line.removeprefix("+++ b/"))
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return DiffSnapshot(
        unified_diff=raw_diff,
        files_changed=files_changed,
        lines_added=added,
        lines_removed=removed,
    )
