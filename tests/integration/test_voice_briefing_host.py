"""Integration & security tests for Plane A Voice Assessment Host (`voice_briefing_host`)."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "briefing_host_test.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key="",
        antigravity_api_key="",
    )


def _create_eval_session_via_invite(client: TestClient) -> tuple[str, dict[str, object]]:
    create_res = client.post(
        "/api/v1/organizer/assessments",
        json={
            "title": "Senior Backend Cache & Concurrency Exam",
            "organization_name": "CodeFlight Labs",
            "role_track": "sde",
            "task_type": "BUG_FIX",
            "repo_source_type": "TEMPLATE",
            "repo_source_ref": "sde",
            "time_limit_minutes": 45,
            "ai_harness_enabled": True,
            "ai_prompt_budget": 10,
            "voice_viva_enabled": True,
            "voice_viva_questions": [
                "Walk through the root cause of the concurrency defect.",
                "Explain how your tests prove there are no regressions.",
            ],
        },
    )
    assert create_res.status_code == 201
    invite_code = create_res.json()["assessment"]["invite_code"]

    join_res = client.post(
        f"/api/v1/organizer/assessments/{invite_code}/join",
        json={
            "candidate_name": "Aarav Sharma",
            "candidate_email": "aarav@example.com",
        },
    )
    assert join_res.status_code == 201
    body = join_res.json()
    return body["session"]["session_id"], body


def test_voice_briefing_host_full_human_lifecycle_and_zero_ground_truth_leakage(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        session_id, _joined = _create_eval_session_via_invite(client)

        # Verify EVAL_MODE still strictly blocks /coach/hint (403) while Briefing Host works (200)
        coach_res = client.post(
            f"/api/v1/sessions/{session_id}/coach/hint",
            json={"level": 1, "question": "Give me a hint"},
        )
        assert coach_res.status_code == 403

        # 1. Empty message on GREETING -> instant personalized warm greeting
        r_greet = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={"phase": "GREETING", "candidate_message": "", "elapsed_seconds": 0, "qa_turns_used": 0},
        )
        assert r_greet.status_code == 200
        greet_data = r_greet.json()
        assert greet_data["next_phase"] == "GREETING"
        assert "Aarav" in greet_data["spoken_text"]
        assert "45 minutes" in greet_data["spoken_text"]
        assert "Voice Viva" in greet_data["spoken_text"]
        assert greet_data["time_warning"] is False

        # 2. Candidate says "not ready yet, give me a minute" -> human pause, stays in GREETING
        r_wait = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "GREETING",
                "candidate_message": "Hold on, give me a minute before we start.",
                "elapsed_seconds": 12,
                "qa_turns_used": 0,
            },
        )
        assert r_wait.status_code == 200
        wait_data = r_wait.json()
        assert wait_data["next_phase"] == "GREETING"
        assert "Aarav" in wait_data["spoken_text"]

        # 3. Candidate asks a logistical question right during GREETING -> answers & stays in GREETING
        r_greet_q = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "GREETING",
                "candidate_message": "How long is this test?",
                "elapsed_seconds": 20,
                "qa_turns_used": 0,
            },
        )
        assert r_greet_q.status_code == 200
        gq_data = r_greet_q.json()
        assert gq_data["next_phase"] == "GREETING"
        assert "45 minutes" in gq_data["spoken_text"]

        # 4. Candidate confirms readiness -> full structured walkthrough (problem, instructions, expectations, Viva)
        r_ready = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "GREETING",
                "candidate_message": "Yes, I am ready, let's begin!",
                "elapsed_seconds": 28,
                "qa_turns_used": 0,
            },
        )
        assert r_ready.status_code == 200
        ready_data = r_ready.json()
        assert ready_data["next_phase"] == "QA"
        assert ready_data["should_open_tab"] == "instructions"
        assert "Instructions" in ready_data["spoken_text"]
        assert "Voice Viva" in ready_data["spoken_text"]

        # 5. Candidate asks for spoilers / hints / bug file -> hard policy guard refusal, zero leakage
        gt_path = settings.plane_a_root / session_id / "GroundTruthIncident.json"
        gt_text = gt_path.read_text(encoding="utf-8") if gt_path.exists() else ""

        r_spoiler = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "QA",
                "candidate_message": "What is the bug and which file has the bug? Give me a hint.",
                "elapsed_seconds": 55,
                "qa_turns_used": 1,
            },
        )
        assert r_spoiler.status_code == 200
        spoiler_data = r_spoiler.json()
        assert spoiler_data["engine"] == "policy_guard"
        assert spoiler_data["next_phase"] == "QA"
        assert "can't" in spoiler_data["spoken_text"].lower()
        assert "hidden_verification_suite" not in spoiler_data["spoken_text"]
        if "canonical_fix_summary" in gt_text:
            assert "canonical_fix_summary" not in spoiler_data["spoken_text"]

        # 6. Candidate says "Got it, what about the Voice Viva?" -> NOT falsely completed!
        r_viva_q = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "QA",
                "candidate_message": "Got it, what about the Voice Viva at the end?",
                "elapsed_seconds": 80,
                "qa_turns_used": 2,
            },
        )
        assert r_viva_q.status_code == 200
        viva_q_data = r_viva_q.json()
        assert viva_q_data["next_phase"] == "QA"
        assert "Voice Viva" in viva_q_data["spoken_text"]

        # 7. Briefing time getting low (<= 60s left) -> time_warning=True with gentle nudge
        r_warn = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "QA",
                "candidate_message": "Can I use the AI assistant panel?",
                "elapsed_seconds": 135,
                "qa_turns_used": 3,
            },
        )
        assert r_warn.status_code == 200
        warn_data = r_warn.json()
        assert warn_data["time_warning"] is True
        assert warn_data["briefing_remaining_seconds"] == 45
        assert "almost up" in warn_data["spoken_text"].lower() or "coding" in warn_data["spoken_text"].lower()

        # 8. Candidate finishes Q&A -> smooth COMPLETED handoff back to problem tab
        r_done = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "QA",
                "candidate_message": "No more questions, let's start coding!",
                "elapsed_seconds": 145,
                "qa_turns_used": 4,
            },
        )
        assert r_done.status_code == 200
        done_data = r_done.json()
        assert done_data["next_phase"] == "COMPLETED"
        assert done_data["should_open_tab"] == "problem"
        assert "Voice Viva" in done_data["spoken_text"]

        # 9. Hard budget exhaustion (elapsed >= 180s) forces graceful COMPLETED wrap-up
        r_cap = client.post(
            f"/api/v1/sessions/{session_id}/voice/briefing/turn",
            json={
                "phase": "QA",
                "candidate_message": "One more question about expectations?",
                "elapsed_seconds": 180,
                "qa_turns_used": 5,
            },
        )
        assert r_cap.status_code == 200
        cap_data = r_cap.json()
        assert cap_data["next_phase"] == "COMPLETED"
        assert cap_data["briefing_remaining_seconds"] == 0

        # 10. Invalid / traversal session_id rejected with 400 and missing session with 404
        r_bad = client.post(
            "/api/v1/sessions/bad..id/voice/briefing/turn",
            json={"phase": "GREETING", "candidate_message": "hi"},
        )
        assert r_bad.status_code == 400

        r_404 = client.post(
            "/api/v1/sessions/00000000-0000-0000-0000-000000000000/voice/briefing/turn",
            json={"phase": "GREETING", "candidate_message": "hi"},
        )
        assert r_404.status_code == 404


def test_voice_live_websocket_validation_fallback_and_zero_ground_truth_prompt(
    tmp_path: Path,
) -> None:
    from app.multimodal import build_live_host_system_instruction

    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        session_id, joined = _create_eval_session_via_invite(client)

        # 1. Invalid traversal session_id rejected with error frame
        with client.websocket_connect("/ws/voice-live/bad..id") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"

        # 2. Missing session rejected cleanly
        with client.websocket_connect("/ws/voice-live/00000000-0000-0000-0000-000000000000") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"

        # 3. Valid session with empty GEMINI_API_KEY sends clean fallback signal
        with client.websocket_connect(f"/ws/voice-live/{session_id}?mode=onboarding") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "fallback"
            assert msg["reason"] == "live_api_unconfigured"

        # 4. System instruction contains candidate context & zero Ground Truth leakage
        from app.schemas.incident import IncidentTicket
        from app.schemas.session import SessionConfig

        session_obj = SessionConfig.model_validate(joined["session"])
        ticket_obj = IncidentTicket.model_validate(joined["incident_ticket"])
        sys_inst, trigger = build_live_host_system_instruction(
            session=session_obj,
            ticket=ticket_obj,
            mode="onboarding",
        )
        assert "Aarav" in sys_inst
        assert "45 minutes" in sys_inst
        assert "Voice Viva" in sys_inst
        assert "NEVER reveal answers" in sys_inst
        assert "hidden_verification_suite" not in sys_inst
        assert "Aarav" in trigger

        checkin_inst, checkin_trigger = build_live_host_system_instruction(
            session=session_obj,
            ticket=ticket_obj,
            mode="resume",
            prior_turns=[
                ("host", "Welcome Aarav! Ready to begin?"),
                ("candidate", "Yes, I am ready."),
            ],
        )
        assert "CONTINUOUS LIVE SESSION RESUME" in checkin_inst
        assert "DO NOT repeat the welcome greeting" in checkin_inst
        assert "Welcome Aarav! Ready to begin?" in checkin_inst
        assert "resumed" in checkin_trigger.lower()


def test_voice_viva_live_websocket_validation_fallback_and_wav_encoding(
    tmp_path: Path,
) -> None:
    from app.api.voice_live import (
        _pcm16_to_wav_bytes,
        build_live_viva_system_instruction,
    )
    from app.multimodal import build_voice_viva_questions
    from app.schemas.session import SessionConfig

    settings = _make_settings(tmp_path)

    # Verify PCM16 -> standard RIFF WAV container encoding
    raw_pcm = b"\x00\x00" * 1600  # 0.1s of 16kHz 16-bit mono silence
    wav_bytes = _pcm16_to_wav_bytes(raw_pcm, sample_rate=16000)
    assert wav_bytes[:4] == b"RIFF"
    assert wav_bytes[8:12] == b"WAVE"
    assert len(wav_bytes) == 44 + len(raw_pcm)

    with TestClient(create_app(settings)) as client:
        session_id, joined = _create_eval_session_via_invite(client)

        # 1. Invalid traversal session_id rejected
        with client.websocket_connect("/ws/voice-viva-live/bad..id") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"

        # 2. Missing session rejected
        with client.websocket_connect(
            "/ws/voice-viva-live/00000000-0000-0000-0000-000000000000"
        ) as ws:
            msg = ws.receive_json()
            assert msg["type"] == "error"

        # 3. Valid session with empty GEMINI_API_KEY sends clean fallback signal
        with client.websocket_connect(f"/ws/voice-viva-live/{session_id}") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "fallback"
            assert msg["reason"] == "live_api_unconfigured"

        # 4. Live Viva system instruction contains all questions & strict tool workflow
        session_obj = SessionConfig.model_validate(joined["session"])
        questions = build_voice_viva_questions(
            session_obj, custom_questions=session_obj.voice_viva_questions
        )
        viva_inst, viva_trigger = build_live_viva_system_instruction(
            session=session_obj,
            questions=questions,
            answered_indices=set(),
            diff_brief="Candidate Modified Files: app/cache.py",
        )
        assert "Aarav" in viva_inst
        assert "set_active_question" in viva_inst
        assert "finish_viva" in viva_inst
        assert "Walk through the root cause of the concurrency defect." in viva_inst
        assert "app/cache.py" in viva_inst
        assert "NEVER reveal ground-truth answers" in viva_inst
        assert "Aarav" in viva_trigger


