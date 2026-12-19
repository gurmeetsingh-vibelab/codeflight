"""Abstract async persistence repository interfaces for local & Cloud Run parity."""

from __future__ import annotations

from typing import Protocol

from app.schemas import (
    AssessmentConfig,
    GroundTruthIncident,
    JuryVerdict,
    PlatformAgentConfig,
    SessionConfig,
    TrajectoryEvent,
)


class SessionRepository(Protocol):
    """Unified async storage contract for sessions, trajectories, ground truth, and verdicts."""

    async def initialize(self) -> None:
        """Create tables/collections if needed."""
        ...

    async def save_session(self, session: SessionConfig) -> None:
        ...

    async def get_session(self, session_id: str) -> SessionConfig | None:
        ...

    async def list_sessions(self, limit: int = 50) -> list[SessionConfig]:
        ...

    async def list_sessions_by_assessment(
        self, assessment_id: str, limit: int = 100
    ) -> list[SessionConfig]:
        ...

    async def delete_session(self, session_id: str) -> bool:
        ...

    async def append_event(self, event: TrajectoryEvent) -> None:
        ...

    async def list_events(self, session_id: str, since_seq: int = 0) -> list[TrajectoryEvent]:
        ...

    async def next_event_seq(self, session_id: str) -> int:
        ...

    async def save_ground_truth(self, ground_truth: GroundTruthIncident) -> None:
        ...

    async def get_ground_truth(self, session_id: str) -> GroundTruthIncident | None:
        ...

    async def save_verdict(self, verdict: JuryVerdict) -> None:
        ...

    async def get_verdict(self, session_id: str) -> JuryVerdict | None:
        ...

    async def save_assessment(self, assessment: AssessmentConfig) -> None:
        ...

    async def get_assessment_by_code(self, invite_code: str) -> AssessmentConfig | None:
        ...

    async def list_assessments(self, limit: int = 50) -> list[AssessmentConfig]:
        ...

    async def delete_assessment(self, assessment_id: str) -> bool:
        ...

    async def list_agent_configs(self) -> list[PlatformAgentConfig]:
        ...

    async def save_agent_config(self, config: PlatformAgentConfig) -> None:
        ...

    async def reset_agent_configs(self) -> list[PlatformAgentConfig]:
        ...

    async def save_organizer_memory(
        self, assessment_id: str, payload: dict[str, object]
    ) -> None:
        ...

    async def get_organizer_memory(self, assessment_id: str) -> dict[str, object] | None:
        ...

    async def save_organizer_history(
        self, assessment_id: str, messages: list[dict[str, object]]
    ) -> None:
        ...

    async def get_organizer_history(
        self, assessment_id: str
    ) -> list[dict[str, object]] | None:
        ...
