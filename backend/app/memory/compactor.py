"""Semantic & deterministic compactor for Organizer Workspace Agent overflow turns.

Compacts ONLY turns that have fallen outside the recent sliding window into:
- `rolling_summary` (max 2200 chars, preserving manual organizer lines)
- `architecture_notes` (max 12 concise items)
- `open_issues` (max 10 concise items)

Uses live Gemini (`gemini-3.5-flash-lite`, with fallback to `gemini-3.5-flash` on
`NOT_FOUND`) when `api_key` is available and `google.genai` is importable, and ALWAYS
falls back cleanly and deterministically with zero exceptions raised.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from app.ingestion.git_ops import is_ephemeral_artifact_path
from app.logging_utils import get_logger
from app.memory.schemas import WorkspaceMemoryState

logger = get_logger("memory.compactor", plane="PLANE_A")

MAX_COMPACTED_SUMMARY_CHARS = 2200
MAX_ARCHITECTURE_NOTES = 12
MAX_OPEN_ISSUES = 10
MAX_NOTE_ITEM_CHARS = 240
FALLBACK_GEMINI_MODEL = "gemini-3.5-flash"

_BACKTICK_PATH_RE = re.compile(
    r"`([A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)*\.(?:py|ts|tsx|js|jsx|go|rs|java|cpp|cc|h|hpp|yaml|yml|json|toml|sql|sh|md|dockerfile))`",
    re.IGNORECASE,
)
_ARCH_HINT_KEYWORDS = (
    "architecture",
    "service",
    "module",
    "endpoint",
    "router",
    "schema",
    "pipeline",
    "database",
    "cache",
    "queue",
    "docker",
    "kubernetes",
    "pytest",
    "fastapi",
    "react",
    "middleware",
    "ledger",
    "worker",
    "client",
)
_UNRESOLVED_PATTERNS = (
    re.compile(r"\b(?:todo|fixme|unresolved|still\s+need(?:s)?|remaining|next\s+step)\b", re.IGNORECASE),
    re.compile(r"\b(?:failing|failed\s+test|needs?\s+(?:to\s+be\s+)?(?:fixed|updated|added|verified))\b", re.IGNORECASE),
    re.compile(r"\b(?:not\s+yet\s+(?:implemented|tested|fixed|configured|verified))\b", re.IGNORECASE),
)


class _CompactedTurnPayload(BaseModel):
    """Schema-enforced structured JSON payload returned by Gemini compaction."""

    rolling_summary: str = ""
    architecture_notes: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)


def _msg_attr(msg: Any, name: str, default: Any = None) -> Any:
    if isinstance(msg, dict):
        return msg.get(name, default)
    return getattr(msg, name, default)


def _clean_notes(values: Sequence[str], *, limit: int) -> list[str]:
    result: list[str] = []
    seen_lower: set[str] = set()
    for raw in values:
        item = " ".join(str(raw or "").strip().split())[:MAX_NOTE_ITEM_CHARS]
        key = item.lower()
        if item and key not in seen_lower:
            seen_lower.add(key)
            result.append(item)
        if len(result) >= limit:
            break
    return result


def _extract_manual_summary_lines(existing_summary: str) -> list[str]:
    """Return Organizer-authored summary lines (not generated `- [mode]` auto-bullets)."""
    if not existing_summary or not existing_summary.strip():
        return []
    manual: list[str] = []
    for raw_line in existing_summary.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("- ["):
            continue
        manual.append(line)
    return manual


def _combine_summary_preserving_manual(
    manual_lines: list[str],
    generated_summary: str,
    *,
    max_chars: int = MAX_COMPACTED_SUMMARY_CHARS,
) -> str:
    """Combine preserved manual organizer lines with compacted content within max_chars."""
    gen = (generated_summary or "").strip()
    prefix_lines: list[str] = []
    gen_lower = gen.lower()
    for ln in manual_lines:
        if ln.lower() not in gen_lower:
            prefix_lines.append(ln)
    prefix = "\n".join(prefix_lines).strip()

    if prefix and gen:
        combined = f"{prefix}\n{gen}"
    else:
        combined = prefix or gen

    if len(combined) <= max_chars:
        return combined

    if prefix:
        prefix_budget = min(len(prefix), max_chars // 2)
        trimmed_prefix = prefix[:prefix_budget].rstrip()
        remaining = max_chars - len(trimmed_prefix) - 1
        if remaining <= 40:
            return trimmed_prefix[:max_chars]
        tail = gen[-remaining:]
        nl = tail.find("\n")
        if nl != -1 and nl < len(tail) - 20:
            tail = tail[nl + 1 :]
        return f"{trimmed_prefix}\n{tail}".strip()[:max_chars]

    tail = combined[-max_chars:]
    nl = tail.find("\n")
    if nl != -1 and nl < len(tail) - 20:
        tail = tail[nl + 1 :]
    return tail.strip()[:max_chars]


def _format_archived_transcript(archived_messages: Sequence[Any]) -> str:
    """Render archived turns cleanly for deterministic compaction or LLM input."""
    lines: list[str] = []
    for msg in archived_messages:
        role = str(_msg_attr(msg, "role", "user") or "user")
        mode = str(_msg_attr(msg, "mode", "agent") or "agent")
        content = str(_msg_attr(msg, "content", "") or "")
        files_changed = list(_msg_attr(msg, "files_changed", []) or [])
        scenario_updated = bool(_msg_attr(msg, "scenario_updated", False))
        cancelled = bool(_msg_attr(msg, "cancelled", False))

        speaker = "Organizer" if role == "user" else "Agent"
        snippet = " ".join(content.strip().split())[:180]
        extras: list[str] = []
        clean_files = [
            f for f in files_changed if isinstance(f, str) and f.strip() and not is_ephemeral_artifact_path(f)
        ]
        if clean_files:
            extras.append(f"files: {', '.join(clean_files[:4])}")
        if scenario_updated:
            extras.append("scenario saved")
        if cancelled:
            extras.append("stopped")
        suffix = f" ({'; '.join(extras)})" if extras else ""
        lines.append(f"- [{mode}] {speaker}: {snippet}{suffix}")
    return "\n".join(lines)


def _deterministic_compact(
    archived_messages: Sequence[Any],
    existing_state: WorkspaceMemoryState,
) -> tuple[str, list[str], list[str]]:
    """Pure-Python deterministic fallback compaction (never raises)."""
    manual_lines = _extract_manual_summary_lines(existing_state.rolling_summary)
    transcript = _format_archived_transcript(archived_messages)
    rolling_summary = _combine_summary_preserving_manual(
        manual_lines,
        transcript,
        max_chars=MAX_COMPACTED_SUMMARY_CHARS,
    )

    arch_candidates: list[str] = list(existing_state.architecture_notes)
    issue_candidates: list[str] = list(existing_state.open_issues)

    touched_files: list[str] = []
    for msg in archived_messages:
        content = str(_msg_attr(msg, "content", "") or "")
        files_changed = list(_msg_attr(msg, "files_changed", []) or [])
        steps = list(_msg_attr(msg, "steps", []) or [])
        cancelled = bool(_msg_attr(msg, "cancelled", False))

        for raw_f in files_changed:
            if isinstance(raw_f, str):
                norm = raw_f.strip().replace("\\", "/").lstrip("./")
                if norm and not is_ephemeral_artifact_path(norm) and norm not in touched_files:
                    touched_files.append(norm)

        for match in _BACKTICK_PATH_RE.findall(content):
            norm = match.strip().replace("\\", "/").lstrip("./")
            if norm and not is_ephemeral_artifact_path(norm) and norm not in touched_files:
                touched_files.append(norm)

        for step in steps:
            action = str(_msg_attr(step, "action", "") or "")
            status = str(_msg_attr(step, "status", "done") or "done")
            summary = str(_msg_attr(step, "summary", "") or "").strip()
            target_path = _msg_attr(step, "target_path", None)
            if isinstance(target_path, str):
                norm = target_path.strip().replace("\\", "/").lstrip("./")
                if norm and not is_ephemeral_artifact_path(norm) and norm not in touched_files:
                    touched_files.append(norm)
            if status == "error" and summary:
                issue_candidates.append(f"Step error ({action or 'tool'}): {summary[:180]}")
            elif action == "CANCELLED":
                issue_candidates.append("Previous agent run was stopped before completion.")

        if cancelled:
            snippet = " ".join(content.strip().split())[:140]
            if snippet:
                issue_candidates.append(f"Interrupted turn: {snippet}")

        # Extract concise architecture sentences & unresolved lines from message content
        for raw_line in content.splitlines():
            cleaned = raw_line.strip().lstrip("#*-•> ").strip()
            if len(cleaned) < 18 or cleaned.startswith("```"):
                continue
            low = cleaned.lower()
            if any(kw in low for kw in _ARCH_HINT_KEYWORDS):
                arch_candidates.append(cleaned[:MAX_NOTE_ITEM_CHARS])
            if any(pat.search(cleaned) for pat in _UNRESOLVED_PATTERNS):
                issue_candidates.append(cleaned[:MAX_NOTE_ITEM_CHARS])

    if touched_files:
        file_note = f"Key workspace files touched: {', '.join(touched_files[:10])}"
        # Keep the touched-files note up to date rather than duplicating older variants
        arch_candidates = [
            n for n in arch_candidates if not n.startswith("Key workspace files touched:")
        ]
        arch_candidates.insert(0, file_note)

    architecture_notes = _clean_notes(arch_candidates, limit=MAX_ARCHITECTURE_NOTES)
    open_issues = _clean_notes(issue_candidates, limit=MAX_OPEN_ISSUES)
    return rolling_summary, architecture_notes, open_issues


def _gemini_compact(
    archived_messages: Sequence[Any],
    existing_state: WorkspaceMemoryState,
    *,
    api_key: str,
    model: str,
) -> tuple[str, list[str], list[str]]:
    """Invoke live Gemini with schema-enforced JSON output for semantic turn compaction."""
    from google import genai  # type: ignore[import-untyped]
    from google.genai import types  # type: ignore[import-untyped]

    manual_lines = _extract_manual_summary_lines(existing_state.rolling_summary)
    transcript = _format_archived_transcript(archived_messages)

    prompt_parts = [
        "Compact the archived Organizer Workspace Agent conversation turns below into structured memory.",
        "Requirements:",
        "1. `rolling_summary`: Concise, non-redundant narrative or bullet summary (max 2000 chars) capturing what was built, edited, tested, or decided. Preserve any Organizer-authored notes verbatim.",
        "2. `architecture_notes`: Up to 12 short factual notes about discovered modules, entry points, runtime stack, and design invariants.",
        "3. `open_issues`: Up to 10 short unresolved items, failing checks, pending edits, or next steps (omit already resolved issues).",
    ]
    if existing_state.rolling_summary.strip():
        prompt_parts.append(f"Existing Rolling Summary:\n{existing_state.rolling_summary.strip()[:1600]}")
    if existing_state.architecture_notes:
        prompt_parts.append(
            "Existing Architecture Notes:\n"
            + "\n".join(f"- {n}" for n in existing_state.architecture_notes[:MAX_ARCHITECTURE_NOTES])
        )
    if existing_state.open_issues:
        prompt_parts.append(
            "Existing Open Issues:\n"
            + "\n".join(f"- {n}" for n in existing_state.open_issues[:MAX_OPEN_ISSUES])
        )
    prompt_parts.append(f"Archived Turns to Compact:\n{transcript[:12000]}")
    prompt = "\n\n".join(prompt_parts)

    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=_CompactedTurnPayload,
        temperature=0.2,
    )

    try:
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        )
    except Exception as first_exc:
        if "NOT_FOUND" in str(first_exc) and model != FALLBACK_GEMINI_MODEL:
            logger.info(
                "Compactor model '%s' unavailable (NOT_FOUND); retrying with %s",
                model,
                FALLBACK_GEMINI_MODEL,
            )
            response = client.models.generate_content(
                model=FALLBACK_GEMINI_MODEL,
                contents=prompt,
                config=config,
            )
        else:
            raise

    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        raise ValueError("Empty response from Gemini compaction model")

    parsed = _CompactedTurnPayload.model_validate(json.loads(raw_text))
    # Preserve manual organizer lines only if this is the first compaction or if explicit non-bullet notes exist
    preserved_manual = manual_lines if existing_state.compaction_count == 0 else []
    summary = _combine_summary_preserving_manual(
        preserved_manual,
        parsed.rolling_summary,
        max_chars=MAX_COMPACTED_SUMMARY_CHARS,
    )
    if not summary:
        summary = _combine_summary_preserving_manual(
            manual_lines,
            transcript,
            max_chars=MAX_COMPACTED_SUMMARY_CHARS,
        )

    arch_notes = _clean_notes(
        [*parsed.architecture_notes, *existing_state.architecture_notes],
        limit=MAX_ARCHITECTURE_NOTES,
    )
    open_issues = _clean_notes(parsed.open_issues, limit=MAX_OPEN_ISSUES)
    return summary, arch_notes, open_issues


def compact_organizer_turns(
    archived_messages: Sequence[Any],
    existing_state: WorkspaceMemoryState,
    *,
    api_key: str | None = None,
    model: str = "gemini-3.5-flash-lite",
) -> tuple[str, list[str], list[str]]:
    """Compact overflow Organizer turns into `(rolling_summary, architecture_notes, open_issues)`.

    Never raises an exception: automatically falls back to deterministic extraction if
    `api_key` is missing, `google.genai` is unavailable, or an upstream call fails.
    """
    if not archived_messages:
        return (
            existing_state.rolling_summary,
            list(existing_state.architecture_notes),
            list(existing_state.open_issues),
        )

    cleaned_key = (api_key or "").strip()
    if cleaned_key:
        try:
            return _gemini_compact(
                archived_messages,
                existing_state,
                api_key=cleaned_key,
                model=model,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Gemini organizer turn compaction failed (model=%s); using deterministic fallback: %s",
                model,
                exc,
            )

    try:
        return _deterministic_compact(archived_messages, existing_state)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Deterministic compaction encountered unexpected error: %s", exc)
        return (
            existing_state.rolling_summary[:MAX_COMPACTED_SUMMARY_CHARS],
            list(existing_state.architecture_notes)[:MAX_ARCHITECTURE_NOTES],
            list(existing_state.open_issues)[:MAX_OPEN_ISSUES],
        )
