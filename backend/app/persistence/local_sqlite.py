"""Local development persistence backed by SQLite (aiosqlite) + Plane A JSON files."""

from __future__ import annotations

import json
from pathlib import Path

import aiosqlite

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

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trajectory_events (
    event_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE(session_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_events_session_seq
    ON trajectory_events(session_id, seq);

CREATE TABLE IF NOT EXISTS verdicts (
    session_id TEXT PRIMARY KEY,
    evaluated_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assessments (
    assessment_id TEXT PRIMARY KEY,
    invite_code TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_agent_configs (
    agent_id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS organizer_workspace_state (
    assessment_id TEXT PRIMARY KEY,
    memory_json TEXT,
    history_json TEXT,
    updated_at TEXT NOT NULL
);
"""


class LocalSqliteRepository:
    """Async SQLite repository for local development and CI tests."""

    def __init__(self, db_path: Path, control_root: Path) -> None:
        self.db_path = db_path
        self.control_root = control_root

    async def initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.control_root.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(SCHEMA_SQL)
            await db.commit()

    async def save_session(self, session: SessionConfig) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO sessions (session_id, created_at, payload_json)
                VALUES (?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET payload_json = excluded.payload_json
                """,
                (session.session_id, session.created_at.isoformat(), session.model_dump_json()),
            )
            await db.commit()

    async def get_session(self, session_id: str) -> SessionConfig | None:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT payload_json FROM sessions WHERE session_id = ?", (session_id,)
            )
            row = await cursor.fetchone()
            return SessionConfig.model_validate_json(row[0]) if row else None

    async def list_sessions(self, limit: int = 50) -> list[SessionConfig]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT payload_json FROM sessions ORDER BY created_at DESC LIMIT ?", (limit,)
            )
            rows = await cursor.fetchall()
            return [SessionConfig.model_validate_json(r[0]) for r in rows]

    async def list_sessions_by_assessment(
        self, assessment_id: str, limit: int = 100
    ) -> list[SessionConfig]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT payload_json FROM sessions
                WHERE json_extract(payload_json, '$.assessment_id') = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (assessment_id, limit),
            )
            rows = await cursor.fetchall()
            return [SessionConfig.model_validate_json(r[0]) for r in rows]

    async def delete_session(self, session_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                (session_id,),
            )
            existed = cursor.rowcount > 0
            await db.execute(
                "DELETE FROM trajectory_events WHERE session_id = ?",
                (session_id,),
            )
            await db.execute(
                "DELETE FROM verdicts WHERE session_id = ?",
                (session_id,),
            )
            await db.commit()
            return existed

    async def append_event(self, event: TrajectoryEvent) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO trajectory_events
                    (event_id, session_id, seq, timestamp, event_type, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.session_id,
                    event.seq,
                    event.timestamp.isoformat(),
                    event.event_type,
                    event.model_dump_json(),
                ),
            )
            await db.commit()

    async def list_events(self, session_id: str, since_seq: int = 0) -> list[TrajectoryEvent]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """
                SELECT payload_json FROM trajectory_events
                WHERE session_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (session_id, since_seq),
            )
            rows = await cursor.fetchall()
            return [TrajectoryEvent.model_validate_json(r[0]) for r in rows]

    async def next_event_seq(self, session_id: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM trajectory_events WHERE session_id = ?",
                (session_id,),
            )
            row = await cursor.fetchone()
            return int(row[0]) if row else 1

    async def save_ground_truth(self, ground_truth: GroundTruthIncident) -> None:
        gt_dir = (self.control_root / ground_truth.session_id / "ground_truth").resolve()
        gt_dir.mkdir(parents=True, exist_ok=True)
        (gt_dir / "GroundTruthIncident.json").write_text(
            ground_truth.model_dump_json(indent=2), encoding="utf-8"
        )

    async def get_ground_truth(self, session_id: str) -> GroundTruthIncident | None:
        gt_file = (self.control_root / session_id / "ground_truth" / "GroundTruthIncident.json").resolve()
        if not gt_file.is_file():
            return None
        return GroundTruthIncident.model_validate_json(gt_file.read_text(encoding="utf-8"))

    async def save_verdict(self, verdict: JuryVerdict) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO verdicts (session_id, evaluated_at, payload_json)
                VALUES (?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    evaluated_at = excluded.evaluated_at,
                    payload_json = excluded.payload_json
                """,
                (verdict.session_id, verdict.evaluated_at.isoformat(), verdict.model_dump_json()),
            )
            await db.commit()

    async def get_verdict(self, session_id: str) -> JuryVerdict | None:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT payload_json FROM verdicts WHERE session_id = ?", (session_id,)
            )
            row = await cursor.fetchone()
            return JuryVerdict.model_validate_json(row[0]) if row else None

    async def save_assessment(self, assessment: AssessmentConfig) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO assessments (assessment_id, invite_code, created_at, payload_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(assessment_id) DO UPDATE SET payload_json = excluded.payload_json
                """,
                (
                    assessment.assessment_id,
                    assessment.invite_code.upper(),
                    assessment.created_at.isoformat(),
                    assessment.model_dump_json(),
                ),
            )
            await db.commit()

    async def get_assessment_by_code(self, invite_code: str) -> AssessmentConfig | None:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT payload_json FROM assessments WHERE invite_code = ?",
                (invite_code.strip().upper(),),
            )
            row = await cursor.fetchone()
            return AssessmentConfig.model_validate_json(row[0]) if row else None

    async def list_assessments(self, limit: int = 50) -> list[AssessmentConfig]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT payload_json FROM assessments ORDER BY created_at DESC LIMIT ?",
                (limit,),
            )
            rows = await cursor.fetchall()
            return [AssessmentConfig.model_validate_json(r[0]) for r in rows]

    async def delete_assessment(self, assessment_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "DELETE FROM assessments WHERE assessment_id = ?",
                (assessment_id,),
            )
            existed = cursor.rowcount > 0
            await db.execute(
                "DELETE FROM organizer_workspace_state WHERE assessment_id = ?",
                (assessment_id,),
            )
            await db.commit()
            return existed

    async def list_agent_configs(self) -> list[PlatformAgentConfig]:
        defaults = default_platform_agents()
        overrides: dict[str, PlatformAgentConfig] = {}
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute("SELECT payload_json FROM platform_agent_configs")
            rows = await cursor.fetchall()
            for row in rows:
                cfg = PlatformAgentConfig.model_validate_json(row[0])
                overrides[cfg.agent_id] = cfg
            missing = [default for default in defaults if default.agent_id not in overrides]
            if missing:
                await db.executemany(
                    """
                    INSERT OR IGNORE INTO platform_agent_configs (agent_id, updated_at, payload_json)
                    VALUES (?, ?, ?)
                    """,
                    [
                        (cfg.agent_id, cfg.updated_at.isoformat(), cfg.model_dump_json())
                        for cfg in missing
                    ],
                )
                await db.commit()
        return [overrides.get(default.agent_id, default) for default in defaults]

    async def save_agent_config(self, config: PlatformAgentConfig) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO platform_agent_configs (agent_id, updated_at, payload_json)
                VALUES (?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    payload_json = excluded.payload_json
                """,
                (config.agent_id, config.updated_at.isoformat(), config.model_dump_json()),
            )
            await db.commit()

    async def reset_agent_configs(self) -> list[PlatformAgentConfig]:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM platform_agent_configs")
            await db.commit()
        return default_platform_agents()

    async def save_organizer_memory(
        self, assessment_id: str, payload: dict[str, object]
    ) -> None:
        now = utc_now().isoformat()
        serialized = json.dumps(payload)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO organizer_workspace_state
                    (assessment_id, memory_json, history_json, updated_at)
                VALUES (?, ?, NULL, ?)
                ON CONFLICT(assessment_id) DO UPDATE SET
                    memory_json = excluded.memory_json,
                    updated_at = excluded.updated_at
                """,
                (assessment_id, serialized, now),
            )
            await db.commit()

    async def get_organizer_memory(self, assessment_id: str) -> dict[str, object] | None:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT memory_json FROM organizer_workspace_state WHERE assessment_id = ?",
                (assessment_id,),
            )
            row = await cursor.fetchone()
            if not row or row[0] is None:
                return None
            parsed = json.loads(row[0])
            return parsed if isinstance(parsed, dict) else None

    async def save_organizer_history(
        self, assessment_id: str, messages: list[dict[str, object]]
    ) -> None:
        now = utc_now().isoformat()
        serialized = json.dumps(messages)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO organizer_workspace_state
                    (assessment_id, memory_json, history_json, updated_at)
                VALUES (?, NULL, ?, ?)
                ON CONFLICT(assessment_id) DO UPDATE SET
                    history_json = excluded.history_json,
                    updated_at = excluded.updated_at
                """,
                (assessment_id, serialized, now),
            )
            await db.commit()

    async def get_organizer_history(
        self, assessment_id: str
    ) -> list[dict[str, object]] | None:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                "SELECT history_json FROM organizer_workspace_state WHERE assessment_id = ?",
                (assessment_id,),
            )
            row = await cursor.fetchone()
            if not row or row[0] is None:
                return None
            parsed = json.loads(row[0])
            return parsed if isinstance(parsed, list) else None
