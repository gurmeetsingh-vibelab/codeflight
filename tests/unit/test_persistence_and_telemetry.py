"""Unit tests for dual-backend persistence, telemetry collector, and Socratic Coach mode guard."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.adk import EvalModeForbiddenError, SocraticCoachAgent
from app.chaos import inject_incident
from app.config import Settings
from app.ingestion import ingest_repository
from app.persistence import create_repository
from app.schemas import SessionConfig
from app.telemetry import TelemetryCollector

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_sqlite_persistence_and_telemetry_roundtrip(tmp_path: Path) -> None:
    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
    )
    repo = create_repository(settings)
    await repo.initialize()

    session = SessionConfig(
        role_track="sde",
        mode="PREP_MODE",
        repo_source_type="TEMPLATE",
        repo_source_ref="sde",
    )
    await repo.save_session(session)
    loaded = await repo.get_session(session.session_id)
    assert loaded is not None
    assert loaded.session_id == session.session_id

    collector = TelemetryCollector(repo)
    e1 = await collector.record(
        session_id=session.session_id,
        event_type="FILE_READ",
        payload={"path": "fulfillment/inventory.py"},
    )
    e2 = await collector.record(
        session_id=session.session_id,
        event_type="TERMINAL_CMD",
        payload={"command": "python custom_agent.py --diagnose"},
    )
    assert e1.seq == 1
    assert e2.seq == 2
    assert e2.actor == "CUSTOM_AGENT_SCRIPT"
    assert e2.payload["detected_custom_agent"] is True

    events = await collector.get_trajectory(session.session_id)
    assert [e.seq for e in events] == [1, 2]


@pytest.mark.asyncio
async def test_socratic_coach_blocks_eval_mode(tmp_path: Path) -> None:
    settings = Settings(
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
    )
    workspace_repo, _ = ingest_repository(
        session_id="coach-test",
        source_type="TEMPLATE",
        source_ref="security",
        settings=settings,
    )
    provisioned = inject_incident(
        session_id="coach-test",
        role_track="security",
        workspace_repo_dir=workspace_repo,
        settings=settings,
    )

    coach = SocraticCoachAgent(settings)
    prep_session = SessionConfig(
        session_id="coach-test",
        role_track="security",
        mode="PREP_MODE",
        repo_source_type="TEMPLATE",
        repo_source_ref="security",
    )
    hint = await coach.generate_hint(
        session=prep_session,
        ground_truth=provisioned.ground_truth,
        level=1,
    )
    assert hint.hint_level == 1
    assert len(hint.guiding_questions) >= 1

    eval_session = prep_session.model_copy(update={"mode": "EVAL_MODE"})
    with pytest.raises(EvalModeForbiddenError):
        await coach.generate_hint(
            session=eval_session,
            ground_truth=provisioned.ground_truth,
            level=1,
        )
