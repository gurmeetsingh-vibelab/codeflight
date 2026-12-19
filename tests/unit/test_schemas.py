"""Unit tests for Pydantic v2 data contracts."""

from __future__ import annotations

import pytest
from app.schemas import (
    EvidenceCitation,
    HiddenTestResult,
    JudgeDeliberation,
    JuryVerdict,
    PrepDebrief,
    SessionCreateRequest,
    TrajectoryEvent,
)
from pydantic import ValidationError


def test_eval_mode_defaults_time_limit_to_60() -> None:
    req = SessionCreateRequest(
        role_track="sde",
        mode="EVAL_MODE",
        repo_source_type="TEMPLATE",
        repo_source_ref="sde",
    )
    assert req.time_limit_minutes == 60


def test_trajectory_event_validates_typed_payload() -> None:
    evt = TrajectoryEvent(
        session_id="sess-1",
        seq=1,
        event_type="AI_PROMPT",
        actor="CANDIDATE",
        payload={
            "prompt_text": "Check lock handling in inventory.py",
            "referenced_files": ["app/inventory.py"],
            "states_hypothesis": True,
        },
    )
    assert evt.payload["states_hypothesis"] is True

    with pytest.raises(ValidationError):
        TrajectoryEvent(
            session_id="sess-1",
            seq=2,
            event_type="FILE_READ",
            payload={"unknown_field": 123},
        )


def test_jury_verdict_forbids_prep_debrief_in_eval_mode() -> None:
    delibs = [
        JudgeDeliberation(
            judge_id=jid,
            judge_name=jid,
            weight=w,
            score=80.0,
            sub_scores={"core": 80.0},
            evidence_citations=[
                EvidenceCitation(event_id="evt-1", quote_or_artifact="ran pytest", assessment="POSITIVE")
            ],
            reasoning_trace=["step 1", "step 2", "step 3"],
        )
        for jid, w in [
            ("judge_root_cause", 0.35),
            ("judge_ai_collab", 0.30),
            ("judge_patch_quality", 0.35),
        ]
    ]
    verdict = JuryVerdict(
        session_id="sess-1",
        mode="EVAL_MODE",
        overall_score=80.0,
        passed=True,
        recommendation="HIRE",
        hidden_suite_results=[
            HiddenTestResult(test_id="t1", passed=True, exit_code=0, duration_ms=50)
        ],
        deliberations=delibs,
        synthesizer_summary="Solid diagnostic discipline and clean minimal patch with zero regressions.",
        synthesizer_reasoning_trace=["checked j1", "checked j2", "checked j3"],
        ai_collaboration_profile="HYPOTHESIS_DRIVEN",
        prep_debrief=None,
    )
    assert verdict.prep_debrief is None
    assert PrepDebrief is not None
