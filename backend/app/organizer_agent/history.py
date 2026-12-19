"""Plane A persistence for Organizer Workspace Agent conversation & cited step logs."""

from __future__ import annotations

import json
from pathlib import Path

from app.organizer_agent.schemas import OrganizerAgentMessage

MAX_HISTORY_MESSAGES = 60


def history_file_path(assessment_stage_dir: Path) -> Path:
    """Return Plane A path for an assessment's organizer agent history."""
    return (assessment_stage_dir / "agent_history.json").resolve()


def load_agent_history(assessment_stage_dir: Path) -> list[OrganizerAgentMessage]:
    """Load persisted conversation turns from Plane A staging directory."""
    path = history_file_path(assessment_stage_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        return [OrganizerAgentMessage.model_validate(item) for item in raw]
    except (OSError, ValueError):
        return []


def save_agent_history(
    assessment_stage_dir: Path,
    messages: list[OrganizerAgentMessage],
) -> list[OrganizerAgentMessage]:
    """Overwrite persisted organizer agent conversation history safely inside Plane A."""
    trimmed = messages[-MAX_HISTORY_MESSAGES:]
    path = history_file_path(assessment_stage_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [m.model_dump(mode="json") for m in trimmed]
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return trimmed


def append_agent_messages(
    assessment_stage_dir: Path,
    messages: list[OrganizerAgentMessage],
) -> list[OrganizerAgentMessage]:
    """Append new user/assistant turns and persist safely inside Plane A."""
    existing = load_agent_history(assessment_stage_dir)
    combined = (existing + messages)[-MAX_HISTORY_MESSAGES:]
    return save_agent_history(assessment_stage_dir, combined)


def clear_agent_history(assessment_stage_dir: Path) -> None:
    """Clear persisted organizer agent conversation history for an assessment."""
    path = history_file_path(assessment_stage_dir)
    if path.is_file():
        path.unlink()
