"""Live Plane A context assembler and context-window metrics for Organizer Workspace Agent.

Assembles:
- Live workspace snapshot (repo tree up to 60 files, concise git status/diff summary,
  active editor file excerpt jailed inside `repo_dir`, and staged Plane A scenario artifacts)
- Structured multi-turn `gemini_contents` strictly over the recent sliding window
  (`history[-recent_limit:]`) with concise `[Actions: ...]` footers on model turns —
  NEVER duplicating turns already compacted into `rolling_summary`
- `flat_history_fallback` for offline / Antigravity single-string paths
- Accurate `ContextMetrics` token/utilization telemetry
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from app.ingestion.git_ops import (
    GitOperationError,
    get_commit_diff,
    is_ephemeral_artifact_path,
)
from app.memory.schemas import ContextMetrics, WorkspaceMemoryState

IGNORED_SCAN_DIRS = frozenset(
    {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", ".mypy_cache", ".ruff_cache"}
)
MAX_SNAPSHOT_REPO_FILES = 60
MAX_ACTIVE_EDITOR_CHARS = 2500
MAX_TURN_TEXT_CHARS = 2400
DEFAULT_RECENT_LIMIT = 8
DEFAULT_CONTEXT_BUDGET_TOKENS = 24000
BASE_SYSTEM_PROMPT_CHARS = 1200


@dataclass
class AssembledOrganizerContext:
    """Assembled live workspace snapshot, recent multi-turn contents, and token metrics."""

    live_workspace_snapshot: str
    gemini_contents: list[dict[str, str]]
    flat_history_fallback: str
    metrics: ContextMetrics


def _msg_attr(msg: Any, name: str, default: Any = None) -> Any:
    if isinstance(msg, dict):
        return msg.get(name, default)
    return getattr(msg, name, default)


def _scan_repo_files(repo_dir: Path) -> list[str]:
    """Return sorted relative POSIX paths inside repo_dir, ignoring VCS/cache/venv dirs."""
    if not repo_dir.is_dir():
        return []
    root = repo_dir.resolve()
    files: list[str] = []
    try:
        for item in sorted(root.rglob("*")):
            if item.is_symlink() or not item.is_file():
                continue
            rel_parts = item.relative_to(root).parts
            if any(part in IGNORED_SCAN_DIRS for part in rel_parts):
                continue
            rel_posix = item.relative_to(root).as_posix()
            if is_ephemeral_artifact_path(rel_posix):
                continue
            files.append(rel_posix)
    except OSError:
        return files
    return files


def _parse_diff_counts(diff_text: str) -> dict[str, tuple[int, int]]:
    """Parse per-file (+added, -removed) counts from unified git diff text."""
    counts: dict[str, list[int]] = {}
    current_file: str | None = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split(" b/", 1)
            candidate = parts[1].strip() if len(parts) == 2 else ""
            if candidate and not is_ephemeral_artifact_path(candidate):
                current_file = candidate
                counts.setdefault(current_file, [0, 0])
            else:
                current_file = None
        elif current_file is not None:
            if line.startswith("+") and not line.startswith("+++"):
                counts[current_file][0] += 1
            elif line.startswith("-") and not line.startswith("---"):
                counts[current_file][1] += 1
    return {k: (v[0], v[1]) for k, v in counts.items()}


def _capture_git_summary(repo_dir: Path) -> str:
    """Capture concise git status and HEAD~1..HEAD diff summary, ignoring ephemeral files."""
    if not repo_dir.is_dir() or not (repo_dir / ".git").is_dir():
        return "Git Status: not initialized as a git repository."

    lines: list[str] = []
    try:
        head_proc = subprocess.run(
            ["git", "log", "-1", "--oneline"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            shell=False,
            timeout=10,
            check=False,
        )
        if head_proc.returncode == 0 and head_proc.stdout.strip():
            lines.append(f"Latest Commit: {head_proc.stdout.strip()[:120]}")
    except (OSError, subprocess.SubprocessError):
        pass

    # Working tree dirty status
    try:
        status_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            shell=False,
            timeout=10,
            check=False,
        )
        if status_proc.returncode == 0:
            dirty_items: list[str] = []
            for raw in status_proc.stdout.splitlines():
                if len(raw) < 4:
                    continue
                code = raw[:2].strip() or "M"
                rel = raw[3:].strip().strip('"').replace("\\", "/")
                if " -> " in rel:
                    rel = rel.split(" -> ", 1)[1].strip().strip('"')
                if not rel or is_ephemeral_artifact_path(rel):
                    continue
                dirty_items.append(f"{code} {rel}")
            if dirty_items:
                preview = ", ".join(dirty_items[:12])
                extra = f" (+{len(dirty_items) - 12} more)" if len(dirty_items) > 12 else ""
                lines.append(f"Working Tree Dirty: {preview}{extra}")
            else:
                lines.append("Working Tree: clean")
    except (OSError, subprocess.SubprocessError):
        pass

    # HEAD~1..HEAD commit diff summary
    try:
        diff_text, changed_files = get_commit_diff(repo_dir, "HEAD~1", "HEAD")
        if changed_files:
            per_file = _parse_diff_counts(diff_text)
            summaries: list[str] = []
            for rel in changed_files[:12]:
                added, removed = per_file.get(rel, (0, 0))
                if added or removed:
                    summaries.append(f"{rel} (+{added}/-{removed})")
                else:
                    summaries.append(rel)
            extra = f" (+{len(changed_files) - 12} more)" if len(changed_files) > 12 else ""
            lines.append(f"Recent Commit Diff (HEAD~1..HEAD): {', '.join(summaries)}{extra}")
    except (GitOperationError, OSError, subprocess.SubprocessError):
        pass

    return "\n".join(lines) if lines else "Git Status: repository initialized."


def _read_active_editor_excerpt(repo_dir: Path, active_editor_file: str | None) -> str | None:
    """Safely read an active editor file strictly jailed inside repo_dir (up to ~2500 chars)."""
    if not active_editor_file or not repo_dir.is_dir():
        return None
    cleaned = active_editor_file.strip().replace("\\", "/").lstrip("./")
    if not cleaned or "\x00" in cleaned or cleaned.startswith("/"):
        return None
    parts = PurePosixPath(cleaned).parts
    if not parts or any(p == ".." for p in parts) or ":" in parts[0] or ".git" in parts:
        return None
    if is_ephemeral_artifact_path(cleaned):
        return None

    root = repo_dir.resolve()
    try:
        candidate = (root / cleaned).resolve()
        if not candidate.is_relative_to(root):
            return None
        # Reject symlinks along the relative path chain
        probe = root
        for part in candidate.relative_to(root).parts:
            probe = probe / part
            if probe.is_symlink():
                return None
        if not candidate.is_file():
            return None
        text = candidate.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    rel = candidate.relative_to(root).as_posix()
    line_count = len(text.splitlines())
    truncated = len(text) > MAX_ACTIVE_EDITOR_CHARS
    excerpt = text[:MAX_ACTIVE_EDITOR_CHARS]
    suffix = "\n... [truncated]" if truncated else ""
    return (
        f"Active Editor File (`{rel}`, {line_count} lines):\n"
        f"```\n{excerpt}{suffix}\n```"
    )


def _summarize_staged_scenario_artifacts(ground_truth_dir: Path) -> str:
    """Summarize Plane A staged artifacts (ticket, ground truth, hidden suite, dossier)."""
    if not ground_truth_dir.is_dir():
        return "Staged Plane A Scenario Artifacts: none staged yet."

    lines: list[str] = []

    ticket_title = ""
    ticket_file = ground_truth_dir / "CandidateTicket.json"
    if ticket_file.is_file():
        try:
            ticket_data = json.loads(ticket_file.read_text(encoding="utf-8"))
            if isinstance(ticket_data, dict):
                ticket_title = str(ticket_data.get("title", "") or "").strip()
                sev = str(ticket_data.get("severity", "") or "").strip()
                if ticket_title:
                    sev_tag = f"[{sev}] " if sev else ""
                    lines.append(f"- Candidate Ticket: {sev_tag}{ticket_title[:180]}")
        except (OSError, ValueError):
            lines.append("- Candidate Ticket: present (unreadable JSON)")

    gt_file = ground_truth_dir / "GroundTruthIncident.json"
    if gt_file.is_file():
        try:
            gt_data = json.loads(gt_file.read_text(encoding="utf-8"))
            if isinstance(gt_data, dict):
                root_cause = " ".join(str(gt_data.get("root_cause_summary", "") or "").split())
                if not ticket_title and isinstance(gt_data.get("incident_ticket"), dict):
                    fb_title = str(gt_data["incident_ticket"].get("title", "") or "").strip()
                    if fb_title:
                        lines.append(f"- Candidate Ticket: {fb_title[:180]}")
                if root_cause:
                    lines.append(f"- Ground Truth Root Cause: {root_cause[:240]}")
                else:
                    lines.append("- Ground Truth Incident: present")
        except (OSError, ValueError):
            lines.append("- Ground Truth Incident: present (unreadable JSON)")

    suite_dir = ground_truth_dir / "hidden_verification_suite"
    if suite_dir.is_dir():
        hidden_files: list[str] = []
        try:
            for item in sorted(suite_dir.rglob("*")):
                if item.is_symlink() or not item.is_file():
                    continue
                rel = item.relative_to(suite_dir).as_posix()
                if is_ephemeral_artifact_path(rel):
                    continue
                hidden_files.append(rel)
        except OSError:
            pass
        if hidden_files:
            preview = ", ".join(hidden_files[:15])
            extra = f" (+{len(hidden_files) - 15} more)" if len(hidden_files) > 15 else ""
            lines.append(f"- Hidden Verification Suite ({len(hidden_files)} file(s)): {preview}{extra}")
        else:
            lines.append("- Hidden Verification Suite: directory exists (empty)")

    dossier_file = ground_truth_dir / "assessment_dossier.json"
    if dossier_file.is_file():
        lines.append("- Assessment Dossier: staged (assessment_dossier.json)")
    elif lines:
        lines.append("- Assessment Dossier: not yet generated")

    if not lines:
        return "Staged Plane A Scenario Artifacts: none staged yet."
    return "Staged Plane A Scenario Artifacts:\n" + "\n".join(lines)


def _format_step_action_footer(msg: Any) -> str:
    """Build a concise `[Actions: ...]` footer for a model turn from its cited steps."""
    steps = list(_msg_attr(msg, "steps", []) or [])
    files_changed = list(_msg_attr(msg, "files_changed", []) or [])
    scenario_updated = bool(_msg_attr(msg, "scenario_updated", False))
    cancelled = bool(_msg_attr(msg, "cancelled", False))

    tokens: list[str] = []
    for step in steps:
        action = str(_msg_attr(step, "action", "") or "").upper()
        target = str(_msg_attr(step, "target_path", "") or "").strip()
        summary = str(_msg_attr(step, "summary", "") or "").strip()
        added = int(_msg_attr(step, "lines_added", 0) or 0)
        removed = int(_msg_attr(step, "lines_removed", 0) or 0)

        label = ""
        if action == "CREATE_FILE" and target:
            label = f"created {target} (+{added})"
        elif action == "EDIT_FILE" and target:
            label = f"edited {target} (+{added}/-{removed})"
        elif action == "DELETE_FILE" and target:
            label = f"deleted {target}"
        elif action == "READ_FILE" and target:
            label = f"read {target}"
        elif action == "LIST_FILES":
            label = f"listed {target}" if target else "listed files"
        elif action == "SEARCH_CODE":
            label = summary[:60] if summary else "searched code"
        elif action == "RUN_TESTS":
            label = summary[:70] if summary else "ran tests"
        elif action == "SCENARIO_SAVED":
            label = "saved scenario"
        elif action == "READ_HIDDEN_SUITE":
            label = f"read hidden suite ({target})" if target else "read hidden suite"
        elif action == "SYNTAX_ERROR":
            label = f"reverted syntax error in {target}" if target else "reverted syntax error"
        elif action == "BLOCKED":
            label = f"blocked write ({target})" if target else "blocked action"
        elif action == "CANCELLED":
            label = "stopped by organizer"
        elif action == "PLAN":
            continue
        elif summary:
            label = summary[:60]

        if label and label not in tokens:
            tokens.append(label)
        if len(tokens) >= 8:
            break

    if not tokens:
        clean_files = [
            f for f in files_changed if isinstance(f, str) and f.strip() and not is_ephemeral_artifact_path(f)
        ]
        if clean_files:
            tokens.append(f"modified {', '.join(clean_files[:4])}")
        if scenario_updated:
            tokens.append("saved scenario")
        if cancelled:
            tokens.append("stopped by organizer")

    if not tokens:
        return ""
    return f"[Actions: {', '.join(tokens)}]"


def _build_recent_contents(
    history: Sequence[Any],
    *,
    recent_limit: int,
) -> tuple[list[dict[str, str]], str, int]:
    """Return `(gemini_contents, flat_history_fallback, recent_count)` strictly over recent window."""
    if recent_limit <= 0 or not history:
        return [], "", 0

    recent = list(history[-recent_limit:])
    gemini_contents: list[dict[str, str]] = []
    flat_lines: list[str] = ["Recent conversation context:"]

    for msg in recent:
        role_raw = str(_msg_attr(msg, "role", "user") or "user")
        mode = str(_msg_attr(msg, "mode", "agent") or "agent")
        content = str(_msg_attr(msg, "content", "") or "").strip()
        trimmed = content[:MAX_TURN_TEXT_CHARS]

        if role_raw == "user":
            gemini_contents.append({"role": "user", "text": trimmed})
            flat_lines.append(f"- Organizer ({mode}): {trimmed[:600]}")
        else:
            footer = _format_step_action_footer(msg)
            model_text = f"{trimmed}\n{footer}".strip() if footer else trimmed
            gemini_contents.append({"role": "model", "text": model_text})
            flat_snippet = trimmed[:600]
            flat_entry = f"{flat_snippet} {footer}".strip() if footer else flat_snippet
            flat_lines.append(f"- Workspace Agent ({mode}): {flat_entry}")

    flat_text = "\n".join(flat_lines) if len(flat_lines) > 1 else ""
    return gemini_contents, flat_text, len(recent)


def _format_memory_chars_estimate(memory_state: WorkspaceMemoryState) -> int:
    """Compute character footprint of WorkspaceMemoryState as injected into prompts."""
    # Avoid circular import with manager.py by importing lazily
    from app.memory.manager import format_workspace_memory_for_prompt

    return len(format_workspace_memory_for_prompt(memory_state))


def _assemble_live_snapshot(
    *,
    repo_dir: Path,
    ground_truth_dir: Path,
    active_editor_file: str | None = None,
) -> tuple[str, int]:
    """Build live workspace snapshot string and return `(snapshot_text, repo_files_count)`."""
    repo_files = _scan_repo_files(repo_dir)
    repo_files_count = len(repo_files)

    sections: list[str] = []
    if repo_files:
        shown = repo_files[:MAX_SNAPSHOT_REPO_FILES]
        tree_lines = [f"- {path}" for path in shown]
        if repo_files_count > MAX_SNAPSHOT_REPO_FILES:
            tree_lines.append(f"... and {repo_files_count - MAX_SNAPSHOT_REPO_FILES} more file(s)")
        sections.append(
            f"Live Workspace Repository Tree ({repo_files_count} file(s)):\n" + "\n".join(tree_lines)
        )
    else:
        sections.append("Live Workspace Repository Tree: empty (0 files).")

    sections.append(_capture_git_summary(repo_dir))

    editor_excerpt = _read_active_editor_excerpt(repo_dir, active_editor_file)
    if editor_excerpt:
        sections.append(editor_excerpt)

    sections.append(_summarize_staged_scenario_artifacts(ground_truth_dir))
    return "\n\n".join(sections), repo_files_count


def _build_metrics(
    *,
    total_chars: int,
    context_budget_tokens: int,
    recent_turns_in_window: int,
    history_len: int,
    memory_state: WorkspaceMemoryState,
    repo_files_count: int,
) -> ContextMetrics:
    budget = max(1000, int(context_budget_tokens))
    estimated_tokens = max(0, total_chars // 4)
    utilization_pct = round(min(100.0, (estimated_tokens / budget) * 100.0), 1)
    overflow_turns = max(0, history_len - recent_turns_in_window)
    archived_turns = max(memory_state.total_turns_archived, overflow_turns)
    return ContextMetrics(
        estimated_context_tokens=estimated_tokens,
        context_budget_tokens=budget,
        context_utilization_pct=utilization_pct,
        recent_turns_in_window=recent_turns_in_window,
        archived_turns=archived_turns,
        active_files_count=len(memory_state.active_files_context),
        repo_files_count=repo_files_count,
    )


def build_organizer_turn_context(
    assessment: Any,
    assessment_stage_dir: Path,
    repo_dir: Path,
    ground_truth_dir: Path,
    history: Sequence[Any],
    memory_state: WorkspaceMemoryState,
    *,
    active_editor_file: str | None = None,
    recent_limit: int = DEFAULT_RECENT_LIMIT,
    context_budget_tokens: int = DEFAULT_CONTEXT_BUDGET_TOKENS,
) -> AssembledOrganizerContext:
    """Assemble live workspace snapshot, recent multi-turn history, and ContextMetrics."""
    _ = assessment_stage_dir  # retained in contract for stage-scoped diagnostics
    snapshot_text, repo_files_count = _assemble_live_snapshot(
        repo_dir=repo_dir,
        ground_truth_dir=ground_truth_dir,
        active_editor_file=active_editor_file,
    )
    gemini_contents, flat_fallback, recent_count = _build_recent_contents(
        history,
        recent_limit=recent_limit,
    )

    assessment_chars = 0
    if assessment is not None:
        ps = str(getattr(assessment, "problem_statement_md", "") or "")
        gl = str(getattr(assessment, "assessment_guidelines_md", "") or "")
        assessment_chars = len(ps[:2000]) + len(gl[:1500])

    memory_chars = _format_memory_chars_estimate(memory_state)
    history_chars = sum(len(item.get("text", "")) for item in gemini_contents)
    total_chars = BASE_SYSTEM_PROMPT_CHARS + assessment_chars + memory_chars + len(snapshot_text) + history_chars

    metrics = _build_metrics(
        total_chars=total_chars,
        context_budget_tokens=context_budget_tokens,
        recent_turns_in_window=recent_count,
        history_len=len(history),
        memory_state=memory_state,
        repo_files_count=repo_files_count,
    )

    return AssembledOrganizerContext(
        live_workspace_snapshot=snapshot_text,
        gemini_contents=gemini_contents,
        flat_history_fallback=flat_fallback,
        metrics=metrics,
    )


def compute_workspace_context_metrics(
    assessment_stage_dir: Path,
    repo_dir: Path,
    history: Sequence[Any],
    memory_state: WorkspaceMemoryState,
    *,
    recent_limit: int = DEFAULT_RECENT_LIMIT,
    context_budget_tokens: int = DEFAULT_CONTEXT_BUDGET_TOKENS,
) -> ContextMetrics:
    """Compute accurate ContextMetrics for `GET/PUT/DELETE /agent/memory`."""
    ground_truth_dir = (assessment_stage_dir / "ground_truth").resolve()
    snapshot_text, repo_files_count = _assemble_live_snapshot(
        repo_dir=repo_dir,
        ground_truth_dir=ground_truth_dir,
        active_editor_file=None,
    )
    gemini_contents, _flat, recent_count = _build_recent_contents(
        history,
        recent_limit=recent_limit,
    )
    memory_chars = _format_memory_chars_estimate(memory_state)
    history_chars = sum(len(item.get("text", "")) for item in gemini_contents)
    total_chars = BASE_SYSTEM_PROMPT_CHARS + memory_chars + len(snapshot_text) + history_chars

    return _build_metrics(
        total_chars=total_chars,
        context_budget_tokens=context_budget_tokens,
        recent_turns_in_window=recent_count,
        history_len=len(history),
        memory_state=memory_state,
        repo_files_count=repo_files_count,
    )
