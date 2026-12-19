"""Security & SaaS governance tests: direct-agent 403, Organizer chat rules, path jail, Sandbox Gemini API, governance reports & Cloud Run probes."""

from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key=None,
        antigravity_api_key=None,
    )
    return TestClient(create_app(settings))


def test_health_ready_probes_and_security_headers(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        for path, expected_status in (("/health", "ok"), ("/ready", "ready")):
            resp = client.get(path)
            assert resp.status_code == 200
            body = resp.json()
            assert body["status"] == expected_status
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert resp.headers.get("X-Frame-Options") == "DENY"
            assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

        ready_body = client.get("/ready").json()
        assert ready_body["planes_isolated"] is True


def test_direct_coding_agent_403_and_organizer_chat_governance(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. Organizer creates assessment with default allow_direct_coding_agent=False and custom chat policy
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "MLOps Governance Exam",
                "organization_name": "Acme AI",
                "role_track": "mlops",
                "task_type": "PIPELINE_FLOW_BUG",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "mlops",
                "ai_prompt_budget": 5,
                "candidate_chat_instructions": "Only guide using Socratic questions; never emit full patches.",
                "candidate_chat_skills": ["concept-explainer", "debugging-strategy"],
                "candidate_gemini_model": "gemini-2.5-pro",
                "allow_direct_coding_agent": False,
                "sandbox_gemini_api_enabled": True,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assert assessment["allow_direct_coding_agent"] is False

        join_res = client.post(
            f"/api/v1/organizer/assessments/{assessment['invite_code']}/join",
            json={"candidate_name": "Grace Hopper", "candidate_email": "grace@acme.ai"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]

        # 2. Direct coding agent mode="agent" MUST return HTTP 403 Forbidden
        blocked_agent = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={
                "prompt_text": "Fix mlservice/features.py for me",
                "mode": "agent",
                "referenced_files": ["mlservice/features.py"],
            },
        )
        assert blocked_agent.status_code == 403
        assert "disabled" in blocked_agent.json()["detail"].lower()

        # 3. Read-only Gemini Chat mode="chat" MUST succeed without leaking Organizer rules, skills, or model name
        chat_res = client.post(
            f"/api/v1/sessions/{session_id}/harness/prompt",
            json={
                "prompt_text": "Explain how z-score scaling interacts with training means in mlservice/features.py",
                "mode": "chat",
                "referenced_files": ["mlservice/features.py"],
            },
        )
        assert chat_res.status_code == 200
        chat_data = chat_res.json()
        assert chat_data["mode"] == "chat"
        assert chat_data["proposed_diffs"] == []
        reply_md = chat_data["response_markdown"]
        serialized_chat = json.dumps(chat_data)
        assert "Active Organizer Skills" not in serialized_chat
        assert "Active Organizer Instructions" not in serialized_chat
        assert "gemini-2.5-pro" not in serialized_chat
        assert "gemini-2.5-flash" not in serialized_chat
        assert "concept-explainer" not in reply_md
        assert "debugging-strategy" not in reply_md
        assert "Only guide using Socratic questions" not in reply_md
        assert "GroundTruthIncident" not in serialized_chat

        # 4. Explicitly enabling allow_direct_coding_agent=True permits mode="agent"
        opt_in = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "mlops",
                "mode": "EVAL_MODE",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "mlops",
                "allow_direct_coding_agent": True,
            },
        )
        assert opt_in.status_code == 201
        opt_in_sid = opt_in.json()["session"]["session_id"]
        allowed_agent = client.post(
            f"/api/v1/sessions/{opt_in_sid}/harness/prompt",
            json={
                "prompt_text": "Inspect mlservice/features.py",
                "mode": "agent",
                "referenced_files": ["mlservice/features.py"],
                "run_tests_tool": False,
            },
        )
        assert allowed_agent.status_code == 200
        assert allowed_agent.json()["mode"] == "agent"


def test_folder_create_and_file_delete_plane_b_path_jail(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        created = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "greenfield",
                "mode": "EVAL_MODE",
                "repo_source_type": "EMPTY_PROJECT",
                "repo_source_ref": "",
            },
        )
        assert created.status_code == 201
        session_id = created.json()["session"]["session_id"]

        # 1. Path traversal & .git access MUST return 403 on POST /files/folder
        for malicious_path in ("../escape_dir", "../../control/pwned", ".git/hooks", ".git", "."):
            res = client.post(
                f"/api/v1/sessions/{session_id}/files/folder",
                json={"path": malicious_path},
            )
            assert res.status_code == 403, f"Expected 403 for folder path {malicious_path!r}, got {res.status_code}"

        # 2. Path traversal & .git access MUST return 403 on DELETE /files/content
        for malicious_path in ("../outside.txt", "../../control/GroundTruthIncident.json", ".git/config", ".git", "."):
            res = client.delete(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": malicious_path},
            )
            assert res.status_code == 403, f"Expected 403 for delete path {malicious_path!r}, got {res.status_code}"

        # 3. Legitimate folder creation, file write, and file/folder deletion inside Plane B work cleanly
        mk = client.post(
            f"/api/v1/sessions/{session_id}/files/folder",
            json={"path": "custom_agent/utils"},
        )
        assert mk.status_code == 201
        assert mk.json() == {"path": "custom_agent/utils", "created": True}

        wr = client.put(
            f"/api/v1/sessions/{session_id}/files/content",
            json={"path": "custom_agent/utils/helper.py", "content": "VALUE = 42\n"},
        )
        assert wr.status_code == 200

        # 3b. Rename inside Plane B works, and traversal / .git rename attempts MUST return 403
        for bad_old, bad_new in (
            ("../outside.txt", "custom_agent/stolen.txt"),
            ("custom_agent/utils/helper.py", "../escape.py"),
            ("custom_agent/utils/helper.py", "../../control/pwned.py"),
            (".git/config", "custom_agent/git_config.txt"),
            ("custom_agent/utils/helper.py", ".git/hooks/pre-commit"),
            (".git", "custom_agent/dotgit"),
            (".", "custom_agent/root_copy"),
        ):
            bad_rename = client.post(
                f"/api/v1/sessions/{session_id}/files/rename",
                json={"old_path": bad_old, "new_path": bad_new},
            )
            assert bad_rename.status_code == 403, (
                f"Expected 403 for rename {bad_old!r} -> {bad_new!r}, got {bad_rename.status_code}"
            )

        renamed = client.post(
            f"/api/v1/sessions/{session_id}/files/rename",
            json={
                "old_path": "custom_agent/utils/helper.py",
                "new_path": "custom_agent/utils/renamed_helper.py",
            },
        )
        assert renamed.status_code == 200
        assert renamed.json() == {
            "old_path": "custom_agent/utils/helper.py",
            "new_path": "custom_agent/utils/renamed_helper.py",
            "renamed": True,
        }
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": "custom_agent/utils/helper.py"},
            ).status_code
            == 404
        )
        read_renamed = client.get(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "custom_agent/utils/renamed_helper.py"},
        )
        assert read_renamed.status_code == 200
        assert read_renamed.json()["content"] == "VALUE = 42\n"

        del_file = client.delete(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "custom_agent/utils/renamed_helper.py"},
        )
        assert del_file.status_code == 200
        assert del_file.json() == {"path": "custom_agent/utils/renamed_helper.py", "deleted": True}

        assert (
            client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": "custom_agent/utils/renamed_helper.py"},
            ).status_code
            == 404
        )

        del_dir = client.delete(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "custom_agent"},
        )
        assert del_dir.status_code == 200
        assert del_dir.json() == {"path": "custom_agent", "deleted": True}


def test_sandbox_gemini_policy_budget_and_custom_agent_telemetry(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. Disabled sandbox_gemini_api_enabled -> HTTP 403 Forbidden
        disabled_sess = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "aiops",
                "mode": "EVAL_MODE",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "aiops",
                "sandbox_gemini_api_enabled": False,
            },
        )
        assert disabled_sess.status_code == 201
        disabled_sid = disabled_sess.json()["session"]["session_id"]

        info_disabled = client.get(f"/api/v1/sessions/{disabled_sid}/sandbox/info")
        assert info_disabled.status_code == 200
        assert info_disabled.json()["enabled"] is False
        assert info_disabled.json()["api_key"] is None
        assert info_disabled.json()["key_source"] is None

        denied = client.post(
            f"/api/v1/sessions/{disabled_sid}/sandbox/gemini",
            json={"prompt": "Attempt unauthorized custom agent call"},
        )
        assert denied.status_code == 403

        # 2. Enabled sandbox_gemini_api_enabled with ai_prompt_budget=1 -> 1st call 200, 2nd call 429
        budget_sess = client.post(
            "/api/v1/sessions",
            json={
                "role_track": "aiops",
                "mode": "EVAL_MODE",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "aiops",
                "sandbox_gemini_api_enabled": True,
                "candidate_gemini_model": "gemini-2.5-flash",
                "ai_prompt_budget": 1,
            },
        )
        assert budget_sess.status_code == 201
        budget_sid = budget_sess.json()["session"]["session_id"]

        info_enabled = client.get(f"/api/v1/sessions/{budget_sid}/sandbox/info")
        assert info_enabled.status_code == 200
        info_body = info_enabled.json()
        assert info_body["enabled"] is True
        assert "allowed_model" not in info_body
        assert isinstance(info_body["api_key"], str)
        assert info_body["api_key"].startswith("bf_cand_")
        assert info_body["key_source"] == "scoped_proxy_token"
        assert info_body["remaining_prompts"] == 1
        assert "GEMINI_API_KEY" not in json.dumps(info_body)

        sandbox_token = info_body["api_key"]

        # Calling /sandbox/gemini WITHOUT X-API-Key header MUST fail closed with 401
        missing_key = client.post(
            f"/api/v1/sessions/{budget_sid}/sandbox/gemini",
            json={"prompt": "Unauthenticated call missing X-API-Key"},
        )
        assert missing_key.status_code == 401

        ok_call = client.post(
            f"/api/v1/sessions/{budget_sid}/sandbox/gemini",
            headers={"X-API-Key": sandbox_token},
            json={
                "messages": [{"role": "user", "content": "Hypothesis: dedup_window_sec is divided by 60"}],
                "system_instruction": "Analyze alert correlation logic concisely.",
                "temperature": 0.2,
            },
        )
        assert ok_call.status_code == 200
        ok_body = ok_call.json()
        assert ok_body["model"] == "gemini-2.5-flash"
        assert ok_body["remaining_prompts"] == 0
        assert "text" in ok_body

        # 2nd call MUST hit 429 Too Many Requests
        over_budget = client.post(
            f"/api/v1/sessions/{budget_sid}/sandbox/gemini",
            headers={"X-API-Key": sandbox_token},
            json={"prompt": "Second call exceeding budget"},
        )
        assert over_budget.status_code == 429

        # 3. Verify CUSTOM_AGENT_SCRIPT telemetry & governance_audit count
        assert client.post(f"/api/v1/sessions/{budget_sid}/submit").status_code == 200
        report = client.get(f"/api/v1/organizer/sessions/{budget_sid}/report")
        assert report.status_code == 200
        report_data = report.json()
        custom_agent_events = [
            e
            for e in report_data["timeline"]
            if e["event_type"] == "AI_PROMPT" and e["actor"] == "CUSTOM_AGENT_SCRIPT"
        ]
        assert len(custom_agent_events) == 1
        assert report_data["governance_audit"]["custom_agent_calls"] == 1


def test_organizer_report_diff_review_governance_audit_and_json_export(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "AIOps Production Triage Assessment",
                "organization_name": "CloudScale Corp",
                "role_track": "aiops",
                "task_type": "PIPELINE_FLOW_BUG",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "aiops",
                "candidate_chat_instructions": "Focus on time units and EWMA stability.",
                "candidate_chat_skills": ["sre-triage"],
                "candidate_gemini_model": "gemini-2.5-flash",
                "allow_direct_coding_agent": False,
                "sandbox_gemini_api_enabled": True,
            },
        )
        assert create_res.status_code == 201
        invite_code = create_res.json()["assessment"]["invite_code"]

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Linus Torvalds", "candidate_email": "linus@cloudscale.dev"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]

        # Read both buggy files, apply canonical fixes, log hypothesis, call Gemini Chat & Sandbox Gemini, submit
        for rel in ("aiops_pipeline/correlator.py", "aiops_pipeline/triage.py"):
            assert (
                client.get(
                    f"/api/v1/sessions/{session_id}/files/content",
                    params={"path": rel},
                ).status_code
                == 200
            )
            clean_src = (PROJECT_ROOT / "templates" / "aiops" / rel).read_text(encoding="utf-8")
            assert (
                client.put(
                    f"/api/v1/sessions/{session_id}/files/content",
                    json={"path": rel, "content": clean_src},
                ).status_code
                == 200
            )

        assert (
            client.post(
                f"/api/v1/sessions/{session_id}/hypothesis",
                json={
                    "hypothesis_text": "correlator divides dedup_window_sec by 60 and triage updates EWMA before anomaly check",
                    "suspected_files": ["aiops_pipeline/correlator.py", "aiops_pipeline/triage.py"],
                    "supporting_evidence": [],
                },
            ).status_code
            == 200
        )
        sandbox_info = client.get(f"/api/v1/sessions/{session_id}/sandbox/info").json()
        assert (
            client.post(
                f"/api/v1/sessions/{session_id}/sandbox/gemini",
                headers={"X-API-Key": sandbox_info["api_key"]},
                json={"prompt": "Verify EWMA drift immunity because anomaly returns early"},
            ).status_code
            == 200
        )
        assert client.post(f"/api/v1/sessions/{session_id}/submit").status_code == 200

        # 1. Verify Organizer /report includes code_diff_review, governance_audit, and organizer_chat_policy
        report_res = client.get(f"/api/v1/organizer/sessions/{session_id}/report")
        assert report_res.status_code == 200
        data = report_res.json()

        assert data["verdict"]["passed"] is True
        assert data["code_diff_review"] is not None
        assert data["verdict"]["code_diff_review"] == data["code_diff_review"]
        assert data["code_diff_review"]["reviewed_by"] == "antigravity_code_diff_agent"
        assert len(data["code_diff_review"]["strengths"]) >= 1
        assert "aiops" in data["code_diff_review"]["summary"].lower()

        assert data["governance_audit"] is not None
        assert data["verdict"]["governance_audit"] == data["governance_audit"]
        assert data["governance_audit"]["policy_compliant"] is True
        assert data["governance_audit"]["eval_mode_enforced"] is True
        assert data["governance_audit"]["secret_isolation_verified"] is True
        assert data["governance_audit"]["custom_agent_calls"] == 1
        assert data["governance_audit"]["total_events_traced"] >= 6

        assert data["organizer_chat_policy"]["allow_direct_coding_agent"] is False
        assert data["organizer_chat_policy"]["candidate_chat_skills"] == ["sre-triage"]

        # 2. Verify /report/export returns valid downloadable JSON with attachment header
        export_res = client.get(f"/api/v1/organizer/sessions/{session_id}/report/export")
        assert export_res.status_code == 200
        assert "application/json" in export_res.headers.get("content-type", "")
        content_disp = export_res.headers.get("content-disposition", "")
        assert "attachment" in content_disp
        assert f"codeflight-governance-report-{session_id}.json" in content_disp

        exported = json.loads(export_res.text)
        assert exported["report_schema_version"] == "1.1"
        assert "exported_at" in exported
        assert exported["session"]["session_id"] == session_id
        assert exported["code_diff_review"] == data["code_diff_review"]
        assert exported["governance_audit"] == data["governance_audit"]


def test_organizer_patch_policy_and_sandbox_api_key_isolation(tmp_path: Path) -> None:
    plane_a_secret = "AIza-PLANE-A-TOP-SECRET-KEY-999999"
    org_candidate_key = "AIzaSy-ORGANIZER-CANDIDATE-KEY-42"

    settings = Settings(
        persistence_backend="local",
        sqlite_db_path=tmp_path / "bugforge.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key=plane_a_secret,
        antigravity_api_key="agy-plane-a-secret-888",
    )

    with TestClient(create_app(settings)) as client:
        # 1. Create assessment without candidate_api_key
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Policy Update & Key Isolation Exam",
                "organization_name": "SecOps Labs",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "TEMPLATE",
                "repo_source_ref": "sde",
                "candidate_chat_instructions": "Initial instructions",
                "candidate_chat_skills": ["initial-skill"],
                "sandbox_gemini_api_enabled": True,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]

        # 2. PATCH updates instructions, skills, and organizer-provided candidate_api_key
        patch_res = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={
                "candidate_chat_instructions": "Strict Socratic guidance only; no direct code patches.",
                "candidate_chat_skills": ["socratic-hints", "architecture-review"],
                "candidate_api_key": org_candidate_key,
                "ai_prompt_budget": 12,
                "sandbox_gemini_api_enabled": True,
            },
        )
        assert patch_res.status_code == 200
        updated = patch_res.json()["assessment"]
        assert updated["candidate_chat_instructions"] == "Strict Socratic guidance only; no direct code patches."
        assert updated["candidate_chat_skills"] == ["socratic-hints", "architecture-review"]
        # Raw organizer API key MUST be masked in API responses (never returned in plaintext)
        assert updated["candidate_api_key"] != org_candidate_key
        assert "••••" in (updated["candidate_api_key"] or "")
        assert org_candidate_key not in json.dumps(updated)
        assert updated["ai_prompt_budget"] == 12

        # Verify persistence via GET /organizer/assessments (still masked) and echoing masked key preserves real key
        listed = client.get("/api/v1/organizer/assessments")
        assert listed.status_code == 200
        persisted = next(a for a in listed.json()["assessments"] if a["assessment_id"] == assessment_id)
        assert persisted["candidate_chat_instructions"] == "Strict Socratic guidance only; no direct code patches."
        assert persisted["candidate_chat_skills"] == ["socratic-hints", "architecture-review"]
        assert persisted["candidate_api_key"] == updated["candidate_api_key"]
        assert org_candidate_key not in json.dumps(persisted)
        assert persisted["ai_prompt_budget"] == 12

        preserve_res = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={"candidate_api_key": persisted["candidate_api_key"], "ai_prompt_budget": 12},
        )
        assert preserve_res.status_code == 200
        assert preserve_res.json()["assessment"]["candidate_api_key"] == updated["candidate_api_key"]

        # Unknown assessment_id returns 404
        assert (
            client.patch(
                "/api/v1/organizer/assessments/does-not-exist",
                json={"ai_prompt_budget": 3},
            ).status_code
            == 404
        )

        # 3. Candidate joining receives ONLY a scoped bf_cand_ proxy token; neither Plane A key NOR raw organizer key leaks
        join_org_key = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Ada Lovelace", "candidate_email": "ada@secops.dev"},
        )
        assert join_org_key.status_code == 201
        assert org_candidate_key not in json.dumps(join_org_key.json())
        assert plane_a_secret not in json.dumps(join_org_key.json())
        sid_org_key = join_org_key.json()["session"]["session_id"]

        info_org = client.get(f"/api/v1/sessions/{sid_org_key}/sandbox/info")
        assert info_org.status_code == 200
        info_org_body = info_org.json()
        assert info_org_body["enabled"] is True
        assert isinstance(info_org_body["api_key"], str)
        assert info_org_body["api_key"].startswith("bf_cand_")
        assert info_org_body["key_source"] == "organizer_key_proxied"
        assert plane_a_secret not in json.dumps(info_org_body)
        assert org_candidate_key not in json.dumps(info_org_body)

        # Missing OR mismatched X-API-Key header (even the raw organizer key!) MUST be rejected with 401
        assert (
            client.post(
                f"/api/v1/sessions/{sid_org_key}/sandbox/gemini",
                json={"prompt": "Unauthorized call without header"},
            ).status_code
            == 401
        )
        bad_key_res = client.post(
            f"/api/v1/sessions/{sid_org_key}/sandbox/gemini",
            headers={"X-API-Key": org_candidate_key},
            json={"prompt": "Attempt using raw organizer key instead of scoped proxy token"},
        )
        assert bad_key_res.status_code == 401

        # 4. Clearing candidate_api_key -> new session auto-generates bf_cand_ scoped token
        clear_key = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={"candidate_api_key": None, "sandbox_gemini_api_enabled": True},
        )
        assert clear_key.status_code == 200
        assert clear_key.json()["assessment"]["candidate_api_key"] is None

        join_auto = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Alan Turing", "candidate_email": "alan@secops.dev"},
        )
        assert join_auto.status_code == 201
        sid_auto = join_auto.json()["session"]["session_id"]

        info_auto = client.get(f"/api/v1/sessions/{sid_auto}/sandbox/info")
        assert info_auto.status_code == 200
        info_auto_body = info_auto.json()
        assert info_auto_body["enabled"] is True
        assert isinstance(info_auto_body["api_key"], str)
        assert info_auto_body["api_key"].startswith("bf_cand_")
        assert info_auto_body["key_source"] == "scoped_proxy_token"
        assert plane_a_secret not in json.dumps(info_auto_body)

        # 5. Disabling sandbox_gemini_api_enabled -> /sandbox/info returns api_key=None and never leaks Plane A key
        disable_sandbox = client.patch(
            f"/api/v1/organizer/assessments/{assessment_id}",
            json={"sandbox_gemini_api_enabled": False, "candidate_api_key": org_candidate_key},
        )
        assert disable_sandbox.status_code == 200
        assert disable_sandbox.json()["assessment"]["sandbox_gemini_api_enabled"] is False

        join_disabled = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Margaret Hamilton", "candidate_email": "margaret@secops.dev"},
        )
        assert join_disabled.status_code == 201
        sid_disabled = join_disabled.json()["session"]["session_id"]

        info_dis = client.get(f"/api/v1/sessions/{sid_disabled}/sandbox/info")
        assert info_dis.status_code == 200
        info_dis_body = info_dis.json()
        assert info_dis_body["enabled"] is False
        assert info_dis_body["api_key"] is None
        assert info_dis_body["key_source"] is None
        assert plane_a_secret not in json.dumps(info_dis_body)
        assert org_candidate_key not in json.dumps(info_dis_body)
