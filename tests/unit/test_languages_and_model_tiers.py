"""Tests for multi-language registry, tiered Gemini agent models, and polyglot toolbox guards."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.main import create_app
from app.organizer_agent.tools import StagedWorkspaceToolbox
from app.schemas.agent_config import (
    MODEL_TIER_BALANCED,
    MODEL_TIER_CODING,
    MODEL_TIER_LITE,
    default_platform_agents,
)
from app.schemas.assessment import AssessmentConfig
from fastapi.testclient import TestClient


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "polyglot.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=Path(__file__).resolve().parents[2] / "templates",
        gemini_api_key=None,
    )


def test_supported_languages_endpoint_covers_major_languages(tmp_path: Path) -> None:
    with TestClient(create_app(_make_settings(tmp_path))) as client:
        res = client.get("/api/v1/organizer/languages")
        assert res.status_code == 200
        body = res.json()
        assert body["total"] >= 14
        ids = {lang["id"] for lang in body["languages"]}
        for required in ("python", "typescript", "javascript", "java", "cpp", "c", "csharp", "go", "rust", "sql", "devops_iac"):
            assert required in ids
        py_entry = next(lang for lang in body["languages"] if lang["id"] == "python")
        assert py_entry["runtime_available"] is True


def test_default_platform_agents_use_multi_tier_gemini_models() -> None:
    by_id = {a.agent_id: a for a in default_platform_agents()}
    assert by_id["chaos_agent"].model == MODEL_TIER_CODING
    assert by_id["code_diff_agent"].model == MODEL_TIER_CODING
    assert by_id["judge_root_cause"].model == MODEL_TIER_CODING
    assert by_id["judge_patch_quality"].model == MODEL_TIER_CODING

    assert by_id["judge_ai_collab"].model == MODEL_TIER_BALANCED
    assert by_id["jury_synthesizer"].model == MODEL_TIER_BALANCED

    assert by_id["observer_execution"].model == MODEL_TIER_LITE
    assert by_id["observer_ai_collab"].model == MODEL_TIER_LITE


def test_polyglot_toolbox_syntax_checks_and_hidden_command_isolation(tmp_path: Path) -> None:
    repo_dir = tmp_path / "repo"
    gt_dir = tmp_path / "gt"
    repo_dir.mkdir(parents=True)
    gt_dir.mkdir(parents=True)

    assessment = AssessmentConfig(
        title="Polyglot C++ / JS Workspace",
        role_track="sde",
        task_type="BUG_FIX",
        repo_source_type="EMPTY_PROJECT",
        repo_source_ref="empty",
    )
    toolbox = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        assessment=assessment,
        allow_writes=True,
    )

    # Rejects broken JSON and reverts cleanly
    bad_json = toolbox.write_file("config.json", '{"broken": ')
    assert "error" in bad_json
    assert not (repo_dir / "config.json").exists()

    # Accepts valid C++ & JS source files
    ok_cpp = toolbox.write_file("src/cache.cpp", "#include <iostream>\nint main() { return 0; }\n")
    assert "error" not in ok_cpp
    ok_js = toolbox.write_file("src/ledger.js", "export function add(a, b) { return a + b; }\n")
    assert "error" not in ok_js

    # Blocks shell chaining tokens in run_tests
    chained = toolbox.run_tests("python --version && echo pwned")
    assert "error" in chained

    # Supports non-Python hidden test filename + custom test runner command
    saved = toolbox.save_assessment_scenario(
        ticket_title="Ledger rounding discrepancy on boundary amounts",
        symptoms=["Totals are off by one cent on boundary values."],
        acceptance_criteria=["All boundary amounts compute exact integer cents."],
        root_cause_summary="Floating point division truncated fractional cents in ledger.js.",
        affected_files=["src/ledger.js"],
        hidden_test_filename="ledger_hidden.test.mjs",
        hidden_test_code="import assert from 'node:assert'; assert.strictEqual(1 + 1, 2);",
        hidden_test_command="node --test hidden_verification_suite/ledger_hidden.test.mjs",
    )
    assert saved["saved"] is True
    assert (gt_dir / "hidden_verification_suite" / "ledger_hidden.test.mjs").is_file()
    assert saved["hidden_test_commands"] == [
        "node --test hidden_verification_suite/ledger_hidden.test.mjs"
    ]


def test_academic_tracks_levels_tasks_and_unlimited_prompt_budget(tmp_path: Path) -> None:
    with TestClient(create_app(_make_settings(tmp_path))) as client:
        res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "CS201 Applied Data Structures Lab",
                "organization_name": "State University CS Dept",
                "role_track": "dsa_algorithms",
                "task_type": "ALGORITHMIC_SYSTEMS",
                "difficulty": "academic_core",
                "repo_source_type": "EMPTY_PROJECT",
                "repo_source_ref": "empty",
                "time_limit_minutes": 90,
                "ai_prompt_budget": None,
            },
        )
        assert res.status_code == 201
        assessment = res.json()["assessment"]
        assert assessment["role_track"] == "dsa_algorithms"
        assert assessment["task_type"] == "ALGORITHMIC_SYSTEMS"
        assert assessment["difficulty"] == "academic_core"
        assert assessment["ai_prompt_budget"] is None

        # Candidate can join cleanly with unlimited budget and academic track
        join_res = client.post(
            f"/api/v1/organizer/assessments/{assessment['invite_code']}/join",
            json={"candidate_name": "Student One", "candidate_email": "s1@uni.edu"},
        )
        assert join_res.status_code == 201
        session = join_res.json()["session"]
        assert session["role_track"] == "dsa_algorithms"
        assert session["difficulty"] == "academic_core"
        assert session["ai_prompt_budget"] is None

