"""Chronological TrajectoryEvent collector with custom-agent-loop detection."""

from __future__ import annotations

import re
from typing import Any

from app.logging_utils import get_logger
from app.persistence.base import SessionRepository
from app.schemas.trajectory import ActorType, EventType, TrajectoryEvent

logger = get_logger("telemetry.collector", plane="PLANE_A")

CUSTOM_AGENT_PATTERN = re.compile(
    r"(agent|aider|claude|codex|gemini|openai|anthropic|langchain|langgraph|\badk\b)",
    re.IGNORECASE,
)


def detect_custom_agent_command(command: str) -> bool:
    """Heuristic detecting when a candidate runs a custom AI agent script in the terminal."""
    return bool(CUSTOM_AGENT_PATTERN.search(command))


class TelemetryCollector:
    """Validates, sequences, and persists candidate & AI harness trajectory events."""

    def __init__(self, repository: SessionRepository) -> None:
        self.repository = repository

    async def record(
        self,
        *,
        session_id: str,
        event_type: EventType,
        payload: dict[str, Any],
        actor: ActorType = "CANDIDATE",
    ) -> TrajectoryEvent:
        """Persist a single validated TrajectoryEvent with monotonic sequence numbering."""
        enriched_payload = dict(payload)
        resolved_actor = actor

        if event_type == "TERMINAL_CMD":
            cmd = str(enriched_payload.get("command", ""))
            is_custom = detect_custom_agent_command(cmd)
            enriched_payload["detected_custom_agent"] = is_custom
            if is_custom and actor == "CANDIDATE":
                resolved_actor = "CUSTOM_AGENT_SCRIPT"

        seq = await self.repository.next_event_seq(session_id)
        event = TrajectoryEvent(
            session_id=session_id,
            seq=seq,
            event_type=event_type,
            actor=resolved_actor,
            payload=enriched_payload,
        )
        await self.repository.append_event(event)
        logger.info(
            "Recorded %s (seq=%d, actor=%s)",
            event_type,
            seq,
            resolved_actor,
            extra={"session_id": session_id},
        )
        return event

    async def get_trajectory(
        self, session_id: str, since_seq: int = 0
    ) -> list[TrajectoryEvent]:
        """Return chronological trajectory events for a session."""
        return await self.repository.list_events(session_id=session_id, since_seq=since_seq)
