"""Production Google Cloud Run persistence adapter (Firestore + Cloud Storage)."""

from __future__ import annotations

import os
from typing import Any

from app.schemas import (
    AssessmentConfig,
    GroundTruthIncident,
    JuryVerdict,
    PlatformAgentConfig,
    SessionConfig,
    TrajectoryEvent,
    default_platform_agents,
)
from app.schemas.common import utc_now


class GcpRepository:
    """Async Firestore + GCS implementation for stateless Cloud Run deployments.

    Lazily imports google-cloud libraries so local development does not require
    GCP packages or credentials.
    """

    def __init__(self, project_id: str | None = None, bucket_name: str | None = None) -> None:
        self.project_id = project_id or os.environ.get("GCP_PROJECT_ID")
        self.bucket_name = bucket_name or os.environ.get("GCS_ARTIFACTS_BUCKET", "")
        self._db: Any = None
        self._bucket: Any = None

    async def initialize(self) -> None:
        from google.cloud import firestore, storage  # type: ignore[import-untyped]

        self._query_cls: Any = firestore.Query
        self._db = firestore.AsyncClient(project=self.project_id)
        if self.bucket_name:
            self._bucket = storage.Client(project=self.project_id).bucket(self.bucket_name)

    async def save_session(self, session: SessionConfig) -> None:
        await self._db.collection("sessions").document(session.session_id).set(
            session.model_dump(mode="json")
        )

    async def get_session(self, session_id: str) -> SessionConfig | None:
        snap = await self._db.collection("sessions").document(session_id).get()
        return SessionConfig.model_validate(snap.to_dict()) if snap.exists else None

    async def list_sessions(self, limit: int = 50) -> list[SessionConfig]:
        desc = getattr(self, "_query_cls", None)
        direction = desc.DESCENDING if desc is not None else "DESCENDING"
        query = (
            self._db.collection("sessions")
            .order_by("created_at", direction=direction)
            .limit(limit)
        )
        results: list[SessionConfig] = []
        async for doc in query.stream():
            results.append(SessionConfig.model_validate(doc.to_dict()))
        return results

    async def list_sessions_by_assessment(
        self, assessment_id: str, limit: int = 100
    ) -> list[SessionConfig]:
        # Avoid requiring a manual Firestore composite index on (assessment_id, created_at).
        query = self._db.collection("sessions").where("assessment_id", "==", assessment_id)
        results: list[SessionConfig] = []
        async for doc in query.stream():
            results.append(SessionConfig.model_validate(doc.to_dict()))
        results.sort(key=lambda session: session.created_at, reverse=True)
        return results[:limit]

    async def delete_session(self, session_id: str) -> bool:
        session_ref = self._db.collection("sessions").document(session_id)
        snap = await session_ref.get()
        existed = bool(snap.exists)

        async for event_doc in session_ref.collection("events").stream():
            await event_doc.reference.delete()

        await self._db.collection("verdicts").document(session_id).delete()
        await self._db.collection("ground_truth").document(session_id).delete()
        if existed:
            await session_ref.delete()
        return existed

    async def append_event(self, event: TrajectoryEvent) -> None:
        (
            await self._db.collection("sessions")
            .document(event.session_id)
            .collection("events")
            .document(f"{event.seq:08d}")
            .set(event.model_dump(mode="json"))
        )

    async def list_events(self, session_id: str, since_seq: int = 0) -> list[TrajectoryEvent]:
        query = (
            self._db.collection("sessions")
            .document(session_id)
            .collection("events")
            .where("seq", ">", since_seq)
            .order_by("seq")
        )
        events: list[TrajectoryEvent] = []
        async for doc in query.stream():
            events.append(TrajectoryEvent.model_validate(doc.to_dict()))
        return events

    async def next_event_seq(self, session_id: str) -> int:
        events = await self.list_events(session_id=session_id, since_seq=0)
        return (events[-1].seq + 1) if events else 1

    async def save_ground_truth(self, ground_truth: GroundTruthIncident) -> None:
        await self._db.collection("ground_truth").document(ground_truth.session_id).set(
            ground_truth.model_dump(mode="json")
        )

    async def get_ground_truth(self, session_id: str) -> GroundTruthIncident | None:
        snap = await self._db.collection("ground_truth").document(session_id).get()
        return GroundTruthIncident.model_validate(snap.to_dict()) if snap.exists else None

    async def save_verdict(self, verdict: JuryVerdict) -> None:
        await self._db.collection("verdicts").document(verdict.session_id).set(
            verdict.model_dump(mode="json")
        )

    async def get_verdict(self, session_id: str) -> JuryVerdict | None:
        snap = await self._db.collection("verdicts").document(session_id).get()
        return JuryVerdict.model_validate(snap.to_dict()) if snap.exists else None

    async def save_assessment(self, assessment: AssessmentConfig) -> None:
        await self._db.collection("assessments").document(assessment.invite_code.upper()).set(
            assessment.model_dump(mode="json")
        )

    async def get_assessment_by_code(self, invite_code: str) -> AssessmentConfig | None:
        snap = await self._db.collection("assessments").document(invite_code.strip().upper()).get()
        return AssessmentConfig.model_validate(snap.to_dict()) if snap.exists else None

    async def list_assessments(self, limit: int = 50) -> list[AssessmentConfig]:
        desc = getattr(self, "_query_cls", None)
        direction = desc.DESCENDING if desc is not None else "DESCENDING"
        query = (
            self._db.collection("assessments")
            .order_by("created_at", direction=direction)
            .limit(limit)
        )
        results: list[AssessmentConfig] = []
        async for doc in query.stream():
            results.append(AssessmentConfig.model_validate(doc.to_dict()))
        return results

    async def delete_assessment(self, assessment_id: str) -> bool:
        query = self._db.collection("assessments").where("assessment_id", "==", assessment_id)
        deleted = False
        async for doc in query.stream():
            await doc.reference.delete()
            deleted = True
        await self._db.collection("organizer_workspace_state").document(assessment_id).delete()
        return deleted

    async def list_agent_configs(self) -> list[PlatformAgentConfig]:
        defaults = default_platform_agents()
        overrides: dict[str, PlatformAgentConfig] = {}
        async for doc in self._db.collection("platform_agent_configs").stream():
            cfg = PlatformAgentConfig.model_validate(doc.to_dict())
            overrides[cfg.agent_id] = cfg
        return [overrides.get(default.agent_id, default) for default in defaults]

    async def save_agent_config(self, config: PlatformAgentConfig) -> None:
        await self._db.collection("platform_agent_configs").document(config.agent_id).set(
            config.model_dump(mode="json")
        )

    async def reset_agent_configs(self) -> list[PlatformAgentConfig]:
        async for doc in self._db.collection("platform_agent_configs").stream():
            await doc.reference.delete()
        return default_platform_agents()

    async def save_organizer_memory(
        self, assessment_id: str, payload: dict[str, object]
    ) -> None:
        await (
            self._db.collection("organizer_workspace_state")
            .document(assessment_id)
            .set(
                {
                    "assessment_id": assessment_id,
                    "memory": payload,
                    "updated_at": utc_now().isoformat(),
                },
                merge=True,
            )
        )

    async def get_organizer_memory(self, assessment_id: str) -> dict[str, object] | None:
        snap = await (
            self._db.collection("organizer_workspace_state").document(assessment_id).get()
        )
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        memory = data.get("memory")
        return memory if isinstance(memory, dict) else None

    async def save_organizer_history(
        self, assessment_id: str, messages: list[dict[str, object]]
    ) -> None:
        await (
            self._db.collection("organizer_workspace_state")
            .document(assessment_id)
            .set(
                {
                    "assessment_id": assessment_id,
                    "history": messages,
                    "updated_at": utc_now().isoformat(),
                },
                merge=True,
            )
        )

    async def get_organizer_history(
        self, assessment_id: str
    ) -> list[dict[str, object]] | None:
        snap = await (
            self._db.collection("organizer_workspace_state").document(assessment_id).get()
        )
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        history = data.get("history")
        return history if isinstance(history, list) else None
