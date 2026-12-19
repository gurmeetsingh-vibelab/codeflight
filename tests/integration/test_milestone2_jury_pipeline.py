"""Integration tests for the full Milestone 2 ADK Observers + Hidden Verifier + 3-Judge Jury pipeline."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.adk import JuryPipeline
from app.chaos import inject_incident
from app.config import Settings
from app.ingestion import ingest_repository
from app.persistence import create_repository
from app.schemas import SessionConfig
from app.telemetry import TelemetryCollector

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.asyncio
async def test_jury_pipeline_strong_candidate_prep_vs_eval_mode(tmp_path: Path) -> None:
    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
    )
    repo = create_repository(settings)
    await repo.initialize()

    session = SessionConfig(
        role_track="sde",
        mode="EVAL_MODE",
        repo_source_type="TEMPLATE",
        repo_source_ref="sde",
        time_limit_minutes=60,
    )
    workspace_repo, baseline_sha = ingest_repository(
        session_id=session.session_id,
        source_type="TEMPLATE",
        source_ref="sde",
        settings=settings,
    )
    provisioned = inject_incident(
        session_id=session.session_id,
        role_track="sde",
        workspace_repo_dir=workspace_repo,
        settings=settings,
    )
    session.baseline_commit_sha = baseline_sha
    session.incident_commit_sha = provisioned.incident_commit_sha
    await repo.save_session(session)
    await repo.save_ground_truth(provisioned.ground_truth)

    collector = TelemetryCollector(repo)
    await collector.record(
        session_id=session.session_id,
        event_type="FILE_READ",
        payload={"path": "fulfillment/inventory.py"},
    )
    await collector.record(
        session_id=session.session_id,
        event_type="TEST_RUN",
        payload={"command": "pytest", "passed": 2, "failed": 0, "exit_code": 0},
    )
    await collector.record(
        session_id=session.session_id,
        event_type="HYPOTHESIS_SUBMITTED",
        payload={
            "hypothesis_text": "reserve() drops asyncio.Lock across await sleep(0) and release() misses cache.invalidate()",
            "suspected_files": ["fulfillment/inventory.py"],
        },
    )
    await collector.record(
        session_id=session.session_id,
        event_type="AI_PROMPT",
        payload={
            "prompt_id": "p-1",
            "prompt_text": "Inspect fulfillment/inventory.py reserve() lock scope and release() cache invalidation.",
            "referenced_files": ["fulfillment/inventory.py"],
            "states_hypothesis": True,
        },
    )

    # Apply canonical fix by restoring baseline inventory.py in working tree
    fixed_content = (PROJECT_ROOT / "templates" / "sde" / "fulfillment" / "inventory.py").read_text(
        encoding="utf-8"
    )
    (workspace_repo / "fulfillment" / "inventory.py").write_text(fixed_content, encoding="utf-8")

    await collector.record(
        session_id=session.session_id,
        event_type="AI_DIFF_APPLIED",
        payload={
            "prompt_id": "p-1",
            "files_modified": ["fulfillment/inventory.py"],
            "lines_added": 2,
            "lines_removed": 0,
            "reviewed_before_apply": True,
            "unified_diff": "+ async with self._lock_for(warehouse_id, sku):",
        },
    )
    await collector.record(
        session_id=session.session_id,
        event_type="TEST_RUN",
        payload={"command": "pytest", "passed": 4, "failed": 0, "exit_code": 0},
    )

    events = await collector.get_trajectory(session.session_id)
    pipeline = JuryPipeline(settings)

    # 1. EVAL_MODE: must pass, STRONG_HIRE, prep_debrief strictly None
    eval_verdict = await pipeline.evaluate_session(
        session=session,
        ground_truth=provisioned.ground_truth,
        events=events,
    )
    await repo.save_verdict(eval_verdict)
    persisted = await repo.get_verdict(session.session_id)
    assert persisted is not None
    assert persisted.passed is True
    assert persisted.recommendation == "STRONG_HIRE"
    assert persisted.ai_collaboration_profile == "HYPOTHESIS_DRIVEN"
    assert persisted.prep_debrief is None
    assert len(persisted.deliberations) == 3

    # 2. PREP_MODE: unlocks prep_debrief with GroundTruthIncident
    prep_session = session.model_copy(update={"mode": "PREP_MODE"})
    prep_verdict = await pipeline.evaluate_session(
        session=prep_session,
        ground_truth=provisioned.ground_truth,
        events=events,
    )
    assert prep_verdict.prep_debrief is not None
    assert prep_verdict.prep_debrief.ground_truth.role_track == "sde"


@pytest.mark.asyncio
async def test_jury_pipeline_passive_delegator_unfixed_fails(tmp_path: Path) -> None:
    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
    )
    repo = create_repository(settings)
    await repo.initialize()

    session = SessionConfig(
        role_track="security",
        mode="EVAL_MODE",
        repo_source_type="TEMPLATE",
        repo_source_ref="security",
    )
    workspace_repo, _ = ingest_repository(
        session_id=session.session_id,
        source_type="TEMPLATE",
        source_ref="security",
        settings=settings,
    )
    provisioned = inject_incident(
        session_id=session.session_id,
        role_track="security",
        workspace_repo_dir=workspace_repo,
        settings=settings,
    )

    collector = TelemetryCollector(repo)
    await collector.record(
        session_id=session.session_id,
        event_type="AI_PROMPT",
        payload={"prompt_text": "fix this bug"},
    )
    events = await collector.get_trajectory(session.session_id)

    verdict = await JuryPipeline(settings).evaluate_session(
        session=session,
        ground_truth=provisioned.ground_truth,
        events=events,
    )
    assert verdict.passed is False
    assert verdict.recommendation == "NO_HIRE"
    assert verdict.ai_collaboration_profile == "PASSIVE_DELEGATOR"
    assert verdict.prep_debrief is None
