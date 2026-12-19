"""Plane A conversation memory persistence & rolling summary compression.

Strictly keeps both Organizer Workspace Agent memory (`agent_memory.json`) and
Candidate AI Studio chat memory (`control/{session_id}/chat_memory.json`) inside
Plane A — NEVER inside a Plane B candidate workspace.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.config import Settings
from app.ingestion.git_ops import is_ephemeral_artifact_path
from app.memory.compactor import (
    MAX_ARCHITECTURE_NOTES,
    MAX_OPEN_ISSUES,
    compact_organizer_turns,
)
from app.memory.guardrails import SAFE_GUARDRAIL_REFUSAL_MD
from app.memory.schemas import (
    CandidateChatMemory,
    CandidateChatTurn,
    GuardrailEvent,
    WorkspaceGuardrails,
    WorkspaceMemoryState,
    WorkspaceMemoryUpdateRequest,
)
from app.schemas.common import utc_now

if TYPE_CHECKING:
    from app.organizer_agent.schemas import AgentStepCitation, OrganizerAgentMessage

ORGANIZER_RECENT_TURNS_LIMIT = 8
MAX_ACTIVE_FILES = 25
MAX_PINNED_DECISIONS = 30
MAX_CUSTOM_RULES = 30
MAX_ROLLING_SUMMARY_CHARS = 2400

CANDIDATE_MAX_STORED_TURNS = 60
CANDIDATE_RECENT_CONTEXT_TURNS = 8
CANDIDATE_MAX_GUARDRAIL_EVENTS = 100
CANDIDATE_MAX_FILES_DISCUSSED = 30


# ---------------------------------------------------------------------------
# Organizer Workspace Agent Memory (Plane A: assessment_stage_dir/agent_memory.json)
# ---------------------------------------------------------------------------


def workspace_memory_path(assessment_stage_dir: Path) -> Path:
    """Return Plane A path for an assessment's Organizer Workspace Agent memory."""
    return (assessment_stage_dir / "agent_memory.json").resolve()


def load_workspace_memory(assessment_stage_dir: Path) -> WorkspaceMemoryState:
    """Load persisted WorkspaceMemoryState from Plane A staging directory."""
    path = workspace_memory_path(assessment_stage_dir)
    if not path.is_file():
        return WorkspaceMemoryState()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return WorkspaceMemoryState.model_validate(raw)
    except (OSError, ValueError):
        return WorkspaceMemoryState()


def save_workspace_memory(
    assessment_stage_dir: Path,
    state: WorkspaceMemoryState,
) -> WorkspaceMemoryState:
    """Persist WorkspaceMemoryState strictly inside Plane A."""
    state.updated_at = utc_now()
    path = workspace_memory_path(assessment_stage_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    return state


def _clean_string_list(values: list[str], *, limit: int, max_item_len: int = 300) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        item = (raw or "").strip()[:max_item_len]
        if item and item not in seen:
            seen.add(item)
            result.append(item)
        if len(result) >= limit:
            break
    return result


def update_workspace_memory(
    assessment_stage_dir: Path,
    update: WorkspaceMemoryUpdateRequest,
) -> WorkspaceMemoryState:
    """Apply Organizer edits to rolling summary, notes, decisions, or guardrails."""
    state = load_workspace_memory(assessment_stage_dir)
    if update.rolling_summary is not None:
        state.rolling_summary = update.rolling_summary.strip()[:MAX_ROLLING_SUMMARY_CHARS]
    if update.architecture_notes is not None:
        state.architecture_notes = _clean_string_list(
            update.architecture_notes,
            limit=MAX_ARCHITECTURE_NOTES,
            max_item_len=240,
        )
    if update.open_issues is not None:
        state.open_issues = _clean_string_list(
            update.open_issues,
            limit=MAX_OPEN_ISSUES,
            max_item_len=240,
        )
    if update.pinned_decisions is not None:
        state.pinned_decisions = _clean_string_list(
            update.pinned_decisions,
            limit=MAX_PINNED_DECISIONS,
        )
    if update.guardrails is not None:
        cleaned_rules = _clean_string_list(
            update.guardrails.custom_rules,
            limit=MAX_CUSTOM_RULES,
        )
        state.guardrails = WorkspaceGuardrails(
            enforce_no_syntax_errors=update.guardrails.enforce_no_syntax_errors,
            enforce_hidden_test_isolation=update.guardrails.enforce_hidden_test_isolation,
            enforce_natural_language_brief=update.guardrails.enforce_natural_language_brief,
            custom_rules=cleaned_rules,
        )
    return save_workspace_memory(assessment_stage_dir, state)


def reset_workspace_memory(assessment_stage_dir: Path) -> WorkspaceMemoryState:
    """Reset Organizer Workspace Agent memory & guardrails to clean defaults."""
    fresh = WorkspaceMemoryState()
    return save_workspace_memory(assessment_stage_dir, fresh)


def _normalize_workspace_file(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip().replace("\\", "/").lstrip("./").rstrip("/")
    if not cleaned or cleaned in {".", ".."} or cleaned.startswith("/") or ".git" in cleaned.split("/"):
        return None
    if is_ephemeral_artifact_path(cleaned):
        return None
    return cleaned


def _prune_missing_workspace_files(files: list[str], repo_dir: Path | None) -> list[str]:
    """Drop active file entries that no longer exist on disk under repo_dir."""
    if repo_dir is None or not repo_dir.is_dir():
        return files
    root = repo_dir.resolve()
    existing: list[str] = []
    for rel in files:
        norm = _normalize_workspace_file(rel)
        if not norm:
            continue
        try:
            candidate = (root / norm).resolve()
            if candidate.is_relative_to(root) and candidate.is_file() and not candidate.is_symlink():
                existing.append(norm)
        except OSError:
            continue
    return existing


def _extract_scenario_state_summary(latest_steps: list[AgentStepCitation]) -> str | None:
    """Build a concise staged-scenario summary when a SCENARIO_SAVED step occurred."""
    saved_steps = [step for step in latest_steps if step.action == "SCENARIO_SAVED"]
    if not saved_steps:
        return None
    last = saved_steps[-1]
    parts = [last.summary.strip()] if last.summary else []
    if last.detail and last.detail.strip():
        detail_lines = [" ".join(ln.strip().split()) for ln in last.detail.splitlines() if ln.strip()]
        if detail_lines:
            parts.append(" | ".join(detail_lines[:3]))
    combined = " — ".join(p for p in parts if p)
    return combined[:500] if combined else None


def record_organizer_turn_memory(
    assessment_stage_dir: Path,
    *,
    history: list[OrganizerAgentMessage],
    latest_steps: list[AgentStepCitation],
    files_changed: list[str],
    max_recent_turns: int = ORGANIZER_RECENT_TURNS_LIMIT,
    api_key: str | None = None,
    repo_dir: Path | None = None,
) -> WorkspaceMemoryState:
    """Update active_files_context, scenario state, and overflow-only rolling summary."""
    state = load_workspace_memory(assessment_stage_dir)

    # 1. Track active workspace files (most recently touched first, excluding deletions)
    deleted_paths: set[str] = set()
    for step in latest_steps:
        if step.action == "DELETE_FILE":
            norm_del = _normalize_workspace_file(step.target_path)
            if norm_del:
                deleted_paths.add(norm_del)

    newly_touched: list[str] = []
    for raw_path in files_changed:
        norm = _normalize_workspace_file(raw_path)
        if norm and norm not in deleted_paths and norm not in newly_touched:
            newly_touched.append(norm)
    for step in latest_steps:
        if step.action == "DELETE_FILE":
            continue
        norm = _normalize_workspace_file(step.target_path)
        if norm and norm not in deleted_paths and norm not in newly_touched:
            newly_touched.append(norm)

    merged_files: list[str] = list(newly_touched)
    for existing in state.active_files_context:
        norm = _normalize_workspace_file(existing)
        if norm and norm not in deleted_paths and norm not in merged_files:
            merged_files.append(norm)
    merged_files = _prune_missing_workspace_files(merged_files, repo_dir)
    state.active_files_context = merged_files[:MAX_ACTIVE_FILES]

    # 2. Record staged scenario state when save_assessment_scenario ran
    scenario_summary = _extract_scenario_state_summary(latest_steps)
    if scenario_summary:
        state.scenario_state_summary = scenario_summary

    # 3. Sliding-window non-duplication compaction:
    #    - <= max_recent_turns: NEVER duplicate recent turns into rolling_summary
    #    - > max_recent_turns: compact ONLY overflow turns when new turns fall out of window
    if len(history) <= max_recent_turns:
        if not state.rolling_summary.strip() or state.compaction_count == 0:
            state.total_turns_archived = 0
    else:
        archived = history[:-max_recent_turns]
        if len(archived) > state.total_turns_archived:
            new_summary, new_arch_notes, new_open_issues = compact_organizer_turns(
                archived,
                state,
                api_key=api_key,
            )
            state.rolling_summary = new_summary
            state.architecture_notes = new_arch_notes
            state.open_issues = new_open_issues
            state.total_turns_archived = len(archived)
            state.compaction_count += 1

    return save_workspace_memory(assessment_stage_dir, state)


def reconcile_workspace_memory_with_repo(
    assessment_stage_dir: Path,
    repo_dir: Path,
    *,
    edited_file: str | None = None,
    deleted_path: str | None = None,
    repo_replaced: bool = False,
) -> WorkspaceMemoryState:
    """Keep WorkspaceMemoryState synchronized with manual workspace edits, deletions, and resets.

    When `repo_replaced=True`, clears stale repo-bound memory fields while strictly preserving
    Organizer `pinned_decisions` and `guardrails`.
    """
    state = load_workspace_memory(assessment_stage_dir)

    if repo_replaced:
        state.rolling_summary = ""
        state.architecture_notes = []
        state.open_issues = []
        state.scenario_state_summary = ""
        state.active_files_context = []
        state.total_turns_archived = 0
        state.compaction_count = 0

    if deleted_path:
        del_norm = _normalize_workspace_file(deleted_path)
        if del_norm:
            prefix = f"{del_norm}/"
            state.active_files_context = [
                path
                for path in state.active_files_context
                if path != del_norm and not path.startswith(prefix)
            ]

    if edited_file:
        edit_norm = _normalize_workspace_file(edited_file)
        if edit_norm:
            remaining = [path for path in state.active_files_context if path != edit_norm]
            state.active_files_context = [edit_norm, *remaining]

    if repo_dir.is_dir():
        state.active_files_context = _prune_missing_workspace_files(
            state.active_files_context,
            repo_dir,
        )
    state.active_files_context = state.active_files_context[:MAX_ACTIVE_FILES]

    return save_workspace_memory(assessment_stage_dir, state)


def format_workspace_memory_for_prompt(state: WorkspaceMemoryState) -> str:
    """Format WorkspaceMemoryState into a concise prompt section for the Organizer Agent."""
    sections: list[str] = []

    if state.rolling_summary.strip():
        sections.append(f"Rolling Context Summary:\n{state.rolling_summary.strip()}")

    if state.architecture_notes:
        notes = "\n".join(f"- {item}" for item in state.architecture_notes[:MAX_ARCHITECTURE_NOTES])
        sections.append(f"Discovered Architecture Notes:\n{notes}")

    if state.open_issues:
        issues = "\n".join(f"- {item}" for item in state.open_issues[:MAX_OPEN_ISSUES])
        sections.append(f"Open Issues & Next Steps:\n{issues}")

    if state.scenario_state_summary.strip():
        sections.append(f"Current Staged Scenario State:\n{state.scenario_state_summary.strip()}")

    if state.pinned_decisions:
        decisions = "\n".join(f"- {item}" for item in state.pinned_decisions)
        sections.append(f"Pinned Organizer Decisions (strictly honor):\n{decisions}")

    if state.active_files_context:
        sections.append(
            "Tracked Active Workspace Files: " + ", ".join(state.active_files_context[:20])
        )

    guardrail_lines = [
        f"- Prevent syntax errors: {'ENABLED' if state.guardrails.enforce_no_syntax_errors else 'RELAXED'}",
        (
            "- Isolate hidden verification tests strictly in Plane A: "
            f"{'ENABLED' if state.guardrails.enforce_hidden_test_isolation else 'RELAXED'}"
        ),
        (
            "- Natural-language candidate problem briefs (no code spoilers): "
            f"{'ENABLED' if state.guardrails.enforce_natural_language_brief else 'RELAXED'}"
        ),
    ]
    for custom in state.guardrails.custom_rules:
        guardrail_lines.append(f"- Custom Organizer Rule: {custom}")
    sections.append("Active Workspace Guardrails:\n" + "\n".join(guardrail_lines))

    return "\n\n".join(sections)


# ---------------------------------------------------------------------------
# Candidate AI Assistant Chat Memory (Plane A: control/{session_id}/chat_memory.json)
# ---------------------------------------------------------------------------


def candidate_chat_memory_path(settings: Settings, session_id: str) -> Path:
    """Return STRICTLY Plane A path for a candidate session's chat memory."""
    cleaned = (session_id or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
        raise ValueError("Invalid session_id for Plane A chat memory")
    control_dir = settings.control_session_dir(cleaned)
    plane_a_root = settings.plane_a_root.resolve()
    if not control_dir.is_relative_to(plane_a_root):
        raise ValueError("Resolved chat memory path escapes Plane A root")
    return (control_dir / "chat_memory.json").resolve()


def load_candidate_chat_memory(settings: Settings, session_id: str) -> CandidateChatMemory:
    """Load persisted CandidateChatMemory from Plane A control directory."""
    path = candidate_chat_memory_path(settings, session_id)
    if not path.is_file():
        return CandidateChatMemory(session_id=session_id)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return CandidateChatMemory.model_validate(raw)
    except (OSError, ValueError):
        return CandidateChatMemory(session_id=session_id)


def save_candidate_chat_memory(
    settings: Settings,
    memory: CandidateChatMemory,
) -> CandidateChatMemory:
    """Persist CandidateChatMemory strictly inside Plane A control directory."""
    memory.updated_at = utc_now()
    path = candidate_chat_memory_path(settings, memory.session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(memory.model_dump_json(indent=2), encoding="utf-8")
    return memory


def _summarize_candidate_turns(turns: list[CandidateChatTurn]) -> str:
    """Deterministically summarize older non-refused candidate turns for rolling context."""
    lines: list[str] = []
    idx = 0
    while idx < len(turns):
        turn = turns[idx]
        # Skip refused prompt/reply pairs so blocked injections never enter rolling LLM context
        if (
            turn.role == "user"
            and idx + 1 < len(turns)
            and turns[idx + 1].role == "assistant"
            and turns[idx + 1].content.strip() == SAFE_GUARDRAIL_REFUSAL_MD.strip()
        ):
            idx += 2
            continue
        speaker = "Candidate" if turn.role == "user" else "Assistant"
        snippet = " ".join(turn.content.strip().split())[:160]
        if snippet:
            lines.append(f"- {speaker}: {snippet}")
        idx += 1
    summary = "\n".join(lines)
    if len(summary) > MAX_ROLLING_SUMMARY_CHARS:
        summary = summary[-MAX_ROLLING_SUMMARY_CHARS:]
        nl = summary.find("\n")
        if nl != -1:
            summary = summary[nl + 1 :]
    return summary


def append_candidate_chat_turns(
    settings: Settings,
    session_id: str,
    *,
    user_content: str,
    assistant_content: str,
    referenced_files: list[str] | None = None,
    guardrail_events: list[GuardrailEvent] | None = None,
    cancelled: bool = False,
) -> CandidateChatMemory:
    """Append a user/assistant exchange + any Plane A guardrail events and persist in Plane A."""
    memory = load_candidate_chat_memory(settings, session_id)
    memory.turns.append(CandidateChatTurn(role="user", content=user_content))
    memory.turns.append(
        CandidateChatTurn(role="assistant", content=assistant_content, cancelled=cancelled)
    )

    if len(memory.turns) > CANDIDATE_MAX_STORED_TURNS:
        overflow = memory.turns[:-CANDIDATE_MAX_STORED_TURNS]
        overflow_summary = _summarize_candidate_turns(overflow)
        if overflow_summary:
            combined = (
                f"{memory.rolling_summary}\n{overflow_summary}".strip()
                if memory.rolling_summary
                else overflow_summary
            )
            memory.rolling_summary = combined[-MAX_ROLLING_SUMMARY_CHARS:]
        memory.turns = memory.turns[-CANDIDATE_MAX_STORED_TURNS:]

    if len(memory.turns) > CANDIDATE_RECENT_CONTEXT_TURNS:
        older = memory.turns[:-CANDIDATE_RECENT_CONTEXT_TURNS]
        older_summary = _summarize_candidate_turns(older)
        if older_summary:
            memory.rolling_summary = older_summary

    for rel_path in referenced_files or []:
        norm = _normalize_workspace_file(rel_path)
        if norm and norm not in memory.files_discussed:
            memory.files_discussed.append(norm)
    memory.files_discussed = memory.files_discussed[-CANDIDATE_MAX_FILES_DISCUSSED:]

    if guardrail_events:
        memory.guardrail_events.extend(guardrail_events)
        memory.guardrail_events = memory.guardrail_events[-CANDIDATE_MAX_GUARDRAIL_EVENTS:]

    return save_candidate_chat_memory(settings, memory)


def get_candidate_chat_context(
    memory: CandidateChatMemory,
    *,
    recent_limit: int = CANDIDATE_RECENT_CONTEXT_TURNS,
) -> str:
    """Build candidate-safe multi-turn conversation context for the LLM prompt.

    NEVER includes Plane A guardrail_events or organizer rules.
    """
    sections: list[str] = []
    if memory.rolling_summary.strip():
        sections.append(f"Earlier Conversation Summary:\n{memory.rolling_summary.strip()}")
    if memory.files_discussed:
        sections.append("Files Discussed Earlier: " + ", ".join(memory.files_discussed[-12:]))

    # Filter out refused prompt/reply pairs so blocked injections never contaminate follow-up prompts
    safe_turns: list[CandidateChatTurn] = []
    idx = 0
    while idx < len(memory.turns):
        turn = memory.turns[idx]
        if (
            turn.role == "user"
            and idx + 1 < len(memory.turns)
            and turns_is_refusal(memory.turns[idx + 1])
        ):
            idx += 2
            continue
        if not turns_is_refusal(turn):
            safe_turns.append(turn)
        idx += 1

    recent = safe_turns[-recent_limit:]
    if recent:
        lines = ["Recent Conversation Turns:"]
        for turn in recent:
            speaker = "Candidate" if turn.role == "user" else "Assistant"
            snippet = turn.content.strip()[:500]
            lines.append(f"- {speaker}: {snippet}")
        sections.append("\n".join(lines))

    return "\n\n".join(sections)


def turns_is_refusal(turn: CandidateChatTurn) -> bool:
    return turn.role == "assistant" and turn.content.strip() == SAFE_GUARDRAIL_REFUSAL_MD.strip()


def get_candidate_safe_turns(settings: Settings, session_id: str) -> list[dict[str, Any]]:
    """Return strictly candidate-safe turns for GET /harness/history (no guardrail_events)."""
    memory = load_candidate_chat_memory(settings, session_id)
    return [
        {
            "turn_id": t.turn_id,
            "role": t.role,
            "content": t.content,
            "created_at": t.created_at.isoformat(),
            "cancelled": t.cancelled,
        }
        for t in memory.turns
    ]
