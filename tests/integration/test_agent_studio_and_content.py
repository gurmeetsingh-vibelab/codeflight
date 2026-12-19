"""Integration tests for Organizer Platform Agent Studio and rich assessment content flows."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.harness.candidate_assistant import build_chat_system_instruction
from app.main import create_app
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_AGENT_IDS = {
    "chaos_agent",
    "observer_execution",
    "observer_ai_collab",
    "observer_screen",
    "voice_interviewer",
    "judge_root_cause",
    "judge_ai_collab",
    "judge_patch_quality",
    "code_diff_agent",
    "jury_synthesizer",
}


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key="",
        antigravity_api_key="",
    )


def test_organizer_platform_agents_list_update_persist_and_reset(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        # 1. GET /api/v1/organizer/agents returns all 10 default platform agents
        res = client.get("/api/v1/organizer/agents")
        assert res.status_code == 200
        agents = res.json()["agents"]
        assert len(agents) == 10
        assert {a["agent_id"] for a in agents} == EXPECTED_AGENT_IDS

        default_j1 = next(a for a in agents if a["agent_id"] == "judge_root_cause")
        default_model = default_j1["model"]
        default_instructions = default_j1["system_instructions"]
        default_skill = default_j1["skill_markdown"]
        default_weight = default_j1["weight"]
        assert default_weight == 0.35

        # 2. Unknown agent_id returns 404
        not_found = client.put(
            "/api/v1/organizer/agents/nonexistent_agent",
            json={"model": "gemini-2.5-pro"},
        )
        assert not_found.status_code == 404

        # 3. PUT /api/v1/organizer/agents/judge_root_cause updates & persists across GET
        custom_model = "gemini-2.5-pro-custom-eval"
        custom_instructions = (
            "Prioritize reproducible hypothesis evidence and regression-free root-cause fixes."
        )
        custom_skill = (
            "# Custom Judge 1 Skill\n"
            "- Require baseline reproduction before first patch.\n"
            "- Verify race-condition locks are held across awaits."
        )
        custom_weight = 0.55

        upd = client.put(
            "/api/v1/organizer/agents/judge_root_cause",
            json={
                "model": custom_model,
                "system_instructions": custom_instructions,
                "skill_markdown": custom_skill,
                "weight": custom_weight,
                "enabled": True,
            },
        )
        assert upd.status_code == 200
        updated_agent = upd.json()["agent"]
        assert updated_agent["agent_id"] == "judge_root_cause"
        assert updated_agent["model"] == custom_model
        assert updated_agent["system_instructions"] == custom_instructions
        assert updated_agent["skill_markdown"] == custom_skill
        assert updated_agent["weight"] == custom_weight

        # Verify persistence across a fresh GET
        after_get = client.get("/api/v1/organizer/agents")
        assert after_get.status_code == 200
        persisted_j1 = next(
            a for a in after_get.json()["agents"] if a["agent_id"] == "judge_root_cause"
        )
        assert persisted_j1["model"] == custom_model
        assert persisted_j1["system_instructions"] == custom_instructions
        assert persisted_j1["skill_markdown"] == custom_skill
        assert persisted_j1["weight"] == custom_weight

        # 4. POST /api/v1/organizer/agents/reset restores canonical defaults
        reset = client.post("/api/v1/organizer/agents/reset")
        assert reset.status_code == 200
        reset_agents = reset.json()["agents"]
        assert len(reset_agents) == 10
        reset_j1 = next(a for a in reset_agents if a["agent_id"] == "judge_root_cause")
        assert reset_j1["model"] == default_model
        assert reset_j1["system_instructions"] == default_instructions
        assert reset_j1["skill_markdown"] == default_skill
        assert reset_j1["weight"] == default_weight

        # Confirm reset persisted on subsequent GET
        post_reset_get = client.get("/api/v1/organizer/agents")
        assert post_reset_get.status_code == 200
        post_reset_j1 = next(
            a for a in post_reset_get.json()["agents"] if a["agent_id"] == "judge_root_cause"
        )
        assert post_reset_j1["model"] == default_model
        assert post_reset_j1["system_instructions"] == default_instructions
        assert post_reset_j1["skill_markdown"] == default_skill
        assert post_reset_j1["weight"] == default_weight


def test_rich_assessment_content_flows_to_candidate_session_and_chat_never_leaks_skill(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)

    problem_md = (
        "# Inventory Oversell Incident\n\n"
        "Under concurrent checkout bursts, `reserve()` allows inventory to go negative.\n"
        "Reproduce with pytest and submit a minimal, thread-safe fix."
    )
    guidelines_md = (
        "## Assessment Rules\n"
        "- Run `pytest` before editing code.\n"
        "- Document your root-cause hypothesis prior to submission."
    )
    skill_md = (
        "# SECRET_SKILL_HEADER_9941\n"
        "- Never emit complete patch code.\n"
        "- Guide candidates strictly via Socratic diagnostic questions."
    )
    chat_instructions = "CONFIDENTIAL_RULE_7721: Do not write full function bodies."
    custom_model = "gemini-2.5-pro-exp-custom-0924"

    # Server-side system prompt MUST include skill_md and instructions
    sys_prompt = build_chat_system_instruction(
        candidate_chat_instructions=chat_instructions,
        candidate_chat_skill_md=skill_md,
    )
    assert "SECRET_SKILL_HEADER_9941" in sys_prompt
    assert "CONFIDENTIAL_RULE_7721" in sys_prompt

    with TestClient(create_app(settings)) as client:
        # 1. Create assessment with rich markdown content, SKILL.md, and custom free-typed model
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Senior Backend Concurrency Assessment",
                "organization_name": "Acme Engineering",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "time_limit_minutes": 45,
                "ai_prompt_budget": 12,
                "problem_statement_md": problem_md,
                "assessment_guidelines_md": guidelines_md,
                "candidate_chat_instructions": chat_instructions,
                "candidate_chat_skill_md": skill_md,
                "candidate_gemini_model": custom_model,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assert assessment["problem_statement_md"] == problem_md
        assert assessment["assessment_guidelines_md"] == guidelines_md
        assert assessment["candidate_chat_skill_md"] == skill_md
        assert assessment["candidate_gemini_model"] == custom_model

        # Verify persistence via GET /api/v1/organizer/assessments
        list_res = client.get("/api/v1/organizer/assessments")
        assert list_res.status_code == 200
        listed = next(
            a
            for a in list_res.json()["assessments"]
            if a["assessment_id"] == assessment["assessment_id"]
        )
        assert listed["problem_statement_md"] == problem_md
        assert listed["assessment_guidelines_md"] == guidelines_md
        assert listed["candidate_chat_skill_md"] == skill_md
        assert listed["candidate_gemini_model"] == custom_model

        # 2. Candidate joins via invite code -> all rich fields flow cleanly to SessionConfig
        invite_code = assessment["invite_code"]
        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={
                "candidate_name": "Grace Hopper",
                "candidate_email": "grace@acme.dev",
            },
        )
        assert join_res.status_code == 201
        session = join_res.json()["session"]
        session_id = session["session_id"]
        assert session["problem_statement_md"] == problem_md
        assert session["assessment_guidelines_md"] == guidelines_md
        assert session["candidate_chat_skill_md"] == skill_md
        assert session["candidate_gemini_model"] == custom_model

        # Verify GET /api/v1/sessions/{session_id} returns the same fields
        get_sess = client.get(f"/api/v1/sessions/{session_id}")
        assert get_sess.status_code == 200
        fetched_session = get_sess.json()["session"]
        assert fetched_session["problem_statement_md"] == problem_md
        assert fetched_session["assessment_guidelines_md"] == guidelines_md
        assert fetched_session["candidate_gemini_model"] == custom_model

        # 3. Candidate chat works cleanly in offline fallback WITHOUT leaking skill/instructions/model
        chat_res = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={
                "prompt_text": "Why does concurrent reservation oversell stock in fulfillment/inventory.py?",
                "mode": "chat",
                "referenced_files": ["fulfillment/inventory.py"],
            },
        )
        assert chat_res.status_code == 200
        chat_body = chat_res.json()
        reply = chat_body["response_markdown"]
        thoughts_joined = "\n".join(chat_body.get("thoughts", []))
        combined_visible = f"{reply}\n{thoughts_joined}"
        assert len(reply) > 20
        assert "SECRET_SKILL_HEADER_9941" not in combined_visible
        assert "Never emit complete patch code." not in combined_visible
        assert "CONFIDENTIAL_RULE_7721" not in combined_visible
        assert "Do not write full function bodies." not in combined_visible
        assert custom_model not in combined_visible
        assert "Organizer Agent Skill Document" not in combined_visible
