"""Integration & release verification tests for Organizer Memory v2, Live Context Engine,
Tool-Level Guardrails, Cloud Run Persistence Parity, and Book-Quality Assessment Dossier.
"""

from __future__ import annotations

import asyncio
import io
import os
import zipfile
from pathlib import Path

from app.config import Settings
from app.ingestion.git_ops import commit_checkpoint, initialize_clean_baseline
from app.main import create_app
from app.memory import (
    ContextMetrics,
    WorkspaceGuardrails,
    WorkspaceMemoryState,
    build_organizer_turn_context,
    check_problem_brief_spoilers,
    load_workspace_memory,
    record_organizer_turn_memory,
    save_workspace_memory,
    workspace_memory_path,
)
from app.organizer_agent import (
    AgentStepCitation,
    AssessmentDossier,
    OrganizerAgentMessage,
    StagedWorkspaceToolbox,
    dossier_path,
    history_file_path,
)
from app.persistence.local_sqlite import LocalSqliteRepository
from app.schemas.assessment import AssessmentConfig
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "memory_v2_dossier.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=PROJECT_ROOT / "templates",
        gemini_api_key=None,
        antigravity_api_key=None,
    )


def _create_empty_assessment(client: TestClient, title: str = "Memory v2 Dossier QA") -> dict:
    created = client.post(
        "/api/v1/organizer/assessments",
        json={
            "title": title,
            "organization_name": "CodeFlight QA",
            "role_track": "sde",
            "task_type": "BUG_FIX",
            "repo_source_type": "EMPTY_PROJECT",
            "repo_source_ref": "empty",
            "time_limit_minutes": 45,
        },
    )
    assert created.status_code == 201
    return created.json()["assessment"]


def _make_zip_bytes(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_path, content in entries.items():
            zf.writestr(rel_path, content.encode("utf-8"))
    return buf.getvalue()


def test_memory_v2_non_duplication_window_and_overflow_compaction(tmp_path: Path) -> None:
    """Verify <=8 turns never duplicate into rolling_summary and >8 turns trigger overflow compaction."""
    stage_dir = (tmp_path / "stage").resolve()
    repo_dir = (stage_dir / "repo").resolve()
    repo_dir.mkdir(parents=True)
    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "service.py").write_text("VALUE = 1\n", encoding="utf-8")

    # 1. Exactly 8 turns (within sliding window) MUST NOT populate rolling_summary
    eight_turns = [
        OrganizerAgentMessage(
            message_id=f"m-{i}",
            role="user" if i % 2 == 0 else "assistant",
            mode="agent",
            content=f"Turn {i}: inspecting service architecture in `src/service.py`.",
            files_changed=["src/service.py"] if i % 2 == 1 else [],
        )
        for i in range(8)
    ]
    state_at_8 = record_organizer_turn_memory(
        stage_dir,
        history=eight_turns,
        latest_steps=[
            AgentStepCitation(
                step_index=1,
                action="EDIT_FILE",
                tool_name="write_file",
                summary="Updated src/service.py (+4/-1 lines)",
                target_path="src/service.py",
                lines_added=4,
                lines_removed=1,
            ),
            AgentStepCitation(
                step_index=2,
                action="EDIT_FILE",
                tool_name="write_file",
                summary="Stale path that does not exist on disk",
                target_path="src/missing_ghost.py",
            ),
        ],
        files_changed=["src/service.py", "src/missing_ghost.py"],
        repo_dir=repo_dir,
    )
    assert state_at_8.rolling_summary == ""
    assert state_at_8.total_turns_archived == 0
    assert state_at_8.compaction_count == 0
    # Non-existent file pruned because repo_dir was passed
    assert state_at_8.active_files_context == ["src/service.py"]

    # Manual organizer summary is preserved untouched while still <= 8 turns
    state_at_8.rolling_summary = "Organizer note: keep latency checks deterministic."
    save_workspace_memory(stage_dir, state_at_8)
    still_at_8 = record_organizer_turn_memory(
        stage_dir,
        history=eight_turns,
        latest_steps=[],
        files_changed=["src/service.py"],
        repo_dir=repo_dir,
    )
    assert still_at_8.rolling_summary == "Organizer note: keep latency checks deterministic."
    assert still_at_8.total_turns_archived == 0
    assert still_at_8.compaction_count == 0

    # 2. 10 turns (> 8) archives ONLY the 2 overflow turns into rolling_summary + structured notes
    ten_turns = [
        OrganizerAgentMessage(
            message_id="m-0",
            role="user",
            mode="agent",
            content="Design FastAPI ledger service architecture around `src/service.py`.",
        ),
        OrganizerAgentMessage(
            message_id="m-1",
            role="assistant",
            mode="agent",
            content=(
                "Implemented core billing ledger module.\n"
                "TODO: failing test for negative refund boundary still needs to be fixed."
            ),
            files_changed=["src/service.py"],
            steps=[
                AgentStepCitation(
                    step_index=1,
                    action="RUN_TESTS",
                    tool_name="run_tests",
                    summary="pytest boundary suite failed on negative refund",
                    status="error",
                )
            ],
        ),
        *[
            OrganizerAgentMessage(
                message_id=f"m-{i}",
                role="user" if i % 2 == 0 else "assistant",
                mode="agent",
                content=f"Recent window turn {i} refining acceptance criteria.",
            )
            for i in range(2, 10)
        ],
    ]
    compacted_10 = record_organizer_turn_memory(
        stage_dir,
        history=ten_turns,
        latest_steps=[
            AgentStepCitation(
                step_index=1,
                action="SCENARIO_SAVED",
                tool_name="save_assessment_scenario",
                summary="Saved billing scenario (1 file)",
                detail="Ticket: Billing boundary drift",
            )
        ],
        files_changed=["src/service.py"],
        repo_dir=repo_dir,
    )
    assert compacted_10.total_turns_archived == 2
    assert compacted_10.compaction_count == 1
    assert "Organizer note: keep latency checks deterministic." in compacted_10.rolling_summary
    assert "Design FastAPI ledger service architecture" in compacted_10.rolling_summary
    # Recent turns (2..9) MUST NOT be duplicated into rolling_summary
    assert "Recent window turn 9" not in compacted_10.rolling_summary
    assert any("src/service.py" in note for note in compacted_10.architecture_notes)
    assert len(compacted_10.open_issues) >= 1
    assert any(
        "negative refund" in issue.lower() or "failing test" in issue.lower()
        for issue in compacted_10.open_issues
    )
    assert "Saved billing scenario" in compacted_10.scenario_state_summary

    # Re-running with same 10-turn history does NOT re-compact redundantly
    same_10 = record_organizer_turn_memory(
        stage_dir,
        history=ten_turns,
        latest_steps=[],
        files_changed=[],
        repo_dir=repo_dir,
    )
    assert same_10.compaction_count == 1
    assert same_10.total_turns_archived == 2

    # Growing to 12 turns compacts the next overflow delta and increments compaction_count
    twelve_turns = [
        *ten_turns,
        OrganizerAgentMessage(
            message_id="m-10",
            role="user",
            mode="agent",
            content="Turn 10: double check idempotency headers.",
        ),
        OrganizerAgentMessage(
            message_id="m-11",
            role="assistant",
            mode="agent",
            content="Turn 11: verified idempotency checks.",
        ),
    ]
    compacted_12 = record_organizer_turn_memory(
        stage_dir,
        history=twelve_turns,
        latest_steps=[],
        files_changed=[],
        repo_dir=repo_dir,
    )
    assert compacted_12.total_turns_archived == 4
    assert compacted_12.compaction_count == 2


def test_live_context_assembly_snapshot_active_file_hidden_suite_and_metrics(tmp_path: Path) -> None:
    """Verify build_organizer_turn_context assembles live tree, active editor file, Plane A suite,
    non-duplicated multi-turn gemini_contents with action footers, and accurate ContextMetrics.
    """
    stage_dir = (tmp_path / "stage").resolve()
    repo_dir = (stage_dir / "repo").resolve()
    gt_dir = (stage_dir / "ground_truth").resolve()
    repo_dir.mkdir(parents=True)
    gt_dir.mkdir(parents=True)

    (repo_dir / "src").mkdir()
    (repo_dir / "src" / "ledger.py").write_text(
        "def compute_fee(amount_cents: int) -> int:\n    return amount_cents // 100\n",
        encoding="utf-8",
    )
    (repo_dir / "README.md").write_text("# Billing Ledger\n", encoding="utf-8")
    # Ephemeral cache file that MUST be ignored from live repo tree
    pycache = repo_dir / "src" / "__pycache__"
    pycache.mkdir()
    (pycache / "ledger.cpython-312.pyc").write_bytes(b"\x00\x01")

    initialize_clean_baseline(repo_dir)
    (repo_dir / "src" / "ledger.py").write_text(
        "def compute_fee(amount_cents: int) -> int:\n"
        "    # subtle rounding defect\n"
        "    return (amount_cents * 2) // 100\n",
        encoding="utf-8",
    )
    commit_checkpoint(repo_dir, "incident-active")

    # Populate Plane A artifacts
    suite_dir = gt_dir / "hidden_verification_suite"
    suite_dir.mkdir(parents=True)
    (suite_dir / "test_hidden_fee.py").write_text("def test_fee(): assert True\n", encoding="utf-8")
    (gt_dir / "CandidateTicket.json").write_text(
        '{"title": "Checkout Fee Drift", "severity": "SEV2"}',
        encoding="utf-8",
    )
    (gt_dir / "GroundTruthIncident.json").write_text(
        '{"root_cause_summary": "Integer floor division drops fractional fee cents."}',
        encoding="utf-8",
    )
    (gt_dir / "assessment_dossier.json").write_text("{}", encoding="utf-8")

    assessment = AssessmentConfig(
        title="Fee Calculation Assessment",
        role_track="sde",
        task_type="BUG_FIX",
        repo_source_type="EMPTY_PROJECT",
        repo_source_ref="empty",
        problem_statement_md="Customers see mismatched checkout fees on micro-transactions.",
    )
    memory_state = WorkspaceMemoryState(
        rolling_summary="Earlier turns initialized the billing repository.",
        active_files_context=["src/ledger.py"],
        total_turns_archived=2,
        compaction_count=1,
    )

    # Build 10-turn history (2 archived + 8 recent window) with tool steps on model turns
    history = [
        OrganizerAgentMessage(
            message_id="h-0",
            role="user",
            mode="agent",
            content="ARCHIVED_TURN_ZERO_SHOULD_NOT_BE_IN_GEMINI_CONTENTS",
        ),
        OrganizerAgentMessage(
            message_id="h-1",
            role="assistant",
            mode="agent",
            content="ARCHIVED_TURN_ONE_SHOULD_NOT_BE_IN_GEMINI_CONTENTS",
        ),
        *[
            OrganizerAgentMessage(
                message_id=f"h-{i}",
                role="user" if i % 2 == 0 else "assistant",
                mode="agent",
                content=f"Window message {i}",
                steps=(
                    [
                        AgentStepCitation(
                            step_index=1,
                            action="EDIT_FILE",
                            tool_name="write_file",
                            summary="Updated src/ledger.py (+2/-1 lines)",
                            target_path="src/ledger.py",
                            lines_added=2,
                            lines_removed=1,
                        ),
                        AgentStepCitation(
                            step_index=2,
                            action="RUN_TESTS",
                            tool_name="run_tests",
                            summary="Ran pytest -q (passed)",
                        ),
                    ]
                    if i % 2 == 1
                    else []
                ),
            )
            for i in range(2, 10)
        ],
    ]

    assembled = build_organizer_turn_context(
        assessment,
        stage_dir,
        repo_dir,
        gt_dir,
        history,
        memory_state,
        active_editor_file="src/ledger.py",
        recent_limit=8,
        context_budget_tokens=24000,
    )

    snap = assembled.live_workspace_snapshot
    # Live repo tree (excluding __pycache__)
    assert "src/ledger.py" in snap
    assert "README.md" in snap
    assert "__pycache__" not in snap
    # Active editor file excerpt included
    assert "Active Editor File (`src/ledger.py`" in snap
    assert "def compute_fee(amount_cents: int)" in snap
    # Plane A hidden suite & staged scenario awareness included
    assert "Checkout Fee Drift" in snap
    assert "Integer floor division drops fractional fee cents." in snap
    assert "test_hidden_fee.py" in snap
    assert "assessment_dossier.json" in snap

    # Structured multi-turn gemini_contents strictly covers recent 8 turns with action footers
    assert len(assembled.gemini_contents) == 8
    combined_recent = "\n".join(item["text"] for item in assembled.gemini_contents)
    assert "ARCHIVED_TURN_ZERO_SHOULD_NOT_BE_IN_GEMINI_CONTENTS" not in combined_recent
    assert "ARCHIVED_TURN_ONE_SHOULD_NOT_BE_IN_GEMINI_CONTENTS" not in combined_recent
    assert assembled.gemini_contents[0]["role"] == "user"
    assert assembled.gemini_contents[1]["role"] == "model"
    assert "[Actions: edited src/ledger.py (+2/-1), Ran pytest -q (passed)]" in assembled.gemini_contents[1]["text"]
    assert "Recent conversation context:" in assembled.flat_history_fallback

    # Accurate ContextMetrics
    metrics = assembled.metrics
    assert isinstance(metrics, ContextMetrics)
    assert metrics.estimated_context_tokens > 0
    assert metrics.context_budget_tokens == 24000
    assert 0.0 < metrics.context_utilization_pct <= 100.0
    assert metrics.recent_turns_in_window == 8
    assert metrics.archived_turns == 2
    assert metrics.active_files_count == 1
    assert metrics.repo_files_count == 2

    # Active editor file MUST be strictly jailed (traversal rejected silently)
    outside_secret = tmp_path / "outside_secret.txt"
    outside_secret.write_text("TOP_SECRET_OUTSIDE_REPO", encoding="utf-8")
    escaped_ctx = build_organizer_turn_context(
        assessment,
        stage_dir,
        repo_dir,
        gt_dir,
        history,
        memory_state,
        active_editor_file="../../outside_secret.txt",
    )
    assert "TOP_SECRET_OUTSIDE_REPO" not in escaped_ctx.live_workspace_snapshot


def test_auto_reconciliation_on_edit_delete_reupload_and_stage_clear(tmp_path: Path) -> None:
    """Verify manual file edits, deletions, zip re-uploads, and stage clears keep memory synced
    while preserving pinned_decisions and guardrails across repo replacements.
    """
    settings = _make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        assessment = _create_empty_assessment(client, "Auto Reconciliation Test")
        aid = assessment["assessment_id"]
        assert client.post(f"/api/v1/organizer/assessments/{aid}/stage/init").status_code == 200

        # Persist organizer pinned decisions, custom guardrails, notes, and summary
        put_res = client.put(
            f"/api/v1/organizer/assessments/{aid}/agent/memory",
            json={
                "rolling_summary": "Stale summary from first project.",
                "architecture_notes": ["Uses legacy billing module"],
                "open_issues": ["Need edge case tests"],
                "pinned_decisions": ["Zero external dependencies", "Target senior level"],
                "guardrails": {
                    "enforce_no_syntax_errors": True,
                    "enforce_hidden_test_isolation": True,
                    "enforce_natural_language_brief": True,
                    "custom_rules": ["All tests must finish under 1s"],
                },
            },
        )
        assert put_res.status_code == 200

        # 1. Manual file edits update active_files_context (most recently edited first)
        assert (
            client.put(
                f"/api/v1/organizer/assessments/{aid}/workspace/files/content",
                json={"path": "src/alpha.py", "content": "ALPHA = 1\n"},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/organizer/assessments/{aid}/workspace/files/content",
                json={"path": "src/beta.py", "content": "BETA = 2\n"},
            ).status_code
            == 200
        )
        mem_after_edits = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory").json()["memory"]
        assert mem_after_edits["active_files_context"][:2] == ["src/beta.py", "src/alpha.py"]

        # 2. Manual file delete prunes it from active_files_context immediately
        del_file = client.delete(
            f"/api/v1/organizer/assessments/{aid}/workspace/files/content",
            params={"path": "src/alpha.py"},
        )
        assert del_file.status_code == 200
        mem_after_del = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory").json()["memory"]
        assert "src/alpha.py" not in mem_after_del["active_files_context"]
        assert "src/beta.py" in mem_after_del["active_files_context"]

        # Create a chat history entry so we can confirm re-upload clears stale history
        chat_res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat",
            json={"mode": "chat", "message": "Summarize this workspace"},
        )
        assert chat_res.status_code == 200
        assert len(client.get(f"/api/v1/organizer/assessments/{aid}/agent/history").json()["messages"]) == 2

        # 3. Re-uploading a new zip resets stale summary/notes/issues/files/history, preserving rules
        raw_zip = _make_zip_bytes(
            {
                "new_project/app.py": "def run() -> int:\n    return 42\n",
                "new_project/README.md": "# Replacement Repo\n",
            }
        )
        upload_res = client.post(
            f"/api/v1/organizer/assessments/{aid}/stage/upload",
            files=[("files", ("replacement.zip", raw_zip, "application/zip"))],
        )
        assert upload_res.status_code == 200

        mem_after_upload = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory").json()["memory"]
        assert mem_after_upload["rolling_summary"] == ""
        assert mem_after_upload["architecture_notes"] == []
        assert mem_after_upload["open_issues"] == []
        assert mem_after_upload["scenario_state_summary"] == ""
        assert mem_after_upload["active_files_context"] == []
        assert mem_after_upload["total_turns_archived"] == 0
        assert mem_after_upload["compaction_count"] == 0
        # Pinned decisions & guardrails MUST survive!
        assert mem_after_upload["pinned_decisions"] == ["Zero external dependencies", "Target senior level"]
        assert mem_after_upload["guardrails"]["custom_rules"] == ["All tests must finish under 1s"]
        assert client.get(f"/api/v1/organizer/assessments/{aid}/agent/history").json()["messages"] == []

        # Populate new active file + summary again, then clear entire stage via DELETE /stage
        assert (
            client.put(
                f"/api/v1/organizer/assessments/{aid}/workspace/files/content",
                json={"path": "app.py", "content": "def run() -> int:\n    return 99\n"},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/organizer/assessments/{aid}/agent/memory",
                json={"rolling_summary": "Temporary summary before clear"},
            ).status_code
            == 200
        )

        clear_res = client.delete(f"/api/v1/organizer/assessments/{aid}/stage")
        assert clear_res.status_code == 200
        assert clear_res.json()["cleared"] is True

        mem_after_clear = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory").json()["memory"]
        assert mem_after_clear["rolling_summary"] == ""
        assert mem_after_clear["active_files_context"] == []
        assert mem_after_clear["pinned_decisions"] == ["Zero external dependencies", "Target senior level"]
        assert mem_after_clear["guardrails"]["custom_rules"] == ["All tests must finish under 1s"]


def test_toolbox_guardrail_enforcement_and_read_hidden_suite_plane_a_jail(tmp_path: Path) -> None:
    """Verify StagedWorkspaceToolbox enforces/relaxes all 3 workspace guardrails and keeps
    read_hidden_suite() strictly jailed to Plane A ground_truth_dir.
    """
    stage_dir = (tmp_path / "stage").resolve()
    repo_dir = (stage_dir / "repo").resolve()
    gt_dir = (stage_dir / "ground_truth").resolve()
    repo_dir.mkdir(parents=True)
    gt_dir.mkdir(parents=True)
    (repo_dir / "README.md").write_text("# Starter\n", encoding="utf-8")
    initialize_clean_baseline(repo_dir)

    outside_file = (tmp_path / "outside_host_secret.txt").resolve()
    outside_file.write_text("DO_NOT_READ_OUTSIDE_PLANE_A", encoding="utf-8")

    assessment = AssessmentConfig(
        title="Guardrail Toolbox Verification",
        role_track="sde",
        task_type="BUG_FIX",
        repo_source_type="EMPTY_PROJECT",
        repo_source_ref="empty",
    )

    # --- Part A: Strict Guardrails (default all True) ---
    strict_tb = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        assessment=assessment,
        allow_writes=True,
        guardrails=WorkspaceGuardrails(
            enforce_hidden_test_isolation=True,
            enforce_no_syntax_errors=True,
            enforce_natural_language_brief=True,
        ),
    )

    # 1. enforce_hidden_test_isolation blocks writing hidden tests into candidate repo
    hidden_block = strict_tb.write_file("tests/test_hidden_grader.py", "def test_x(): assert True\n")
    assert "error" in hidden_block
    assert not (repo_dir / "tests" / "test_hidden_grader.py").exists()
    assert any(s.action == "BLOCKED" for s in strict_tb.steps)

    # 2. enforce_no_syntax_errors rejects and reverts syntax errors
    syntax_fail = strict_tb.write_file("src/broken.py", "def broken_fn(:\n    return 1\n")
    assert "error" in syntax_fail
    assert not (repo_dir / "src" / "broken.py").exists()
    assert any(s.action == "SYNTAX_ERROR" for s in strict_tb.steps)

    # Valid write succeeds
    ok_write = strict_tb.write_file(
        "src/ledger.py",
        "class Ledger:\n    def __init__(self) -> None:\n        self._inflight = 0\n",
    )
    assert "error" not in ok_write

    # 3. enforce_natural_language_brief detects & sanitizes spoilers in save_assessment_scenario
    leaky_brief = (
        "## Checkout Failure\n\n"
        "Inspect `src/ledger.py` on line 42 (and #L88) inside `def calculate_total()` "
        "in `class Ledger` where `self._inflight` and `_cache_map` drift under load.\n"
        "Note: keep _emphasized product behavior_ intact."
    )
    save_res = strict_tb.save_assessment_scenario(
        ticket_title="Checkout totals drift under concurrent retries",
        symptoms=["Orders show inconsistent totals under retry traffic."],
        acceptance_criteria=["Concurrent retries produce idempotent totals."],
        root_cause_summary="Ledger state mutation lacks deduplication guard for retry requests.",
        affected_files=["src/ledger.py"],
        problem_statement_md=leaky_brief,
        hidden_test_filename="test_hidden_ledger.py",
        hidden_test_code="def test_hidden_idempotent():\n    assert True\n",
    )
    assert save_res["saved"] is True
    assert strict_tb.updated_problem_statement_md is not None
    sanitized = strict_tb.updated_problem_statement_md
    assert "src/ledger.py" not in sanitized
    assert "line 42" not in sanitized
    assert "#L88" not in sanitized
    assert "def calculate_total" not in sanitized
    assert "class Ledger" not in sanitized
    assert "self._inflight" not in sanitized
    assert "_cache_map" not in sanitized
    # Markdown italics preserved cleanly
    assert "_emphasized product behavior_" in sanitized
    assert any(s.action == "GUARDRAIL" and "Sanitized" in s.summary for s in strict_tb.steps)
    assert strict_tb.latest_dossier is not None
    assert "src/ledger.py" not in strict_tb.latest_dossier.candidate_problem_statement_md

    # 4. read_hidden_suite() lists & reads Plane A files and stays strictly jailed to ground_truth_dir
    listing = strict_tb.read_hidden_suite()
    assert "GroundTruthIncident.json" in listing["files"]
    assert "hidden_verification_suite/test_hidden_ledger.py" in listing["files"]
    assert "assessment_dossier.json" in listing["files"]

    # Reading by bare hidden test name resolves inside hidden_verification_suite/
    read_hidden = strict_tb.read_hidden_suite("test_hidden_ledger.py")
    assert "error" not in read_hidden
    assert "test_hidden_idempotent" in read_hidden["content"]

    # Traversal, absolute, and drive-qualified escapes MUST be blocked
    for bad_path in (
        "../repo/src/ledger.py",
        "../../outside_host_secret.txt",
        "/etc/passwd",
        "C:/Windows/win.ini",
        ".git/config",
    ):
        err = strict_tb.read_hidden_suite(bad_path)
        assert "error" in err, f"Expected error for escaped path {bad_path!r}"
        assert "DO_NOT_READ_OUTSIDE_PLANE_A" not in str(err)

    # Symlink escape inside ground_truth_dir (when OS permits symlink creation)
    symlink_probe = gt_dir / "escaped_link.txt"
    try:
        os.symlink(outside_file, symlink_probe)
    except OSError:
        symlink_probe = None  # Windows without Developer Mode / admin symlink privilege
    if symlink_probe is not None and symlink_probe.is_symlink():
        sym_err = strict_tb.read_hidden_suite("escaped_link.txt")
        assert "error" in sym_err
        assert "DO_NOT_READ_OUTSIDE_PLANE_A" not in str(sym_err)

    # --- Part B: Relaxed Guardrails (all False) ---
    relaxed_tb = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=gt_dir,
        assessment=assessment,
        allow_writes=True,
        guardrails=WorkspaceGuardrails(
            enforce_hidden_test_isolation=False,
            enforce_no_syntax_errors=False,
            enforce_natural_language_brief=False,
        ),
    )
    allowed_hidden = relaxed_tb.write_file("tests/test_hidden_relaxed.py", "def test_ok(): pass\n")
    assert "error" not in allowed_hidden
    assert (repo_dir / "tests" / "test_hidden_relaxed.py").is_file()

    allowed_syntax = relaxed_tb.write_file("src/intentional_broken.py", "def broken(:\n")
    assert "error" not in allowed_syntax
    assert (repo_dir / "src" / "intentional_broken.py").is_file()

    relaxed_tb.save_assessment_scenario(
        ticket_title="Relaxed brief check",
        symptoms=["Symptom observed in staging."],
        acceptance_criteria=["Passes verification."],
        root_cause_summary="Detailed technical root cause description for relaxed guardrail mode.",
        affected_files=["src/ledger.py"],
        problem_statement_md="Look at src/ledger.py line 42 directly.",
    )
    assert relaxed_tb.updated_problem_statement_md == "Look at src/ledger.py line 42 directly."


def test_cloud_run_persistence_parity_hydrates_after_disk_deletion(tmp_path: Path) -> None:
    """Verify LocalSqliteRepository persists & hydrates Organizer memory and history even after
    deleting local agent_memory.json and agent_history.json on disk.
    """
    # 1. Direct repository test: non-clobbering column upserts + cascade cleanup on delete
    db_path = tmp_path / "direct_parity.db"
    ctrl_root = tmp_path / "direct_ctrl"

    async def _exercise_repo() -> None:
        repo = LocalSqliteRepository(db_path=db_path, control_root=ctrl_root)
        await repo.initialize()
        await repo.save_organizer_memory("assess-x", {"rolling_summary": "v1", "compaction_count": 2})
        await repo.save_organizer_history("assess-x", [{"message_id": "1", "role": "user", "content": "hi"}])
        # Updating memory MUST NOT clobber history, and vice versa
        await repo.save_organizer_memory("assess-x", {"rolling_summary": "v2", "compaction_count": 3})
        mem = await repo.get_organizer_memory("assess-x")
        hist = await repo.get_organizer_history("assess-x")
        assert mem is not None and mem["rolling_summary"] == "v2"
        assert hist is not None and len(hist) == 1 and hist[0]["content"] == "hi"

        await repo.save_organizer_history(
            "assess-x",
            [
                {"message_id": "1", "role": "user", "content": "hi"},
                {"message_id": "2", "role": "assistant", "content": "hello"},
            ],
        )
        mem_still = await repo.get_organizer_memory("assess-x")
        assert mem_still is not None and mem_still["rolling_summary"] == "v2"

    asyncio.run(_exercise_repo())

    # 2. Full HTTP Cloud Run cold-instance simulation: delete disk JSONs, hydrate from SQLite
    settings = _make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        assessment = _create_empty_assessment(client, "Cloud Run Parity Assessment")
        aid = assessment["assessment_id"]
        assert client.post(f"/api/v1/organizer/assessments/{aid}/stage/init").status_code == 200

        put_res = client.put(
            f"/api/v1/organizer/assessments/{aid}/agent/memory",
            json={
                "rolling_summary": "Persisted across stateless Cloud Run restarts.",
                "architecture_notes": ["Single-package Python ledger service"],
                "open_issues": ["Add concurrency verification check"],
                "pinned_decisions": ["Strictly stdlib Python"],
                "guardrails": {
                    "enforce_no_syntax_errors": True,
                    "enforce_hidden_test_isolation": True,
                    "enforce_natural_language_brief": True,
                    "custom_rules": ["Never leak private grading rubric"],
                },
            },
        )
        assert put_res.status_code == 200

        chat_res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat",
            json={
                "mode": "agent",
                "message": "build a buggy billing script",
            },
        )
        assert chat_res.status_code == 200

        stage_dir = (settings.plane_a_root / "assessments" / aid).resolve()
        mem_file = workspace_memory_path(stage_dir)
        hist_file = history_file_path(stage_dir)
        assert mem_file.is_file()
        assert hist_file.is_file()

        # Simulate ephemeral container disk loss by deleting both local JSON files!
        mem_file.unlink()
        hist_file.unlink()
        assert not mem_file.exists()
        assert not hist_file.exists()

        # GET /agent/memory & GET /agent/history MUST transparently hydrate from SQLite
        hydrated_mem_res = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory")
        assert hydrated_mem_res.status_code == 200
        hydrated_mem = hydrated_mem_res.json()["memory"]
        assert hydrated_mem["rolling_summary"] == "Persisted across stateless Cloud Run restarts."
        assert hydrated_mem["architecture_notes"] == ["Single-package Python ledger service"]
        assert hydrated_mem["open_issues"] == ["Add concurrency verification check"]
        assert hydrated_mem["pinned_decisions"] == ["Strictly stdlib Python"]
        assert hydrated_mem["guardrails"]["custom_rules"] == ["Never leak private grading rubric"]
        assert "src/billing_ledger.py" in hydrated_mem["active_files_context"]

        hydrated_hist_res = client.get(f"/api/v1/organizer/assessments/{aid}/agent/history")
        assert hydrated_hist_res.status_code == 200
        hydrated_msgs = hydrated_hist_res.json()["messages"]
        assert len(hydrated_msgs) == 2
        assert hydrated_msgs[0]["content"] == "build a buggy billing script"
        assert hydrated_msgs[1]["scenario_updated"] is True

        # Local Plane A files were re-materialized cleanly after hydration
        assert mem_file.is_file()
        assert hist_file.is_file()
        assert load_workspace_memory(stage_dir).pinned_decisions == ["Strictly stdlib Python"]


def test_book_quality_assessment_dossier_and_memory_metrics_endpoints(tmp_path: Path) -> None:
    """Verify POST /agent/chat and GET /stage/preview return a book-quality spoiler-free
    AssessmentDossier with real +N/-M counts, and GET/PUT/DELETE /agent/memory return metrics.
    """
    settings = _make_settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        assessment = _create_empty_assessment(client, "Billing Ledger Dossier Quality")
        aid = assessment["assessment_id"]
        invite_code = assessment["invite_code"]
        assert client.post(f"/api/v1/organizer/assessments/{aid}/stage/init").status_code == 200

        # 1. GET/PUT/DELETE /agent/memory ALL return both `memory` and valid `metrics` (ContextMetrics)
        get_m = client.get(f"/api/v1/organizer/assessments/{aid}/agent/memory")
        assert get_m.status_code == 200
        assert "memory" in get_m.json() and "metrics" in get_m.json()
        m_initial = ContextMetrics.model_validate(get_m.json()["metrics"])
        assert m_initial.context_budget_tokens == 24000
        assert m_initial.estimated_context_tokens > 0

        put_m = client.put(
            f"/api/v1/organizer/assessments/{aid}/agent/memory",
            json={
                "architecture_notes": ["Checkout billing uses exact integer cents"],
                "open_issues": ["Verify duplicate promo normalization"],
                "pinned_decisions": ["Pure Python stdlib"],
            },
        )
        assert put_m.status_code == 200
        assert put_m.json()["memory"]["architecture_notes"] == ["Checkout billing uses exact integer cents"]
        assert put_m.json()["memory"]["open_issues"] == ["Verify duplicate promo normalization"]
        m_put = ContextMetrics.model_validate(put_m.json()["metrics"])
        assert m_put.estimated_context_tokens >= m_initial.estimated_context_tokens

        # 2. POST /agent/chat (deterministic blank builder) produces a book-quality AssessmentDossier
        chat_res = client.post(
            f"/api/v1/organizer/assessments/{aid}/agent/chat",
            json={
                "mode": "agent",
                "message": "Create a realistic Python billing service assessment with subtle bugs",
                "active_editor_file": "README.md",
            },
        )
        assert chat_res.status_code == 200
        chat_body = chat_res.json()
        assert chat_body["scenario_injected"] is True
        assert chat_body["dossier"] is not None
        assert chat_body["context_metrics"] is not None

        chat_metrics = ContextMetrics.model_validate(chat_body["context_metrics"])
        assert chat_metrics.recent_turns_in_window == 2
        assert chat_metrics.repo_files_count >= 3

        chat_dossier = AssessmentDossier.model_validate(chat_body["dossier"])
        _assert_book_quality_dossier(chat_dossier)

        # 3. GET /stage/preview also returns the same book-quality AssessmentDossier
        preview_res = client.get(f"/api/v1/organizer/assessments/{aid}/stage/preview")
        assert preview_res.status_code == 200
        preview_body = preview_res.json()
        assert preview_body["scenario_injected"] is True
        assert preview_body["dossier"] is not None
        preview_dossier = AssessmentDossier.model_validate(preview_body["dossier"])
        _assert_book_quality_dossier(preview_dossier)

        # 4. Plane A/B isolation: assessment_dossier.json lives strictly in Plane A, NEVER in Plane B
        gt_dir = (settings.plane_a_root / "assessments" / aid / "ground_truth").resolve()
        saved_dossier_file = dossier_path(gt_dir)
        assert saved_dossier_file.is_file()
        assert saved_dossier_file.is_relative_to(settings.plane_a_root.resolve())

        join_res = client.post(
            f"/api/v1/organizer/assessments/{invite_code}/join",
            json={"candidate_name": "Grace Hopper", "candidate_email": "grace@example.com"},
        )
        assert join_res.status_code == 201
        session_id = join_res.json()["session"]["session_id"]
        cand_repo = settings.workspace_repo_dir(session_id)
        assert not any(p.name == "assessment_dossier.json" for p in cand_repo.rglob("*"))
        assert not any("hidden_verification" in p.name for p in cand_repo.rglob("*"))

        # 5. DELETE /agent/memory returns reset=True, fresh memory, and valid metrics
        del_m = client.delete(f"/api/v1/organizer/assessments/{aid}/agent/memory")
        assert del_m.status_code == 200
        del_body = del_m.json()
        assert del_body["reset"] is True
        assert del_body["memory"]["architecture_notes"] == []
        assert del_body["memory"]["open_issues"] == []
        m_del = ContextMetrics.model_validate(del_body["metrics"])
        assert m_del.active_files_count == 0
        assert m_del.repo_files_count >= 3


def _assert_book_quality_dossier(dossier: AssessmentDossier) -> None:
    """Validate all publication-grade AssessmentDossier sections, zero spoilers, and real +N/-M stats."""
    assert len(dossier.executive_overview.strip()) >= 80
    assert len(dossier.what_was_built_or_injected.strip()) >= 80
    assert len(dossier.how_candidate_is_evaluated.strip()) >= 80
    assert len(dossier.reference_solution_walkthrough.strip()) >= 80

    # Candidate brief MUST be rich natural language with ZERO code spoilers
    brief = dossier.candidate_problem_statement_md
    assert len(brief.strip()) >= 150
    assert "### Context" in brief
    assert "### Reported Incident" in brief
    assert "### Expected Outcomes" in brief
    spoiler_warnings, _ = check_problem_brief_spoilers(
        brief,
        ["src/billing_ledger.py", "tests/test_billing_ledger.py"],
    )
    assert spoiler_warnings == [], f"Unexpected candidate brief spoilers: {spoiler_warnings}"
    assert "src/billing_ledger.py" not in brief
    assert "_applied_promos" not in brief
    assert "def calculate_total_cents" not in brief

    # Exactly 3 structured proficiency rubric tiers
    assert len(dossier.proficiency_rubric) == 3
    tier_levels = [tier.level.lower() for tier in dossier.proficiency_rubric]
    assert any("foundation" in lvl for lvl in tier_levels)
    assert any("proficient" in lvl for lvl in tier_levels)
    assert any("strong" in lvl or "senior" in lvl for lvl in tier_levels)
    for tier in dossier.proficiency_rubric:
        assert tier.score_range.strip() != ""
        assert len(tier.signals) >= 3

    # Plain-English hidden test coverage explanations
    assert len(dossier.hidden_tests_explained) >= 2
    assert all(len(item.strip()) >= 20 for item in dossier.hidden_tests_explained)

    # Real +N/-M line counts and plain-English purpose summaries per file
    by_path = {entry.path: entry for entry in dossier.modified_files_summary}
    assert "src/billing_ledger.py" in by_path
    assert "tests/test_billing_ledger.py" in by_path
    assert by_path["src/billing_ledger.py"].lines_added > 20
    assert by_path["src/billing_ledger.py"].lines_removed == 0
    assert by_path["src/billing_ledger.py"].change_type == "created"
    assert len(by_path["src/billing_ledger.py"].purpose_summary.strip()) >= 15
    assert by_path["tests/test_billing_ledger.py"].lines_added > 5
    assert len(by_path["tests/test_billing_ledger.py"].purpose_summary.strip()) >= 15
