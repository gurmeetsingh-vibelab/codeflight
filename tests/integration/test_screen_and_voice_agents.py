"""Integration & security tests for Plane A Screen Observer (`observer_screen`) and Voice Viva (`voice_interviewer`) agents."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest
from app.config import Settings
from app.main import create_app
from app.multimodal import (
    MAX_SCREEN_FRAME_BYTES,
    InvalidIdentifierError,
    resolve_screen_frame_path,
    resolve_voice_audio_path,
)
from app.persistence.local_sqlite import LocalSqliteRepository
from app.schemas.agent_config import (
    MODEL_TIER_BALANCED,
    MODEL_TIER_LITE,
    default_platform_agents,
)
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]

MINIMAL_JPEG_BYTES = (
    b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    b"\xff\xdb\x00C\x00" + (b"\x08" * 64) + b"\xff\xd9"
)
MINIMAL_WEBM_BYTES = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01webm-mock-audio-stream"


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "multimodal_test.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key="",
        antigravity_api_key="",
    )


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    """Capture relative paths and (size, mtime_ns) for every file under root."""
    if not root.exists():
        return {}
    snapshot: dict[str, tuple[int, int]] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            stat = path.stat()
            snapshot[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


def test_agent_studio_lists_ten_agents_updates_multimodal_configs_and_backfills_legacy_sqlite_db(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        # 1. Agent Studio returns all 10 platform agents including observer_screen & voice_interviewer
        res = client.get("/api/v1/organizer/agents")
        assert res.status_code == 200
        agents = res.json()["agents"]
        assert len(agents) == 10
        by_id = {a["agent_id"]: a for a in agents}
        assert "observer_screen" in by_id
        assert "voice_interviewer" in by_id

        screen_agent = by_id["observer_screen"]
        assert screen_agent["category"] == "observer"
        assert screen_agent["model"] == MODEL_TIER_LITE
        assert screen_agent["enabled"] is True

        voice_agent = by_id["voice_interviewer"]
        assert voice_agent["category"] == "interviewer"
        assert voice_agent["model"] == MODEL_TIER_BALANCED
        assert voice_agent["enabled"] is True

        # 2. Updating instructions, SKILL.md, and model persists for both new agents
        upd_screen = client.put(
            "/api/v1/organizer/agents/observer_screen",
            json={
                "model": "gemini-3.5-flash",
                "system_instructions": "Summarize visual IDE focus neutrally for hiring committees.",
                "skill_markdown": "# Custom Screen Observer Skill\n- Flag external AI chat overlays neutrally.",
            },
        )
        assert upd_screen.status_code == 200
        assert upd_screen.json()["agent"]["model"] == "gemini-3.5-flash"
        assert "Custom Screen Observer Skill" in upd_screen.json()["agent"]["skill_markdown"]

        upd_voice = client.put(
            "/api/v1/organizer/agents/voice_interviewer",
            json={
                "model": "gemini-3.8-flash",
                "system_instructions": "Probe deeply on concurrency invariants and production observability.",
                "skill_markdown": "# Custom Voice Viva Rubric\n- Weight architectural trade-offs strongly.",
            },
        )
        assert upd_voice.status_code == 200
        assert upd_voice.json()["agent"]["model"] == "gemini-3.8-flash"
        assert "Custom Voice Viva Rubric" in upd_voice.json()["agent"]["skill_markdown"]

        # Confirm persistence on fresh GET
        persisted = {a["agent_id"]: a for a in client.get("/api/v1/organizer/agents").json()["agents"]}
        assert persisted["observer_screen"]["model"] == "gemini-3.5-flash"
        assert (
            persisted["observer_screen"]["system_instructions"]
            == "Summarize visual IDE focus neutrally for hiring committees."
        )
        assert "Custom Screen Observer Skill" in persisted["observer_screen"]["skill_markdown"]
        assert persisted["voice_interviewer"]["model"] == "gemini-3.8-flash"
        assert (
            persisted["voice_interviewer"]["system_instructions"]
            == "Probe deeply on concurrency invariants and production observability."
        )
        assert "Custom Voice Viva Rubric" in persisted["voice_interviewer"]["skill_markdown"]

        # Reset restores all 10 canonical defaults
        reset_res = client.post("/api/v1/organizer/agents/reset")
        assert reset_res.status_code == 200
        reset_by_id = {a["agent_id"]: a for a in reset_res.json()["agents"]}
        assert len(reset_by_id) == 10
        assert reset_by_id["observer_screen"]["model"] == MODEL_TIER_LITE
        assert reset_by_id["voice_interviewer"]["model"] == MODEL_TIER_BALANCED

    # 3. Auto-backfill missing new agents on a legacy SQLite DB that only holds the older 8 rows
    legacy_dir = tmp_path / "legacy_db_case"
    legacy_dir.mkdir(parents=True)
    legacy_settings = _make_settings(legacy_dir)
    repo = LocalSqliteRepository(
        db_path=legacy_settings.sqlite_db_path,
        control_root=legacy_settings.plane_a_root,
    )
    asyncio.run(repo.initialize())

    legacy_eight = [
        cfg
        for cfg in default_platform_agents()
        if cfg.agent_id not in {"observer_screen", "voice_interviewer"}
    ]
    assert len(legacy_eight) == 8

    # Seed only the older 8 rows, including a custom organizer override on judge_root_cause
    with sqlite3.connect(legacy_settings.sqlite_db_path) as conn:
        for cfg in legacy_eight:
            if cfg.agent_id == "judge_root_cause":
                cfg = cfg.model_copy(update={"model": "gemini-custom-legacy-override"})
            conn.execute(
                "INSERT INTO platform_agent_configs (agent_id, updated_at, payload_json) VALUES (?, ?, ?)",
                (cfg.agent_id, cfg.updated_at.isoformat(), cfg.model_dump_json()),
            )
        conn.commit()
        count_before = conn.execute("SELECT COUNT(*) FROM platform_agent_configs").fetchone()[0]
        assert count_before == 8

    # Listing agents through the app auto-backfills observer_screen & voice_interviewer without clobbering overrides
    with TestClient(create_app(legacy_settings)) as client:
        backfilled_res = client.get("/api/v1/organizer/agents")
        assert backfilled_res.status_code == 200
        backfilled_agents = backfilled_res.json()["agents"]
        assert len(backfilled_agents) == 10
        backfilled_map = {a["agent_id"]: a for a in backfilled_agents}
        assert backfilled_map["observer_screen"]["category"] == "observer"
        assert backfilled_map["voice_interviewer"]["category"] == "interviewer"
        assert backfilled_map["judge_root_cause"]["model"] == "gemini-custom-legacy-override"

    with sqlite3.connect(legacy_settings.sqlite_db_path) as conn:
        rows = conn.execute("SELECT agent_id FROM platform_agent_configs").fetchall()
        stored_ids = {row[0] for row in rows}
        assert len(stored_ids) == 10
        assert {"observer_screen", "voice_interviewer"}.issubset(stored_ids)


def test_assessment_multimodal_config_create_patch_and_invite_join_propagation(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    initial_questions = [
        "Walk through fulfillment/inventory.py line by line and explain the reservation flow.",
        "Explain the root cause of the oversell bug and how your fix avoids race conditions.",
    ]
    patched_questions = [
        "Read through the core module you modified and explain its state invariants.",
        "Why did the bug trigger under load, and how do your tests prevent regressions?",
        "How would you evolve this architecture for 10x throughput in production?",
    ]

    with TestClient(create_app(settings)) as client:
        # 1. Create assessment with all 4 multimodal fields enabled
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Staff Backend Multimodal Assessment",
                "organization_name": "CodeFlight Labs",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 45,
                "screen_observer_enabled": True,
                "screen_capture_interval_seconds": 20,
                "voice_viva_enabled": True,
                "voice_viva_questions": initial_questions,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]

        assert assessment["screen_observer_enabled"] is True
        assert assessment["screen_capture_interval_seconds"] == 20
        assert assessment["voice_viva_enabled"] is True
        assert assessment["voice_viva_questions"] == initial_questions

        # 2. Update all 4 fields via PATCH /api/v1/organizer/assessments/{id}
        patch_res = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={
                "screen_observer_enabled": True,
                "screen_capture_interval_seconds": 45,
                "voice_viva_enabled": True,
                "voice_viva_questions": ["  ", *patched_questions, ""],
            },
        )
        assert patch_res.status_code == 200
        patched = patch_res.json()["assessment"]
        assert patched["screen_observer_enabled"] is True
        assert patched["screen_capture_interval_seconds"] == 45
        assert patched["voice_viva_enabled"] is True
        assert patched["voice_viva_questions"] == patched_questions

        # Invalid capture interval bounds rejected with 422
        assert (
            client.patch(
                f"/api/v1/organizer/assessments/{assessment_id}",
                json={"screen_capture_interval_seconds": 5},
            ).status_code
            == 422
        )
        assert (
            client.patch(
                f"/api/v1/organizer/assessments/{assessment_id}",
                json={"screen_capture_interval_seconds": 180},
            ).status_code
            == 422
        )

        # 3. Candidate joins via invite code -> all 4 fields propagate into SessionConfig
        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={
                "candidate_name": "Katherine Johnson",
                "candidate_email": "katherine@codeflight.dev",
            },
        )
        assert join_res.status_code == 201
        session = join_res.json()["session"]
        session_id = session["session_id"]

        assert session["screen_observer_enabled"] is True
        assert session["screen_capture_interval_seconds"] == 45
        assert session["voice_viva_enabled"] is True
        assert session["voice_viva_questions"] == patched_questions

        # Verify persisted SessionConfig on GET /api/v1/sessions/{session_id}
        fetched_res = client.get(f"/api/v1/sessions/{session_id}")
        assert fetched_res.status_code == 200
        fetched = fetched_res.json()["session"]
        assert fetched["screen_observer_enabled"] is True
        assert fetched["screen_capture_interval_seconds"] == 45
        assert fetched["voice_viva_enabled"] is True
        assert fetched["voice_viva_questions"] == patched_questions


def test_continuous_screen_observer_end_to_end_plane_a_isolation_and_security(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Screen Observer E2E Assessment",
                "organization_name": "TrustLabs",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "screen_observer_enabled": True,
                "screen_capture_interval_seconds": 20,
            },
        )
        assert create_res.status_code == 201
        invite_code = create_res.json()["assessment"]["invite_code"]

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Ada Lovelace", "candidate_email": "ada@trustlabs.dev"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]

        plane_b_dir = settings.workspace_session_dir(session_id)
        plane_b_before = _snapshot_tree(plane_b_dir)
        assert len(plane_b_before) > 0

        # 1. Upload valid JPEG screen capture keyframe
        frame_res = client.post(
            f"/api/v1/sessions/{session_id}/screen/observe",
            data={
                "source": "SCREEN_CAPTURE",
                "active_file": "fulfillment/inventory.py",
                "visibility_state": "visible",
                "note": "Inspecting reservation logic",
            },
            files={"frame": ("screen.jpg", MINIMAL_JPEG_BYTES, "image/jpeg")},
        )
        assert frame_res.status_code == 200
        frame_ack = frame_res.json()
        assert set(frame_ack.keys()) == {
            "recorded",
            "observation_id",
            "captured_at",
            "has_frame_image",
        }
        assert frame_ack["recorded"] is True
        assert frame_ack["has_frame_image"] is True
        jpeg_obs_id = frame_ack["observation_id"]

        # 2. Report VISIBILITY_EVENT (visibility_state="hidden") -> candidate-safe ack with NO flags leaked
        vis_res = client.post(
            f"/api/v1/sessions/{session_id}/screen/observe",
            data={
                "source": "VISIBILITY_EVENT",
                "active_file": "fulfillment/inventory.py",
                "visibility_state": "hidden",
            },
        )
        assert vis_res.status_code == 200
        vis_ack = vis_res.json()
        assert set(vis_ack.keys()) == {
            "recorded",
            "observation_id",
            "captured_at",
            "has_frame_image",
        }
        assert vis_ack["recorded"] is True
        assert vis_ack["has_frame_image"] is False
        vis_obs_id = vis_ack["observation_id"]
        vis_ack_raw = json.dumps(vis_ack)
        for forbidden in (
            "integrity_flags",
            "focus_state",
            "OFF_TASK",
            "activity_summary",
            "workspace_comprehension_signal",
            "Browser tab switched",
        ):
            assert forbidden not in vis_ack_raw

        # 3. Verify Plane A storage & ZERO files written to Plane B workspace
        plane_a_obs_dir = settings.control_session_dir(session_id) / "screen_observations"
        obs_json_file = plane_a_obs_dir / "observations.json"
        frame_file = plane_a_obs_dir / "frames" / f"{jpeg_obs_id}.jpg"
        assert obs_json_file.is_file()
        assert frame_file.is_file()
        assert frame_file.read_bytes() == MINIMAL_JPEG_BYTES

        plane_b_after = _snapshot_tree(plane_b_dir)
        assert plane_b_after == plane_b_before
        assert not any("screen_observations" in rel or jpeg_obs_id in rel for rel in plane_b_after)

        # 4. Verify Organizer summary endpoint & frame image endpoint
        org_summary_res = client.get(
            f"/api/v1/organizer/sessions/{session_id}/screen/observations"
        )
        assert org_summary_res.status_code == 200
        summary = org_summary_res.json()
        assert summary["total_observations"] == 2
        assert summary["frame_count"] == 1
        assert summary["on_task_pct"] == 50.0
        assert summary["off_task_count"] == 1
        assert summary["integrity_flag_count"] >= 1
        assert summary["focus_breakdown"]["ON_TASK"] == 1
        assert summary["focus_breakdown"]["OFF_TASK"] == 1
        assert "2 screen observation" in summary["narrative_summary"]

        obs_by_id = {o["observation_id"]: o for o in summary["observations"]}
        assert obs_by_id[jpeg_obs_id]["focus_state"] == "ON_TASK"
        assert obs_by_id[jpeg_obs_id]["has_frame_image"] is True
        assert obs_by_id[jpeg_obs_id]["active_file"] == "fulfillment/inventory.py"
        assert obs_by_id[vis_obs_id]["focus_state"] == "OFF_TASK"
        assert obs_by_id[vis_obs_id]["has_frame_image"] is False
        assert any(
            "tab switched" in flag.lower() for flag in obs_by_id[vis_obs_id]["integrity_flags"]
        )

        # Frame download returns exact JPEG bytes
        frame_dl = client.get(
            f"/api/v1/organizer/sessions/{session_id}/screen/frames/{jpeg_obs_id}"
        )
        assert frame_dl.status_code == 200
        assert frame_dl.headers["content-type"].startswith("image/jpeg")
        assert frame_dl.content == MINIMAL_JPEG_BYTES

        # Nonexistent valid observation_id -> 404
        assert (
            client.get(
                f"/api/v1/organizer/sessions/{session_id}/screen/frames/obs_doesnotexist1"
            ).status_code
            == 404
        )

        # 5. Verify SCREEN_OBSERVATION trajectory events are logged cleanly
        report_res = client.get(f"/api/v1/organizer/sessions/{session_id}/report")
        assert report_res.status_code == 200
        report = report_res.json()
        screen_events = [
            e for e in report["timeline"] if e["event_type"] == "SCREEN_OBSERVATION"
        ]
        assert len(screen_events) == 2
        assert screen_events[0]["payload"]["observation_id"] == jpeg_obs_id
        assert screen_events[0]["payload"]["has_frame_image"] is True
        assert screen_events[1]["payload"]["observation_id"] == vis_obs_id
        assert screen_events[1]["payload"]["focus_state"] == "OFF_TASK"
        assert len(screen_events[1]["payload"]["integrity_flags"]) >= 1
        assert report["screen_observations"]["total_observations"] == 2

        # 6. Security rejections: invalid MIME, empty frame, oversized frame, path traversal
        for bad_mime in ("text/plain", "application/javascript", "image/svg+xml"):
            bad_mime_res = client.post(
                f"/api/v1/sessions/{session_id}/screen/observe",
                data={"source": "SCREEN_CAPTURE"},
                files={"frame": ("payload.txt", b"not-an-image", bad_mime)},
            )
            assert bad_mime_res.status_code == 400, f"Expected 400 for MIME {bad_mime}"

        empty_res = client.post(
            f"/api/v1/sessions/{session_id}/screen/observe",
            data={"source": "SCREEN_CAPTURE"},
            files={"frame": ("empty.jpg", b"", "image/jpeg")},
        )
        assert empty_res.status_code == 400

        oversized_res = client.post(
            f"/api/v1/sessions/{session_id}/screen/observe",
            data={"source": "SCREEN_CAPTURE"},
            files={
                "frame": (
                    "huge.jpg",
                    b"\xff\xd8" + (b"0" * MAX_SCREEN_FRAME_BYTES),
                    "image/jpeg",
                )
            },
        )
        assert oversized_res.status_code == 413

        for traversal_id in (
            "%2e%2e%2fobservations",
            "..%2f..%2fground_truth%2fGroundTruthIncident",
            "bad..id",
            "nested/obs_123",
        ):
            trav_res = client.get(
                f"/api/v1/organizer/sessions/{session_id}/screen/frames/{traversal_id}"
            )
            assert trav_res.status_code == 400, (
                f"Expected 400 for traversal observation_id={traversal_id!r}, got {trav_res.status_code}"
            )

        # Candidate Plane B file endpoint MUST block traversal toward Plane A screen_observations
        for escape_path in (
            f"../../control/{session_id}/screen_observations/observations.json",
            f"../../../control/{session_id}/screen_observations/frames/{jpeg_obs_id}.jpg",
        ):
            escape_res = client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": escape_path},
            )
            assert escape_res.status_code == 403

        with pytest.raises(InvalidIdentifierError):
            resolve_screen_frame_path(settings, session_id, "../observations")


def test_voice_viva_interviewer_end_to_end_report_isolation_and_security(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    custom_questions = [
        "Walk through fulfillment/inventory.py and explain how stock reservations work.",
        "Explain the root cause of the runtime failure and how you would scale this architecture 10x.",
    ]

    with TestClient(create_app(settings)) as client:
        # Create assessment with custom Voice Viva questions + Screen Observer
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Voice Viva E2E Assessment",
                "organization_name": "VivaCorp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "screen_observer_enabled": True,
                "voice_viva_enabled": True,
                "voice_viva_questions": custom_questions,
            },
        )
        assert create_res.status_code == 201
        invite_code = create_res.json()["assessment"]["invite_code"]

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Alan Turing", "candidate_email": "alan@vivacorp.dev"},
        )
        assert join_res.status_code == 201
        session = join_res.json()["session"]
        session_id = session["session_id"]
        assert session["mode"] == "EVAL_MODE"

        # Load private Plane A ground truth summary so we can verify zero leakage to candidate
        gt_path = settings.ground_truth_dir(session_id) / "GroundTruthIncident.json"
        gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
        gt_root_cause = gt_data["root_cause_summary"]

        plane_b_dir = settings.workspace_session_dir(session_id)
        plane_b_before = _snapshot_tree(plane_b_dir)

        # 1. GET /api/v1/sessions/{id}/voice/questions -> clean candidate-safe list, zero scores/GT
        q_res = client.get(f"/api/v1/sessions/{session_id}/voice/questions")
        assert q_res.status_code == 200
        q_body = q_res.json()
        assert q_body["enabled"] is True
        assert len(q_body["questions"]) == 2
        assert q_body["questions"][0]["question"] == custom_questions[0]
        assert q_body["questions"][0]["answered"] is False
        assert q_body["responses"] == []
        q_raw = json.dumps(q_body)
        for forbidden in (
            "overall_score",
            "code_comprehension_score",
            "root_cause_clarity_score",
            "architecture_depth_score",
            "communication_clarity_score",
            "GroundTruthIncident",
            "hidden_verification_suite",
            gt_root_cause,
        ):
            assert forbidden not in q_raw

        # 2. POST /api/v1/sessions/{id}/voice/responses with audio/webm;codecs=opus + rich transcript
        spoken_transcript = (
            "First, in fulfillment/inventory.py the reserve function checks stock and updates state. "
            "The root cause of the bug is a boundary and race failure because concurrent calls can "
            "bypass validation and cause a regression. Therefore, my fix enforces atomic invariant checks "
            "and adds a unit test to reproduce the edge case. For architecture and scaling 10x in "
            "production, I would introduce optimistic locking with database indexes, idempotent retry "
            "safeguards, and latency monitoring metrics."
        )
        submit_res = client.post(
            f"/api/v1/sessions/{session_id}/voice/responses",
            data={
                "question_index": "0",
                "question_text": custom_questions[0],
                "transcript_hint": spoken_transcript,
                "duration_seconds": "42.5",
            },
            files={
                "audio": (
                    "viva-answer.webm",
                    MINIMAL_WEBM_BYTES,
                    "audio/webm;codecs=opus",
                )
            },
        )
        assert submit_res.status_code == 200
        cand_body = submit_res.json()
        assert set(cand_body.keys()) == {
            "response_id",
            "question_index",
            "transcript",
            "has_audio",
            "duration_seconds",
            "ai_follow_up_question",
            "answered_count",
            "total_questions",
            "is_follow_up",
            "followup_number",
            "follow_up_limit_reached",
            "followups_remaining",
        }
        resp_id = cand_body["response_id"]
        assert cand_body["question_index"] == 0
        assert cand_body["transcript"] == spoken_transcript
        assert cand_body["has_audio"] is True
        assert cand_body["duration_seconds"] == 42.5
        assert len(cand_body["ai_follow_up_question"]) > 10
        assert cand_body["answered_count"] == 1
        assert cand_body["total_questions"] == 2
        assert cand_body["is_follow_up"] is False
        assert cand_body["followup_number"] == 0
        assert cand_body["follow_up_limit_reached"] is False
        assert cand_body["followups_remaining"] == 1

        # Strictly verify EVAL_MODE candidate response hides grading scores & ground truth
        cand_raw = json.dumps(cand_body)
        for forbidden in (
            "scores",
            "overall_score",
            "code_comprehension_score",
            "root_cause_clarity_score",
            "architecture_depth_score",
            "communication_clarity_score",
            "strengths",
            "gaps_and_followups",
            "GroundTruthIncident",
            gt_root_cause,
        ):
            assert forbidden not in cand_raw

        # Re-fetching questions shows Q0 answered and still leaks zero scores
        q_after = client.get(f"/api/v1/sessions/{session_id}/voice/questions")
        assert q_after.status_code == 200
        q_after_body = q_after.json()
        assert q_after_body["questions"][0]["answered"] is True
        assert q_after_body["questions"][1]["answered"] is False
        assert len(q_after_body["responses"]) == 1
        assert q_after_body["responses"][0]["response_id"] == resp_id
        assert q_after_body["responses"][0]["transcript"] == spoken_transcript
        assert "overall_score" not in json.dumps(q_after_body)
        assert "scores" not in json.dumps(q_after_body)

        # 3. Verify Plane A storage & ZERO files written to Plane B workspace
        plane_a_voice_dir = settings.control_session_dir(session_id) / "voice_responses"
        resp_json_file = plane_a_voice_dir / "responses.json"
        audio_file = plane_a_voice_dir / "audio" / f"{resp_id}.webm"
        assert resp_json_file.is_file()
        assert audio_file.is_file()
        assert audio_file.read_bytes() == MINIMAL_WEBM_BYTES

        plane_b_after = _snapshot_tree(plane_b_dir)
        assert plane_b_after == plane_b_before
        assert not any("voice_responses" in rel or resp_id in rel for rel in plane_b_after)

        # 4. Verify Organizer voice summary & audio playback endpoints
        org_voice_res = client.get(
            f"/api/v1/organizer/sessions/{session_id}/voice/summary"
        )
        assert org_voice_res.status_code == 200
        voice_summary = org_voice_res.json()
        assert voice_summary["total_questions"] == 2
        assert voice_summary["answered_count"] == 1
        assert 0.0 < voice_summary["avg_overall_score"] <= 100.0
        assert 0.0 < voice_summary["avg_code_comprehension"] <= 100.0
        assert 0.0 < voice_summary["avg_root_cause_clarity"] <= 100.0
        assert 0.0 < voice_summary["avg_architecture_depth"] <= 100.0
        assert 0.0 < voice_summary["avg_communication_clarity"] <= 100.0
        assert "completed 1 of 2" in voice_summary["executive_summary"].lower()

        assert len(voice_summary["responses"]) == 1
        org_rec = voice_summary["responses"][0]
        assert org_rec["response_id"] == resp_id
        assert org_rec["has_audio"] is True
        assert org_rec["audio_mime_type"] == "audio/webm"
        assert org_rec["transcript"] == spoken_transcript
        assert len(org_rec["strengths"]) >= 1
        assert len(org_rec["ai_follow_up_question"]) > 10
        scores = org_rec["scores"]
        for key in (
            "code_comprehension_score",
            "root_cause_clarity_score",
            "architecture_depth_score",
            "communication_clarity_score",
            "overall_score",
        ):
            assert 0.0 < scores[key] <= 100.0

        audio_dl = client.get(
            f"/api/v1/organizer/sessions/{session_id}/voice/{resp_id}/audio"
        )
        assert audio_dl.status_code == 200
        assert audio_dl.headers["content-type"].startswith("audio/webm")
        assert audio_dl.content == MINIMAL_WEBM_BYTES

        # Nonexistent valid response_id -> 404
        assert (
            client.get(
                f"/api/v1/organizer/sessions/{session_id}/voice/viva_missing999/audio"
            ).status_code
            == 404
        )

        # 5. Verify VOICE_RESPONSE trajectory event & full voice_viva inside Organizer /report and /report/export
        report_res = client.get(f"/api/v1/organizer/sessions/{session_id}/report")
        assert report_res.status_code == 200
        report = report_res.json()
        assert report["voice_viva"] == voice_summary
        assert report["screen_observations"]["total_observations"] == 0

        voice_events = [e for e in report["timeline"] if e["event_type"] == "VOICE_RESPONSE"]
        assert len(voice_events) == 1
        ve = voice_events[0]
        assert ve["actor"] == "CANDIDATE"
        assert ve["payload"]["response_id"] == resp_id
        assert ve["payload"]["has_audio"] is True
        assert ve["payload"]["overall_score"] == scores["overall_score"]
        assert ve["payload"]["code_comprehension_score"] == scores["code_comprehension_score"]
        assert ve["payload"]["root_cause_clarity_score"] == scores["root_cause_clarity_score"]
        assert ve["payload"]["architecture_depth_score"] == scores["architecture_depth_score"]
        assert ve["payload"]["communication_clarity_score"] == scores["communication_clarity_score"]

        export_res = client.get(f"/api/v1/organizer/sessions/{session_id}/report/export")
        assert export_res.status_code == 200
        exported = json.loads(export_res.text)
        assert exported["voice_viva"]["answered_count"] == 1
        assert exported["voice_viva"]["responses"][0]["response_id"] == resp_id

        # 6. Security rejections: invalid audio MIME, empty audio, missing audio+transcript, path traversal
        for bad_mime in ("text/plain", "application/octet-stream", "image/jpeg", "video/mp4"):
            bad_audio = client.post(
                f"/api/v1/sessions/{session_id}/voice/responses",
                data={"question_index": "1", "transcript_hint": "test"},
                files={"audio": ("bad.bin", b"not-audio", bad_mime)},
            )
            assert bad_audio.status_code == 400, f"Expected 400 for audio MIME {bad_mime}"

        empty_audio = client.post(
            f"/api/v1/sessions/{session_id}/voice/responses",
            data={"question_index": "1", "transcript_hint": "test"},
            files={"audio": ("empty.webm", b"", "audio/webm")},
        )
        assert empty_audio.status_code == 400

        empty_both = client.post(
            f"/api/v1/sessions/{session_id}/voice/responses",
            data={"question_index": "1", "transcript_hint": "   "},
        )
        assert empty_both.status_code == 400

        for traversal_id in (
            "%2e%2e%2fresponses",
            "..%2f..%2fground_truth%2fGroundTruthIncident",
            "bad..id",
            "sub/viva_123",
        ):
            trav_res = client.get(
                f"/api/v1/organizer/sessions/{session_id}/voice/{traversal_id}/audio"
            )
            assert trav_res.status_code == 400, (
                f"Expected 400 for traversal response_id={traversal_id!r}, got {trav_res.status_code}"
            )

        # Candidate Plane B file endpoint MUST block traversal toward Plane A voice_responses
        for escape_path in (
            f"../../control/{session_id}/voice_responses/responses.json",
            f"../../../control/{session_id}/voice_responses/audio/{resp_id}.webm",
        ):
            escape_res = client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": escape_path},
            )
            assert escape_res.status_code == 403

        with pytest.raises(InvalidIdentifierError):
            resolve_voice_audio_path(settings, session_id, "../responses")

        # 7. Default 4-question generation when voice_viva_questions is empty
        default_assess = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Default 4-Question Voice Viva",
                "organization_name": "VivaCorp",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "voice_viva_enabled": True,
                "voice_viva_questions": [],
            },
        )
        assert default_assess.status_code == 201
        default_join = client.post(
            f"/api/v1/organizer/assessments/{default_assess.json()['assessment']['invite_code']}/join",
            json={"candidate_name": "Grace Hopper", "candidate_email": "grace@vivacorp.dev"},
        )
        assert default_join.status_code == 201
        default_sid = default_join.json()["session"]["session_id"]
        default_qs = client.get(f"/api/v1/sessions/{default_sid}/voice/questions")
        assert default_qs.status_code == 200
        default_q_list = default_qs.json()["questions"]
        assert len(default_q_list) == 4
        assert [q["category"] for q in default_q_list] == [
            "Code Walkthrough",
            "Root Cause",
            "Architecture",
            "Improvements",
        ]
