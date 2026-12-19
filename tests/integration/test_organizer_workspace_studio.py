"""End-to-end integration tests for Organizer Workspace Studio, staging, and 4-stage Jury order."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from app.adk.adk_bridge import build_adk_jury_topology
from app.adk.code_diff_agent import CodeDiffReviewAgent
from app.adk.jury_judges import (
    AiCollabJudge,
    JudgeContext,
    PatchQualityJudge,
    RootCauseJudge,
)
from app.config import Settings
from app.main import create_app
from app.schemas.incident import GroundTruthIncident
from app.schemas.verdict import CodeDiffReview, JudgeDeliberation
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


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


def _collect_tree_paths(nodes: list[dict[str, object]]) -> set[str]:
    paths: set[str] = set()
    for node in nodes:
        path = str(node["path"])
        paths.add(path)
        children = node.get("children")
        if isinstance(children, list):
            paths.update(_collect_tree_paths(children))
    return paths


def _build_sde_upload_payload(
    *, extra_files: dict[str, bytes] | None = None
) -> tuple[list[tuple[str, tuple[str, bytes, str]]], list[str]]:
    sde_root = PROJECT_ROOT / "templates" / "sde"
    multipart_files: list[tuple[str, tuple[str, bytes, str]]] = []
    rel_paths: list[str] = []
    for file_path in sorted(sde_root.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(sde_root).as_posix()
        if any(part in {".git", "__pycache__", ".pytest_cache"} for part in Path(rel).parts):
            continue
        multipart_files.append(
            ("files", (file_path.name, file_path.read_bytes(), "application/octet-stream"))
        )
        rel_paths.append(rel)

    for rel, content in (extra_files or {}).items():
        multipart_files.append(
            ("files", (Path(rel).name, content, "application/octet-stream"))
        )
        rel_paths.append(rel)

    return multipart_files, rel_paths


def test_uploaded_folder_assessment_upload_and_traversal_blocking(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        # 1. Create UPLOADED_FOLDER assessment with empty repo_source_ref (defaults to "uploaded")
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Uploaded Project Assessment",
                "organization_name": "BugForge Labs",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "UPLOADED_FOLDER",
                "repo_source_ref": "",
                "time_limit_minutes": 45,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        assert assessment["repo_source_type"] == "UPLOADED_FOLDER"
        assert assessment["repo_source_ref"] == "uploaded"
        assert assessment["staged_ready"] is False
        assert assessment["scenario_injected"] is False

        # 2. Multi-file project folder upload (including ignored VCS/cache entries)
        upload_files = [
            ("files", ("app.py", b"def add(a: int, b: int) -> int:\n    return a + b\n", "text/x-python")),
            ("files", ("test_app.py", b"from src.app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", "text/x-python")),
            ("files", ("README.md", b"# Uploaded Demo\n", "text/markdown")),
            ("files", ("config", b"[core]\nrepositoryformatversion = 0\n", "text/plain")),
            ("files", ("index.js", b"module.exports = {};\n", "application/javascript")),
        ]
        rel_paths = [
            "src/app.py",
            "tests/test_app.py",
            "README.md",
            ".git/config",
            "node_modules/pkg/index.js",
        ]
        upload_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
            files=upload_files,
            data={"relative_paths": rel_paths},
        )
        assert upload_res.status_code == 200
        body = upload_res.json()
        assert body["staged_ready"] is True
        assert body["scenario_injected"] is False
        assert body["file_count"] == 3
        assert len(body["baseline_commit_sha"]) >= 7

        tree_paths = _collect_tree_paths(body["tree"])
        assert "src/app.py" in tree_paths
        assert "tests/test_app.py" in tree_paths
        assert "README.md" in tree_paths
        assert ".git/config" not in tree_paths
        assert "node_modules/pkg/index.js" not in tree_paths

        # Verify uploaded file content can be read back
        read_res = client.get(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
            params={"path": "src/app.py"},
        )
        assert read_res.status_code == 200
        assert "return a + b" in read_res.json()["content"]

        # 3. Verify ../ traversal paths are strictly blocked in folder upload
        for bad_path in ("../escape.py", "src/../../outside.txt", "/etc/passwd", "C:/Windows/win.ini"):
            bad_res = client.post(
                f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
                files=[("files", ("evil.py", b"print('escape')\n", "text/x-python"))],
                data={"relative_paths": [bad_path]},
            )
            assert bad_res.status_code in (400, 403), f"Expected rejection for {bad_path}, got {bad_res.status_code}"

        # 4. Verify ../ traversal inside a .zip archive is also strictly blocked
        bad_zip_buf = io.BytesIO()
        with zipfile.ZipFile(bad_zip_buf, "w") as zf:
            zf.writestr("../zip_escape.txt", "pwned")
        bad_zip_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
            files=[("files", ("malicious.zip", bad_zip_buf.getvalue(), "application/zip"))],
        )
        assert bad_zip_res.status_code in (400, 403)
        assert not (settings.plane_a_root / "assessments" / assessment_id / "zip_escape.txt").exists()


def test_empty_project_stage_init_browse_folder_write_read_and_jail(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    with TestClient(create_app(settings)) as client:
        # 1. Create EMPTY_PROJECT assessment
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Blank Workspace Studio Assessment",
                "organization_name": "Acme Eng",
                "role_track": "sde",
                "task_type": "NEW_PROJECT",
                "repo_source_type": "EMPTY_PROJECT",
                "repo_source_ref": "",
                "time_limit_minutes": 30,
            },
        )
        assert create_res.status_code == 201
        assessment_id = create_res.json()["assessment"]["assessment_id"]

        # 2. Initialize staged baseline via POST /stage/init
        init_res = client.post(f"/api/v1/organizer/assessments/{assessment_id}/stage/init")
        assert init_res.status_code == 200
        init_body = init_res.json()
        assert init_body["staged_ready"] is True
        assert init_body["scenario_injected"] is False
        assert len(init_body["baseline_commit_sha"]) >= 7
        assert "README.md" in _collect_tree_paths(init_body["tree"])

        # 3. Browse workspace files via GET /workspace/files
        browse_res = client.get(f"/api/v1/organizer/assessments/{assessment_id}/workspace/files")
        assert browse_res.status_code == 200
        assert browse_res.json()["staged_ready"] is True
        assert browse_res.json()["scenario_injected"] is False
        assert "README.md" in _collect_tree_paths(browse_res.json()["tree"])

        # 4. Create folder via POST /workspace/files/folder
        folder_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/folder",
            json={"path": "services/billing"},
        )
        assert folder_res.status_code == 201
        assert folder_res.json() == {"path": "services/billing", "created": True}

        # 5. Write a file via PUT /workspace/files/content
        file_content = (
            "def compute_total(subtotal: float, tax_rate: float) -> float:\n"
            "    return round(subtotal * (1.0 + tax_rate), 2)\n"
        )
        write_res = client.put(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
            json={"path": "services/billing/invoice.py", "content": file_content},
        )
        assert write_res.status_code == 200
        assert write_res.json()["path"] == "services/billing/invoice.py"
        assert write_res.json()["content"] == file_content

        # 6. Read the file back via GET /workspace/files/content
        read_res = client.get(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
            params={"path": "services/billing/invoice.py"},
        )
        assert read_res.status_code == 200
        assert read_res.json()["path"] == "services/billing/invoice.py"
        assert read_res.json()["content"] == file_content

        # Tree now lists both the folder and file
        browse_after = client.get(f"/api/v1/organizer/assessments/{assessment_id}/workspace/files")
        assert browse_after.status_code == 200
        after_paths = _collect_tree_paths(browse_after.json()["tree"])
        assert "services/billing" in after_paths
        assert "services/billing/invoice.py" in after_paths

        # 7. Path traversal & .git access are strictly blocked
        assert (
            client.get(
                f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
                params={"path": "../ground_truth/GroundTruthIncident.json"},
            ).status_code
            == 403
        )
        assert (
            client.put(
                f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
                json={"path": ".git/config", "content": "tampered"},
            ).status_code
            == 403
        )

        # 8. Delete the file and verify it is gone
        del_res = client.delete(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
            params={"path": "services/billing/invoice.py"},
        )
        assert del_res.status_code == 200
        assert del_res.json() == {"path": "services/billing/invoice.py", "deleted": True}
        assert (
            client.get(
                f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
                params={"path": "services/billing/invoice.py"},
            ).status_code
            == 404
        )


def test_staged_inject_preview_candidate_join_exact_snapshot_and_eval_lockdown(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    organizer_marker = "# ORGANIZER_STAGED_SNAPSHOT_MARKER_8842\nVerified before publish.\n"

    with TestClient(create_app(settings)) as client:
        # 1. Create UPLOADED_FOLDER assessment and upload SDE codebase + Organizer marker file
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Staged Concurrency Exam",
                "organization_name": "Stanford Systems",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "UPLOADED_FOLDER",
                "repo_source_ref": "",
                "time_limit_minutes": 45,
                "ai_prompt_budget": 10,
                "problem_statement_md": "Fix concurrent inventory oversell without regressing cache consistency.",
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]

        multipart_files, rel_paths = _build_sde_upload_payload(
            extra_files={"ORGANIZER_MARKER.md": organizer_marker.encode("utf-8")}
        )
        upload_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
            files=multipart_files,
            data={"relative_paths": rel_paths},
        )
        assert upload_res.status_code == 200
        assert upload_res.json()["staged_ready"] is True

        # 2. Explicitly run Scenario & Defect Injection Agent via POST /stage/inject
        inject_res = client.post(
            f"/api/v1/organizer/assessments/{assessment_id}/stage/inject",
            json={
                "injection_instructions": "Inject race condition in inventory reservation and stale cache release."
            },
        )
        assert inject_res.status_code == 200
        inject_body = inject_res.json()
        assert inject_body["scenario_injected"] is True
        assert len(inject_body["incident_commit_sha"]) >= 7
        assert inject_body["incident_diff"].strip() != ""
        assert len(inject_body["files_changed"]) >= 1
        assert inject_body["ground_truth"] is not None
        assert len(inject_body["ground_truth"]["defects"]) >= 1
        assert len(inject_body["ground_truth"]["hidden_verification_commands"]) >= 1
        assert inject_body["incident_ticket"] is not None
        assert inject_body["incident_ticket"]["title"].strip() != ""
        assert len(inject_body["incident_ticket"]["observed_symptoms"]) >= 1

        # Verify Plane A ground truth lives strictly outside the staged repo
        staged_repo = settings.plane_a_root / "assessments" / assessment_id / "repo"
        staged_gt_file = (
            settings.plane_a_root
            / "assessments"
            / assessment_id
            / "ground_truth"
            / "GroundTruthIncident.json"
        )
        assert staged_gt_file.is_file()
        assert not (staged_repo / "GroundTruthIncident.json").exists()

        # Capture exact staged file contents after injection
        staged_inventory_res = client.get(
            f"/api/v1/organizer/assessments/{assessment_id}/workspace/files/content",
            params={"path": "fulfillment/inventory.py"},
        )
        assert staged_inventory_res.status_code == 200
        staged_inventory_content = staged_inventory_res.json()["content"]

        # 3. Verify GET /stage/preview returns the exact staged artifacts
        preview_res = client.get(f"/api/v1/organizer/assessments/{assessment_id}/stage/preview")
        assert preview_res.status_code == 200
        preview_body = preview_res.json()
        assert preview_body["staged_ready"] is True
        assert preview_body["scenario_injected"] is True
        assert preview_body["incident_diff"] == inject_body["incident_diff"]
        assert preview_body["files_changed"] == inject_body["files_changed"]
        assert preview_body["ground_truth"] == inject_body["ground_truth"]
        assert preview_body["incident_ticket"] == inject_body["incident_ticket"]

        # 4. Candidate joins via invite code -> receives EXACT Organizer-staged files & ground truth
        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={
                "candidate_name": "Katherine Johnson",
                "candidate_email": "katherine@stanford.edu",
            },
        )
        assert join_res.status_code == 201
        join_body = join_res.json()
        session = join_body["session"]
        session_id = session["session_id"]
        assert session["mode"] == "EVAL_MODE"
        assert session["incident_commit_sha"] == inject_body["incident_commit_sha"]
        assert join_body["incident_ticket"]["title"] == inject_body["incident_ticket"]["title"]
        assert (
            join_body["incident_ticket"]["observed_symptoms"]
            == inject_body["incident_ticket"]["observed_symptoms"]
        )

        # Exact files preserved (no blind overwrite!)
        cand_marker = client.get(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "ORGANIZER_MARKER.md"},
        )
        assert cand_marker.status_code == 200
        assert cand_marker.json()["content"] == organizer_marker

        cand_inventory = client.get(
            f"/api/v1/sessions/{session_id}/files/content",
            params={"path": "fulfillment/inventory.py"},
        )
        assert cand_inventory.status_code == 200
        assert cand_inventory.json()["content"] == staged_inventory_content

        # Exact GroundTruthIncident cloned to session Plane A (session_id updated, defects identical)
        session_gt_path = settings.ground_truth_dir(session_id) / "GroundTruthIncident.json"
        assert session_gt_path.is_file()
        session_gt = GroundTruthIncident.model_validate_json(
            session_gt_path.read_text(encoding="utf-8")
        )
        assert session_gt.session_id == session_id
        assert session_gt.root_cause_summary == inject_body["ground_truth"]["root_cause_summary"]
        assert len(session_gt.defects) == len(inject_body["ground_truth"]["defects"])
        assert [d.model_dump(mode="json") for d in session_gt.defects] == inject_body[
            "ground_truth"
        ]["defects"]

        # 5. Verify EVAL_MODE 403 lockdown still strictly holds
        assert (
            client.post(
                f"/api/v1/sessions/{session_id}/coach/hint",
                json={"level": 1},
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/sessions/{session_id}/ground-truth").status_code == 403


def test_submit_runs_code_diff_review_before_three_judge_panel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(tmp_path)

    # 1. Verify declarative 4-stage ADK topology places code_diff_review_agent BEFORE parallel_three_judge_panel
    topology = build_adk_jury_topology(settings)
    stage_names = [stage["name"] for stage in topology["workflow"]["stages"]]
    assert stage_names == [
        "observers_and_hidden_verifier",
        "code_diff_review_agent",
        "parallel_three_judge_panel",
        "jury_synthesizer",
    ]

    # 2. Instrument CodeDiffReviewAgent and all 3 Judges to assert strict runtime execution order
    call_order: list[str] = []
    observed_judge_reviews: dict[str, CodeDiffReview | None] = {}

    orig_review = CodeDiffReviewAgent.review
    orig_root_eval = RootCauseJudge.evaluate
    orig_ai_eval = AiCollabJudge.evaluate
    orig_patch_eval = PatchQualityJudge.evaluate

    async def traced_review(self: CodeDiffReviewAgent, **kwargs: object) -> CodeDiffReview:
        call_order.append("code_diff_start")
        result = await orig_review(self, **kwargs)  # type: ignore[arg-type]
        call_order.append("code_diff_end")
        return result

    async def traced_root(self: RootCauseJudge, ctx: JudgeContext) -> JudgeDeliberation:
        call_order.append("judge_root_cause")
        observed_judge_reviews["judge_root_cause"] = ctx.code_diff_review
        return await orig_root_eval(self, ctx)

    async def traced_ai(self: AiCollabJudge, ctx: JudgeContext) -> JudgeDeliberation:
        call_order.append("judge_ai_collab")
        observed_judge_reviews["judge_ai_collab"] = ctx.code_diff_review
        return await orig_ai_eval(self, ctx)

    async def traced_patch(self: PatchQualityJudge, ctx: JudgeContext) -> JudgeDeliberation:
        call_order.append("judge_patch_quality")
        observed_judge_reviews["judge_patch_quality"] = ctx.code_diff_review
        return await orig_patch_eval(self, ctx)

    monkeypatch.setattr(CodeDiffReviewAgent, "review", traced_review)
    monkeypatch.setattr(RootCauseJudge, "evaluate", traced_root)
    monkeypatch.setattr(AiCollabJudge, "evaluate", traced_ai)
    monkeypatch.setattr(PatchQualityJudge, "evaluate", traced_patch)

    with TestClient(create_app(settings)) as client:
        # Stage & inject an UPLOADED_FOLDER assessment, join as candidate, apply clean fix, submit
        create_res = client.post(
            "/api/v1/organizer/assessments",
            json={
                "title": "Pipeline Ordering Verification",
                "organization_name": "BugForge QA",
                "role_track": "sde",
                "task_type": "BUG_FIX",
                "repo_source_type": "UPLOADED_FOLDER",
                "repo_source_ref": "",
                "time_limit_minutes": 45,
            },
        )
        assert create_res.status_code == 201
        assessment = create_res.json()["assessment"]
        assessment_id = assessment["assessment_id"]
        invite_code = assessment["invite_code"]

        multipart_files, rel_paths = _build_sde_upload_payload()
        assert (
            client.post(
                f"/api/v1/organizer/assessments/{assessment_id}/stage/upload",
                files=multipart_files,
                data={"relative_paths": rel_paths},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/organizer/assessments/{assessment_id}/stage/inject",
                json={"injection_instructions": ""},
            ).status_code
            == 200
        )

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={
                "candidate_name": "Alan Turing",
                "candidate_email": "alan@bletchley.org",
            },
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]

        # Candidate inspects file, logs hypothesis, applies canonical fix, and submits
        assert (
            client.get(
                f"/api/v1/sessions/{session_id}/files/content",
                params={"path": "fulfillment/inventory.py"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/sessions/{session_id}/hypothesis",
                json={
                    "hypothesis_text": "reserve() releases asyncio.Lock before await sleep(0) and release() skips cache.invalidate().",
                    "suspected_files": ["fulfillment/inventory.py"],
                    "supporting_evidence": [],
                },
            ).status_code
            == 200
        )
        clean_inventory = (
            PROJECT_ROOT / "templates" / "sde" / "fulfillment" / "inventory.py"
        ).read_text(encoding="utf-8")
        assert (
            client.put(
                f"/api/v1/sessions/{session_id}/files/content",
                json={"path": "fulfillment/inventory.py", "content": clean_inventory},
            ).status_code
            == 200
        )

        submit_res = client.post(f"/api/v1/sessions/{session_id}/submit")
        assert submit_res.status_code == 200
        assert submit_res.json()["status"] == "COMPLETED"

        verdict_res = client.get(f"/api/v1/sessions/{session_id}/verdict")
        assert verdict_res.status_code == 200
        verdict = verdict_res.json()

        # Assert CodeDiffReviewAgent ran strictly BEFORE all 3 Judges
        assert call_order[:2] == ["code_diff_start", "code_diff_end"]
        assert set(call_order[2:]) == {
            "judge_root_cause",
            "judge_ai_collab",
            "judge_patch_quality",
        }

        # Assert every Judge received the populated CodeDiffReview via JudgeContext
        for judge_id in ("judge_root_cause", "judge_ai_collab", "judge_patch_quality"):
            review = observed_judge_reviews[judge_id]
            assert review is not None, f"{judge_id} did not receive code_diff_review in JudgeContext"
            assert review.summary.strip() != ""
            assert verdict["code_diff_review"]["summary"] == review.summary

        # Assert JuryVerdict carries code_diff_review and judges cite CODE_DIFF_REVIEW
        assert verdict["passed"] is True
        assert verdict["code_diff_review"] is not None
        assert verdict["code_diff_review"]["summary"].strip() != ""
        patch_delib = next(
            d for d in verdict["deliberations"] if d["judge_id"] == "judge_patch_quality"
        )
        assert any(c["event_id"] == "CODE_DIFF_REVIEW" for c in patch_delib["evidence_citations"])
        assert "code_diff_review_hygiene" in patch_delib["sub_scores"]

        # Verify Organizer report exposes the same code_diff_review and verdict
        report_res = client.get(f"/api/v1/organizer/sessions/{session_id}/report")
        assert report_res.status_code == 200
        report = report_res.json()
        assert report["code_diff_review"] == verdict["code_diff_review"]
        assert report["verdict"]["passed"] is True
