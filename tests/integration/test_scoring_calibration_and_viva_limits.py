"""Integration tests for anti-inflation level/role scoring, custom weightages, guidelines API, and bounded Voice Viva."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.adk import JuryPipeline
from app.adk.scoring_profiles import default_scoring_rubric_for
from app.chaos import inject_incident
from app.config import Settings
from app.ingestion import ingest_repository
from app.main import create_app
from app.persistence import create_repository
from app.schemas import ScoringGuidelinesResponse, ScoringRubricConfig, SessionConfig
from app.telemetry import TelemetryCollector
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_settings(tmp_path: Path, name: str = "scoring_viva.db") -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / name,
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key="",
        antigravity_api_key="",
    )


async def _provision_template_session(
    *,
    settings: Settings,
    role_track: str = "sde",
    template_ref: str = "sde",
    difficulty: str = "senior",
    scoring_rubric: ScoringRubricConfig | None = None,
) -> tuple[SessionConfig, Path, object, object]:
    repo = create_repository(settings)
    await repo.initialize()

    session = SessionConfig(
        role_track=role_track,  # type: ignore[arg-type]
        mode="EVAL_MODE",
        repo_source_type="TEMPLATE",
        repo_source_ref=template_ref,
        difficulty=difficulty,  # type: ignore[arg-type]
        time_limit_minutes=60,
        scoring_rubric=scoring_rubric,
    )
    workspace_repo, baseline_sha = ingest_repository(
        session_id=session.session_id,
        source_type="TEMPLATE",
        source_ref=template_ref,
        settings=settings,
    )
    provisioned = inject_incident(
        session_id=session.session_id,
        role_track=role_track,
        workspace_repo_dir=workspace_repo,
        settings=settings,
    )
    session.baseline_commit_sha = baseline_sha
    session.incident_commit_sha = provisioned.incident_commit_sha
    await repo.save_session(session)
    await repo.save_ground_truth(provisioned.ground_truth)
    return session, workspace_repo, provisioned, repo


@pytest.mark.asyncio
async def test_anti_inflation_blank_submission_unrelated_edit_and_genuine_solo_engineer(
    tmp_path: Path,
) -> None:
    """Verify zero-work scores ~0, README-only edit gets 0 target_precision, and genuine solo fix passes >= 80."""
    # 1. Blank / zero-work submission (0 events, 0 edits, failed hidden tests)
    blank_settings = _make_settings(tmp_path / "blank")
    blank_session, _, blank_prov, _ = await _provision_template_session(
        settings=blank_settings,
        role_track="sde",
        template_ref="sde",
        difficulty="senior",
    )
    blank_verdict = await JuryPipeline(blank_settings).evaluate_session(
        session=blank_session,
        ground_truth=blank_prov.ground_truth,
        events=[],
    )
    assert blank_verdict.overall_score <= 10.0
    assert blank_verdict.overall_score == 0.0
    assert blank_verdict.passed is False
    assert blank_verdict.recommendation == "NO_HIRE"
    assert blank_verdict.ai_collaboration_profile == "SOLO_ENGINEER"
    for deliberation in blank_verdict.deliberations:
        assert deliberation.score == 0.0

    # 2. Editing ONLY an unrelated file (README.md) must NOT receive 100.0 target_precision
    readme_settings = _make_settings(tmp_path / "readme_only")
    readme_session, readme_workspace, readme_prov, readme_repo = await _provision_template_session(
        settings=readme_settings,
        role_track="sde",
        template_ref="sde",
        difficulty="senior",
    )
    readme_path = readme_workspace / "README.md"
    existing_readme = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else ""
    readme_path.write_text(existing_readme + "\nUnrelated documentation touch.\n", encoding="utf-8")

    readme_collector = TelemetryCollector(readme_repo)
    await readme_collector.record(
        session_id=readme_session.session_id,
        event_type="FILE_EDIT",
        payload={
            "path": "README.md",
            "lines_added": 1,
            "lines_removed": 0,
            "unified_diff": "+Unrelated documentation touch.",
        },
    )
    readme_events = await readme_collector.get_trajectory(readme_session.session_id)
    readme_verdict = await JuryPipeline(readme_settings).evaluate_session(
        session=readme_session,
        ground_truth=readme_prov.ground_truth,
        events=readme_events,
    )
    patch_judge = next(
        d for d in readme_verdict.deliberations if d.judge_id == "judge_patch_quality"
    )
    assert patch_judge.sub_scores["target_precision"] == 0.0
    assert patch_judge.sub_scores["target_precision"] != 100.0
    assert readme_verdict.passed is False
    assert readme_verdict.recommendation == "NO_HIRE"
    assert readme_verdict.overall_score <= 15.0

    # 3. Genuine solo engineer (reads affected files + runs tests + fixes bug cleanly) earns >= 80 & passes
    solo_settings = _make_settings(tmp_path / "solo_strong")
    solo_session, solo_workspace, solo_prov, solo_repo = await _provision_template_session(
        settings=solo_settings,
        role_track="sde",
        template_ref="sde",
        difficulty="senior",
    )
    solo_collector = TelemetryCollector(solo_repo)
    await solo_collector.record(
        session_id=solo_session.session_id,
        event_type="FILE_READ",
        payload={"path": "fulfillment/inventory.py"},
    )
    await solo_collector.record(
        session_id=solo_session.session_id,
        event_type="TEST_RUN",
        payload={"command": "pytest", "passed": 1, "failed": 2, "exit_code": 1},
    )
    clean_inventory = (PROJECT_ROOT / "templates" / "sde" / "fulfillment" / "inventory.py").read_text(
        encoding="utf-8"
    )
    (solo_workspace / "fulfillment" / "inventory.py").write_text(clean_inventory, encoding="utf-8")
    await solo_collector.record(
        session_id=solo_session.session_id,
        event_type="FILE_EDIT",
        payload={
            "path": "fulfillment/inventory.py",
            "lines_added": 4,
            "lines_removed": 2,
            "unified_diff": "+ async with self._lock_for(warehouse_id, sku):",
        },
    )
    await solo_collector.record(
        session_id=solo_session.session_id,
        event_type="TEST_RUN",
        payload={"command": "pytest", "passed": 4, "failed": 0, "exit_code": 0},
    )
    solo_events = await solo_collector.get_trajectory(solo_session.session_id)
    solo_verdict = await JuryPipeline(solo_settings).evaluate_session(
        session=solo_session,
        ground_truth=solo_prov.ground_truth,
        events=solo_events,
    )
    assert solo_verdict.ai_collaboration_profile == "SOLO_ENGINEER"
    assert solo_verdict.overall_score >= 80.0
    assert solo_verdict.passed is True
    assert solo_verdict.recommendation in {"HIRE", "STRONG_HIRE"}
    solo_patch = next(d for d in solo_verdict.deliberations if d.judge_id == "judge_patch_quality")
    solo_ai = next(d for d in solo_verdict.deliberations if d.judge_id == "judge_ai_collab")
    assert solo_patch.sub_scores["target_precision"] == 100.0
    assert solo_ai.score >= 70.0


@pytest.mark.asyncio
async def test_level_and_role_calibration_freshman_university_vs_staff_security(
    tmp_path: Path,
) -> None:
    """Verify level/role rubric presets, academic_band, partial-credit gate, and security focus notes."""
    freshman_rubric = default_scoring_rubric_for("freshman", "academic_intro")
    assert freshman_rubric.evaluation_context == "UNIVERSITY_EXAM"
    assert freshman_rubric.preset_id == "university_year1"
    assert freshman_rubric.require_must_pass_tests is False
    assert freshman_rubric.pass_threshold < 65.0
    assert freshman_rubric.voice_viva_separate_score is True
    assert freshman_rubric.weight_voice_viva == 0.0

    freshman_no_ai = default_scoring_rubric_for(
        "freshman", "academic_intro", ai_harness_enabled=False
    )
    assert freshman_no_ai.weight_ai_collab == 0.0
    assert round(
        freshman_no_ai.weight_patch_and_tests + freshman_no_ai.weight_root_cause, 2
    ) == 1.0

    staff_security_rubric = default_scoring_rubric_for("staff", "security")
    staff_sde_rubric = default_scoring_rubric_for("staff", "sde")
    assert staff_security_rubric.evaluation_context == "INDUSTRY_HIRING"
    assert staff_security_rubric.preset_id == "industry_staff"
    assert staff_security_rubric.require_must_pass_tests is True
    assert staff_security_rubric.pass_threshold >= 75.0
    assert staff_security_rubric.pass_threshold > freshman_rubric.pass_threshold
    assert staff_security_rubric.weight_root_cause > staff_sde_rubric.weight_root_cause

    # Evaluate a University Year-1 session end-to-end and verify academic_band + calibration metadata
    uni_settings = _make_settings(tmp_path / "uni_freshman")
    uni_session, uni_workspace, uni_prov, uni_repo = await _provision_template_session(
        settings=uni_settings,
        role_track="cs_foundations",
        template_ref="sde",
        difficulty="academic_foundations",
    )
    uni_collector = TelemetryCollector(uni_repo)
    await uni_collector.record(
        session_id=uni_session.session_id,
        event_type="FILE_READ",
        payload={"path": "fulfillment/inventory.py"},
    )
    await uni_collector.record(
        session_id=uni_session.session_id,
        event_type="TEST_RUN",
        payload={"command": "pytest", "passed": 1, "failed": 2, "exit_code": 1},
    )
    clean_inventory = (PROJECT_ROOT / "templates" / "sde" / "fulfillment" / "inventory.py").read_text(
        encoding="utf-8"
    )
    (uni_workspace / "fulfillment" / "inventory.py").write_text(clean_inventory, encoding="utf-8")
    await uni_collector.record(
        session_id=uni_session.session_id,
        event_type="FILE_EDIT",
        payload={
            "path": "fulfillment/inventory.py",
            "lines_added": 4,
            "lines_removed": 2,
            "unified_diff": "+ async with self._lock_for(warehouse_id, sku):",
        },
    )
    await uni_collector.record(
        session_id=uni_session.session_id,
        event_type="TEST_RUN",
        payload={"command": "pytest", "passed": 4, "failed": 0, "exit_code": 0},
    )
    uni_events = await uni_collector.get_trajectory(uni_session.session_id)
    uni_verdict = await JuryPipeline(uni_settings).evaluate_session(
        session=uni_session,
        ground_truth=uni_prov.ground_truth,
        events=uni_events,
    )
    assert uni_verdict.scoring_breakdown is not None
    assert uni_verdict.scoring_breakdown.evaluation_context == "UNIVERSITY_EXAM"
    assert uni_verdict.scoring_breakdown.require_must_pass_tests is False
    assert uni_verdict.scoring_breakdown.pass_threshold == freshman_rubric.pass_threshold
    assert uni_verdict.scoring_breakdown.academic_band is not None
    assert uni_verdict.scoring_breakdown.academic_band.startswith("A")
    assert uni_verdict.passed is True

    # Evaluate a Staff Security session end-to-end and verify stricter bar & security role focus notes
    sec_settings = _make_settings(tmp_path / "staff_security")
    sec_session, _, sec_prov, sec_repo = await _provision_template_session(
        settings=sec_settings,
        role_track="security",
        template_ref="security",
        difficulty="staff",
    )
    sec_events = await TelemetryCollector(sec_repo).get_trajectory(sec_session.session_id)
    sec_verdict = await JuryPipeline(sec_settings).evaluate_session(
        session=sec_session,
        ground_truth=sec_prov.ground_truth,
        events=sec_events,
    )
    assert sec_verdict.scoring_breakdown is not None
    assert sec_verdict.scoring_breakdown.evaluation_context == "INDUSTRY_HIRING"
    assert sec_verdict.scoring_breakdown.academic_band is None
    assert sec_verdict.scoring_breakdown.require_must_pass_tests is True
    assert sec_verdict.scoring_breakdown.pass_threshold == staff_security_rubric.pass_threshold
    joined_notes = " ".join(sec_verdict.scoring_breakdown.role_focus_notes).lower()
    assert "security" in joined_notes
    assert "staff/principal" in joined_notes


def test_organizer_custom_rubric_persistence_and_separate_vs_blended_voice_viva(
    tmp_path: Path,
) -> None:
    """Verify custom scoring_rubric persists create->PATCH->join->submit and handles separate vs blended Viva."""
    settings = _make_settings(tmp_path)
    clean_inventory = (PROJECT_ROOT / "templates" / "sde" / "fulfillment" / "inventory.py").read_text(
        encoding="utf-8"
    )

    with TestClient(create_app(settings)) as client:
        # 0. Reject all-zero scoring weights cleanly via Pydantic validation (422)
        invalid_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Invalid Zero Weight Rubric",
                "organization_name": "RubricCorp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "scoring_rubric": {
                    "preset_id": "custom",
                    "evaluation_context": "INDUSTRY_HIRING",
                    "weight_patch_and_tests": 0.0,
                    "weight_root_cause": 0.0,
                    "weight_ai_collab": 0.0,
                    "weight_voice_viva": 0.0,
                    "voice_viva_separate_score": True,
                    "pass_threshold": 70.0,
                    "require_must_pass_tests": True,
                },
            },
        )
        assert invalid_res.status_code == 422

        # 1. Create assessment with initial custom scoring_rubric, then PATCH to updated separate-Viva rubric
        initial_rubric = {
            "preset_id": "custom_initial",
            "evaluation_context": "INDUSTRY_HIRING",
            "weight_patch_and_tests": 0.50,
            "weight_root_cause": 0.30,
            "weight_ai_collab": 0.20,
            "weight_voice_viva": 0.0,
            "voice_viva_separate_score": True,
            "pass_threshold": 68.0,
            "require_must_pass_tests": True,
        }
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Custom Rubric & Viva Scoring Test",
                "organization_name": "RubricCorp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "difficulty": "senior",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "voice_viva_enabled": True,
                "voice_viva_depth": "STANDARD",
                "voice_viva_max_followups": 1,
                "voice_viva_questions": ["Explain the inventory reserve fix."],
                "scoring_rubric": initial_rubric,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]
        assert assessment["scoring_rubric"]["preset_id"] == "custom_initial"
        assert assessment["scoring_rubric"]["weight_patch_and_tests"] == 0.50

        separate_rubric = {
            "preset_id": "custom_separate_viva",
            "evaluation_context": "INDUSTRY_HIRING",
            "weight_patch_and_tests": 0.55,
            "weight_root_cause": 0.25,
            "weight_ai_collab": 0.20,
            "weight_voice_viva": 0.0,
            "voice_viva_separate_score": True,
            "pass_threshold": 66.0,
            "require_must_pass_tests": True,
        }
        patch_sep = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={"scoring_rubric": separate_rubric},
        )
        assert patch_sep.status_code == 200
        assert patch_sep.json()["assessment"]["scoring_rubric"] == separate_rubric

        # 2. Candidate A joins -> verify scoring_rubric propagated into SessionConfig
        join_sep = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Ada Separate", "candidate_email": "ada.sep@rubric.dev"},
        )
        assert join_sep.status_code == 201
        sep_session = join_sep.json()["session"]
        sep_sid = sep_session["session_id"]
        assert sep_session["scoring_rubric"] == separate_rubric

        # Perform strong code fix (read affected file -> edit -> fix) + submit low-scoring Viva transcript
        assert (
            client.get(
                f"/api/v1/sessions/{sep_sid}/files/content",
                params={"path": "fulfillment/inventory.py"},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/sessions/{sep_sid}/files/content",
                json={"path": "fulfillment/inventory.py", "content": clean_inventory},
            ).status_code
            == 200
        )
        # Submit deliberately weak Viva answer so any blending would noticeably drop overall_score
        viva_sep = client.post(
            f"/api/v1/sessions/{sep_sid}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": "um idk",
                "duration_seconds": "4.0",
                "is_follow_up": "false",
            },
        )
        assert viva_sep.status_code == 200

        submit_sep = client.post(f"/api/v1/sessions/{sep_sid}/submit")
        assert submit_sep.status_code == 200
        assert submit_sep.json()["status"] == "COMPLETED"
        sep_verdict_res = client.get(f"/api/v1/sessions/{sep_sid}/verdict")
        assert sep_verdict_res.status_code == 200
        sep_verdict = sep_verdict_res.json()
        sep_breakdown = sep_verdict["scoring_breakdown"]
        assert sep_breakdown is not None
        assert sep_breakdown["preset_id"] == "custom_separate_viva"
        assert sep_breakdown["voice_viva_blended"] is False
        assert sep_breakdown["voice_viva_score"] is not None
        assert sep_breakdown["voice_viva_score"] <= 10.0
        assert sep_breakdown["applied_weights"] == {
            "patch_and_tests": 0.55,
            "root_cause": 0.25,
            "ai_collab": 0.2,
            "voice_viva": 0.0,
        }

        sep_by_id = {d["judge_id"]: d for d in sep_verdict["deliberations"]}
        expected_sep_score = round(
            0.55 * sep_by_id["judge_patch_quality"]["score"]
            + 0.25 * sep_by_id["judge_root_cause"]["score"]
            + 0.20 * sep_by_id["judge_ai_collab"]["score"],
            1,
        )
        assert sep_verdict["overall_score"] == pytest.approx(expected_sep_score, abs=0.1)

        # Confirm Organizer report surfaces the exact same scoring_breakdown & independent Viva score
        org_report = client.get(f"/api/v1/organizer/sessions/{sep_sid}/report")
        assert org_report.status_code == 200
        report_json = org_report.json()
        assert report_json["verdict"]["scoring_breakdown"] == sep_breakdown
        assert (
            report_json["voice_viva"]["avg_overall_score"]
            == sep_breakdown["voice_viva_score"]
        )

        # 3. PATCH assessment to blended Voice Viva (weight_voice_viva = 0.25)
        blended_rubric = {
            "preset_id": "custom_blended_viva",
            "evaluation_context": "INDUSTRY_HIRING",
            "weight_patch_and_tests": 0.35,
            "weight_root_cause": 0.25,
            "weight_ai_collab": 0.15,
            "weight_voice_viva": 0.25,
            "voice_viva_separate_score": False,
            "pass_threshold": 60.0,
            "require_must_pass_tests": True,
        }
        patch_blend = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={"scoring_rubric": blended_rubric},
        )
        assert patch_blend.status_code == 200
        assert patch_blend.json()["assessment"]["scoring_rubric"] == blended_rubric

        join_blend = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Alan Blended", "candidate_email": "alan.blend@rubric.dev"},
        )
        assert join_blend.status_code == 201
        blend_session = join_blend.json()["session"]
        blend_sid = blend_session["session_id"]
        assert blend_session["scoring_rubric"] == blended_rubric

        assert (
            client.get(
                f"/api/v1/sessions/{blend_sid}/files/content",
                params={"path": "fulfillment/inventory.py"},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/sessions/{blend_sid}/files/content",
                json={"path": "fulfillment/inventory.py", "content": clean_inventory},
            ).status_code
            == 200
        )
        rich_transcript = (
            "First, in fulfillment/inventory.py the reserve function validates stock state. "
            "The root cause of the bug is a concurrency race condition and missing cache invalidation "
            "because the lock was dropped before updating state, causing a regression. "
            "Therefore, my fix restores atomic lock boundaries and adds regression test verification. "
            "For architecture and production scaling, I would add database indexes, idempotent retries, "
            "and latency observability metrics."
        )
        viva_blend = client.post(
            f"/api/v1/sessions/{blend_sid}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": rich_transcript,
                "duration_seconds": "45.0",
                "is_follow_up": "false",
            },
        )
        assert viva_blend.status_code == 200

        submit_blend = client.post(f"/api/v1/sessions/{blend_sid}/submit")
        assert submit_blend.status_code == 200
        assert submit_blend.json()["status"] == "COMPLETED"
        blend_verdict_res = client.get(f"/api/v1/sessions/{blend_sid}/verdict")
        assert blend_verdict_res.status_code == 200
        blend_verdict = blend_verdict_res.json()
        blend_breakdown = blend_verdict["scoring_breakdown"]
        assert blend_breakdown is not None
        assert blend_breakdown["preset_id"] == "custom_blended_viva"
        assert blend_breakdown["voice_viva_blended"] is True
        assert blend_breakdown["voice_viva_score"] is not None
        assert blend_breakdown["voice_viva_score"] >= 65.0
        assert blend_breakdown["applied_weights"] == {
            "patch_and_tests": 0.35,
            "root_cause": 0.25,
            "ai_collab": 0.15,
            "voice_viva": 0.25,
        }

        blend_by_id = {d["judge_id"]: d for d in blend_verdict["deliberations"]}
        expected_blend_score = round(
            0.35 * blend_by_id["judge_patch_quality"]["score"]
            + 0.25 * blend_by_id["judge_root_cause"]["score"]
            + 0.15 * blend_by_id["judge_ai_collab"]["score"]
            + 0.25 * blend_breakdown["voice_viva_score"],
            1,
        )
        assert blend_verdict["overall_score"] == pytest.approx(expected_blend_score, abs=0.1)


def test_bounded_voice_viva_depth_followup_hard_caps_and_anti_inflation_scoring(
    tmp_path: Path,
) -> None:
    """Verify voice_viva_max_followups=0 and =1 hard server caps, per-question tracking, and low nonsense scores."""
    settings = _make_settings(tmp_path)
    substantive_answer = (
        "In fulfillment/inventory.py, the reserve function validates stock and updates state. "
        "The root cause of the defect is a race condition because the async lock releases early, "
        "causing regression failures. My fix holds the lock atomically and verifies with unit tests."
    )

    with TestClient(create_app(settings)) as client:
        # --- Case 1: voice_viva_max_followups = 0 (CONCISE) ---
        a0_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Concise Zero-FollowUp Viva",
                "organization_name": "VivaLimitsCorp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "difficulty": "mid",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "voice_viva_enabled": True,
                "voice_viva_depth": "CONCISE",
                "voice_viva_max_followups": 0,
                "voice_viva_questions": [
                    "Summarize the defect in inventory.py.",
                    "What test verifies the fix?",
                ],
            },
        )
        assert a0_res.status_code == 201
        a0 = a0_res.json()["assessment"]
        assert a0["voice_viva_depth"] == "CONCISE"
        assert a0["voice_viva_max_followups"] == 0

        j0_res = client.post(
            f"/api/v1/organizer/assessments/{a0['invite_code']}/join",
            json={"candidate_name": "Zero Cap", "candidate_email": "zero@viva.dev"},
        )
        assert j0_res.status_code == 201
        sid0 = j0_res.json()["session"]["session_id"]
        assert j0_res.json()["session"]["voice_viva_depth"] == "CONCISE"
        assert j0_res.json()["session"]["voice_viva_max_followups"] == 0

        q0_res = client.get(f"/api/v1/sessions/{sid0}/voice/questions")
        assert q0_res.status_code == 200
        q0_body = q0_res.json()
        assert q0_body["voice_viva_depth"] == "CONCISE"
        assert q0_body["voice_viva_max_followups"] == 0
        assert q0_body["questions"][0]["followups_used"] == 0
        assert q0_body["questions"][0]["followups_remaining"] == 0

        main0 = client.post(
            f"/api/v1/sessions/{sid0}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": substantive_answer,
                "duration_seconds": "20.0",
                "is_follow_up": "false",
            },
        )
        assert main0.status_code == 200
        main0_body = main0.json()
        assert main0_body["ai_follow_up_question"] == ""
        assert main0_body["follow_up_limit_reached"] is True
        assert main0_body["followups_remaining"] == 0
        assert main0_body["is_follow_up"] is False
        assert main0_body["followup_number"] == 0

        # Attempting is_follow_up=True when max_followups=0 MUST fail cleanly with 400
        blocked0 = client.post(
            f"/api/v1/sessions/{sid0}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": "Trying to bypass the zero follow-up cap.",
                "duration_seconds": "5.0",
                "is_follow_up": "true",
            },
        )
        assert blocked0.status_code == 400
        assert "limit" in blocked0.json()["detail"].lower()

        # --- Case 2: voice_viva_max_followups = 1 (DEEP_DIVE) ---
        a1_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Deep-Dive Max-1 FollowUp Viva",
                "organization_name": "VivaLimitsCorp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "difficulty": "senior",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "voice_viva_enabled": True,
                "voice_viva_depth": "DEEP_DIVE",
                "voice_viva_max_followups": 1,
                "voice_viva_questions": [
                    "Walk through inventory.py concurrency and root cause.",
                    "How would you scale this service 10x?",
                    "Describe your regression test strategy.",
                ],
            },
        )
        assert a1_res.status_code == 201
        a1 = a1_res.json()["assessment"]
        assert a1["voice_viva_depth"] == "DEEP_DIVE"
        assert a1["voice_viva_max_followups"] == 1

        j1_res = client.post(
            f"/api/v1/organizer/assessments/{a1['invite_code']}/join",
            json={"candidate_name": "One Cap", "candidate_email": "one@viva.dev"},
        )
        assert j1_res.status_code == 201
        sid1 = j1_res.json()["session"]["session_id"]

        # Main answer on Q0 -> receives a non-empty follow-up and limit_reached=False
        main1 = client.post(
            f"/api/v1/sessions/{sid1}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": substantive_answer,
                "duration_seconds": "30.0",
                "is_follow_up": "false",
            },
        )
        assert main1.status_code == 200
        main1_body = main1.json()
        assert len(main1_body["ai_follow_up_question"]) > 10
        assert main1_body["follow_up_limit_reached"] is False
        assert main1_body["followups_remaining"] == 1
        assert main1_body["is_follow_up"] is False
        assert main1_body["followup_number"] == 0

        # 1st follow-up on Q0 -> succeeds, clears ai_follow_up_question, sets follow_up_limit_reached=True
        fu1 = client.post(
            f"/api/v1/sessions/{sid1}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": (
                    "For 10x concurrency load, optimistic locking with database indexes and "
                    "idempotent retries prevent race failures and surface latency metrics."
                ),
                "duration_seconds": "25.0",
                "is_follow_up": "true",
            },
        )
        assert fu1.status_code == 200
        fu1_body = fu1.json()
        assert fu1_body["ai_follow_up_question"] == ""
        assert fu1_body["follow_up_limit_reached"] is True
        assert fu1_body["followups_remaining"] == 0
        assert fu1_body["is_follow_up"] is True
        assert fu1_body["followup_number"] == 1

        # 2nd follow-up on Q0 -> MUST be rejected with HTTP 400!
        fu2 = client.post(
            f"/api/v1/sessions/{sid1}/voice/responses",
            data={
                "question_index": "0",
                "transcript_hint": "Attempting an unauthorized second follow-up.",
                "duration_seconds": "8.0",
                "is_follow_up": "true",
            },
        )
        assert fu2.status_code == 400
        assert "limit" in fu2.json()["detail"].lower()

        # Verify GET /voice/questions reflects per-question follow-up state without leaking scores
        q1_after = client.get(f"/api/v1/sessions/{sid1}/voice/questions")
        assert q1_after.status_code == 200
        q1_body = q1_after.json()
        assert q1_body["questions"][0]["answered"] is True
        assert q1_body["questions"][0]["followups_used"] == 1
        assert q1_body["questions"][0]["followups_remaining"] == 0
        assert q1_body["questions"][1]["answered"] is False
        assert q1_body["questions"][1]["followups_used"] == 0
        assert q1_body["questions"][1]["followups_remaining"] == 1
        assert "overall_score" not in json.dumps(q1_body)

        # --- Case 3: Short / nonsense / off-topic transcripts receive realistic low scores (<= 25/100) ---
        nonsense_q1 = client.post(
            f"/api/v1/sessions/{sid1}/voice/responses",
            data={
                "question_index": "1",
                "transcript_hint": "um idk",
                "duration_seconds": "3.0",
                "is_follow_up": "false",
            },
        )
        assert nonsense_q1.status_code == 200
        assert nonsense_q1.json()["follow_up_limit_reached"] is False

        offtopic_q2 = client.post(
            f"/api/v1/sessions/{sid1}/voice/responses",
            data={
                "question_index": "2",
                "transcript_hint": "hello sunny weather pizza bananas",
                "duration_seconds": "5.0",
                "is_follow_up": "false",
            },
        )
        assert offtopic_q2.status_code == 200

        org_viva0 = client.get(f"/api/v1/organizer/sessions/{sid0}/voice/summary")
        assert org_viva0.status_code == 200
        summary0 = org_viva0.json()
        assert summary0["voice_viva_depth"] == "CONCISE"
        assert summary0["voice_viva_max_followups"] == 0
        concise_score = summary0["responses"][0]["scores"]["overall_score"]

        org_viva = client.get(f"/api/v1/organizer/sessions/{sid1}/voice/summary")
        assert org_viva.status_code == 200
        summary = org_viva.json()
        assert summary["voice_viva_depth"] == "DEEP_DIVE"
        assert summary["voice_viva_max_followups"] == 1
        assert summary["calibration_label"]
        by_q = {r["question_index"]: r for r in summary["responses"] if not r["is_follow_up"]}
        # Same answer is calibrated stricter under Senior DEEP_DIVE than Mid CONCISE, while staying well above nonsense
        assert concise_score > by_q[0]["scores"]["overall_score"] >= 55.0
        assert by_q[1]["scores"]["overall_score"] <= 25.0
        assert by_q[2]["scores"]["overall_score"] <= 25.0


def test_organizer_scoring_guidelines_endpoint_schema_and_completeness(tmp_path: Path) -> None:
    """Verify GET /api/v1/organizer/scoring-guidelines returns complete calibrated handbook payload."""
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        res = client.get("/api/v1/organizer/scoring-guidelines")
        assert res.status_code == 200
        body = res.json()

        # Strictly validate against backend Pydantic schema
        parsed = ScoringGuidelinesResponse.model_validate(body)
        assert len(parsed.overview) >= 40
        assert len(parsed.anti_inflation_rules) >= 4

        # Presets cover both UNIVERSITY_EXAM and INDUSTRY_HIRING across all 7 canonical tiers
        preset_ids = {p.preset_id for p in parsed.presets}
        assert {
            "university_year1",
            "university_year2",
            "university_upper",
            "industry_junior",
            "industry_mid",
            "industry_senior",
            "industry_staff",
        }.issubset(preset_ids)

        contexts = {p.evaluation_context for p in parsed.presets}
        assert contexts == {"UNIVERSITY_EXAM", "INDUSTRY_HIRING"}

        # Role modifiers cover core industry & academic tracks
        modifier_tracks = {m.role_track for m in parsed.role_modifiers}
        assert {"sde", "security", "qa", "devops", "cs_foundations"}.issubset(modifier_tracks)

        # Voice Viva guidelines cover 4 rubric dimensions, all 3 depth modes, and separation policy
        assert len(parsed.voice_viva_guidelines.dimensions) == 4
        depth_modes = {d.mode for d in parsed.voice_viva_guidelines.depth_modes}
        assert depth_modes == {"CONCISE", "STANDARD", "DEEP_DIVE"}
        assert "voice_viva_separate_score" in parsed.voice_viva_guidelines.separation_policy

        # Academic (A-F) and Hiring (STRONG_HIRE..NO_HIRE) band cutoffs are present
        assert len(parsed.academic_bands) >= 5
        assert {b.band for b in parsed.hiring_bands} == {
            "STRONG_HIRE",
            "HIRE",
            "LEAN_HIRE",
            "NO_HIRE",
        }
