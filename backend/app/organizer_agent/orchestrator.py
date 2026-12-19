"""Organizer Workspace Agent Orchestrator.

Routes Organizer requests cleanly between:
1. Chat & Plan Mode (read-only workspace inspection + normal Gemini Q&A & planning)
2. Coding Agent Mode (autonomous file creation, editing, bug injection, test runs & reporting)

Engine priority:
- Official Antigravity SDK (`google-antigravity`) when installed & configured
- Live Gemini Tool-Calling Agent (`google-genai`) when `GEMINI_API_KEY` / `GOOGLE_API_KEY` is set
- Smart deterministic offline builder/injector fallback when no API key is configured
"""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from typing import Any

from app.adk.adk_bridge import sync_google_api_key_env
from app.chaos.antigravity_harness import AntigravityChaosHarness
from app.chaos.antigravity_sdk import (
    is_antigravity_sdk_available,
    run_antigravity_agent,
)
from app.chaos.syntax_guard import verify_repository_parses_cleanly
from app.config import Settings
from app.ingestion.git_ops import (
    cleanup_ephemeral_build_artifacts,
    commit_checkpoint,
    get_commit_diff,
    has_uncommitted_changes,
    is_ephemeral_artifact_path,
)
from app.logging_utils import get_logger
from app.organizer_agent.history import append_agent_messages, load_agent_history
from app.organizer_agent.schemas import (
    AgentEngineKind,
    OrganizerAgentChatRequest,
    OrganizerAgentChatResponse,
    OrganizerAgentMessage,
)
from app.organizer_agent.tools import StagedWorkspaceToolbox
from app.schemas.assessment import AssessmentConfig
from app.schemas.common import new_uuid
from app.schemas.incident import GroundTruthIncident, IncidentTicket

logger = get_logger("organizer_agent.orchestrator", plane="PLANE_A")


def _has_genai() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


def _build_system_instruction(
    assessment: AssessmentConfig,
    *,
    mode: str,
    custom_agent_instructions: str = "",
    custom_agent_skill_md: str = "",
) -> str:
    base = [
        "You are the CodeFlight Workspace Agent assisting an engineering assessment Organizer.",
        f"Assessment Title: {assessment.title}",
        f"Role Track: {assessment.role_track.upper()} | Task Type: {assessment.task_type} | Difficulty: {assessment.difficulty}",
    ]
    if assessment.problem_statement_md.strip():
        base.append(
            f"Organizer's Problem Statement Draft:\n{assessment.problem_statement_md.strip()[:2000]}"
        )
    if assessment.assessment_guidelines_md.strip():
        base.append(
            f"Organizer's Assessment Guidelines:\n{assessment.assessment_guidelines_md.strip()[:1500]}"
        )
    if mode == "chat":
        base.extend(
            [
                "MODE: CHAT & PLAN (Read-Only).",
                "Answer the organizer's questions clearly, brainstorm scenarios, review repository architecture, or draft step-by-step plans.",
                "You may call read-only workspace tools (list_files, read_file, search_code) when inspecting code helps your answer.",
                "NEVER claim you edited files in Chat & Plan mode; if they want you to apply edits, tell them to switch to Coding Agent mode.",
            ]
        )
    else:
        base.extend(
            [
                "MODE: CODING AGENT (Full Workspace Build, Edit & Scenario Authoring).",
                "You can inspect files, create brand-new multi-file projects from scratch (in Python, TypeScript, C++, Go, etc.), edit existing code, inject realistic non-syntax production bugs, run verification tests, and save the Candidate Problem Statement + Private Answer Key + Hidden Verification Suite.",
                "CRITICAL RULES:",
                "1. Always inspect the workspace first using list_files() so you know what exists.",
                "2. Never leave syntax errors. Every source file must compile/parse cleanly.",
                "3. STRICT ISOLATION RULE: NEVER write hidden verification tests (e.g. test_hidden_*.py, hidden_verification*) or answer keys into the candidate workspace via write_file(). Pass hidden_test_code and hidden_test_filename ONLY to save_assessment_scenario() so they remain private outside the candidate workspace.",
                "4. NATURAL-LANGUAGE PROBLEM STATEMENT RULE: When calling save_assessment_scenario(), write `problem_statement_md`, `ticket_title`, `symptoms`, and `acceptance_criteria` in clear, realistic product/operations/engineering problem language describing customer/system impact, observed behavior, and expected outcomes — NEVER mention internal variable names, exact buggy line numbers, or code spoilers! Put code-level technical root causes strictly inside `root_cause_summary` (Organizer Answer Key).",
                "5. Honor any Problem Statement or Assessment Guidelines already provided by the organizer and refine/expand them cleanly.",
                "6. Finish with a concise, well-structured Markdown report to the organizer citing the exact workspace files created/modified, the scenario summary, test results, and what was saved privately as the Answer Key & Hidden Suite.",
            ]
        )
    if custom_agent_instructions.strip():
        base.append(f"Organizer Agent System Instructions:\n{custom_agent_instructions.strip()}")
    if custom_agent_skill_md.strip():
        base.append(f"Organizer Agent Skill Document:\n{custom_agent_skill_md.strip()}")
    return "\n\n".join(base)


def _format_history_context(history: list[OrganizerAgentMessage], limit: int = 8) -> str:
    if not history:
        return ""
    recent = history[-limit:]
    lines = ["Recent conversation context:"]
    for msg in recent:
        speaker = "Organizer" if msg.role == "user" else "Workspace Agent"
        snippet = msg.content.strip()[:600]
        lines.append(f"- {speaker} ({msg.mode}): {snippet}")
    return "\n".join(lines)


def _build_gemini_tools(toolbox: StagedWorkspaceToolbox, allow_writes: bool) -> list[Any]:
    """Return clean, strictly-typed Python tool callables for Gemini function calling."""

    def list_files(subdir: str = "") -> dict[str, Any]:
        """List relative file paths inside the staged assessment workspace."""
        return toolbox.list_files(subdir=subdir)

    def read_file(path: str) -> dict[str, Any]:
        """Read a UTF-8 text file from the staged workspace by relative path."""
        return toolbox.read_file(path=path)

    def search_code(query: str) -> dict[str, Any]:
        """Search for a case-insensitive substring across staged workspace files."""
        return toolbox.search_code(query=query)

    if not allow_writes:
        return [list_files, read_file, search_code]

    def write_file(path: str, content: str) -> dict[str, Any]:
        """Create or overwrite a file at relative path with full UTF-8 content."""
        return toolbox.write_file(path=path, content=content)

    def edit_file(path: str, old_text: str, new_text: str) -> dict[str, Any]:
        """Replace an exact snippet old_text with new_text inside an existing file."""
        return toolbox.edit_file(path=path, old_text=old_text, new_text=new_text)

    def delete_file(path: str) -> dict[str, Any]:
        """Delete a file at relative path from the staged workspace."""
        return toolbox.delete_file(path=path)

    def run_tests(command: str = "pytest -q") -> dict[str, Any]:
        """Run a pytest or python verification command inside the workspace."""
        return toolbox.run_tests(command=command)

    def save_assessment_scenario(
        ticket_title: str,
        symptoms: list[str],
        acceptance_criteria: list[str],
        root_cause_summary: str,
        affected_files: list[str],
        expected_diagnostic_steps: list[str],
        problem_statement_md: str = "",
        hidden_test_filename: str = "test_hidden_verification.py",
        hidden_test_code: str = "",
        severity: str = "SEV2",
    ) -> dict[str, Any]:
        """Commit edits and save Candidate Problem Statement, Ticket, Answer Key & Hidden Tests.

        Write problem_statement_md, ticket_title, symptoms, and acceptance_criteria in natural
        product/engineering problem language (no internal variable names or code spoilers).
        """
        return toolbox.save_assessment_scenario(
            ticket_title=ticket_title,
            symptoms=symptoms,
            acceptance_criteria=acceptance_criteria,
            root_cause_summary=root_cause_summary,
            affected_files=affected_files,
            problem_statement_md=problem_statement_md,
            expected_diagnostic_steps=expected_diagnostic_steps,
            hidden_test_filename=hidden_test_filename,
            hidden_test_code=hidden_test_code,
            severity=severity,
        )

    return [
        list_files,
        read_file,
        search_code,
        write_file,
        edit_file,
        delete_file,
        run_tests,
        save_assessment_scenario,
    ]


async def _run_gemini_tool_loop(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    user_prompt: str,
    toolbox: StagedWorkspaceToolbox,
    allow_writes: bool,
) -> str | None:
    """Invoke live Gemini with automatic multi-step function calling on StagedWorkspaceToolbox."""

    def _execute() -> str:
        from google import genai  # type: ignore[import-untyped]
        from google.genai import types  # type: ignore[import-untyped]

        client = genai.Client(api_key=api_key)
        tools = _build_gemini_tools(toolbox, allow_writes=allow_writes)
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=tools,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=False,
                maximum_remote_calls=12 if allow_writes else 4,
            ),
            temperature=0.3 if allow_writes else 0.5,
        )
        try:
            response = client.models.generate_content(
                model=model,
                contents=user_prompt,
                config=config,
            )
        except Exception as first_exc:
            if "NOT_FOUND" in str(first_exc) and model != "gemini-3.5-flash-lite":
                toolbox.record_thought(
                    f"Model '{model}' unavailable on this API key; retrying with gemini-3.5-flash-lite"
                )
                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=user_prompt,
                    config=config,
                )
            else:
                raise
        return (response.text or "").strip()

    try:
        text = await asyncio.to_thread(_execute)
        return text or None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Live Gemini Workspace Agent call failed (model=%s): %s", model, exc)
        toolbox.record_thought(
            "Live Gemini call failed; falling back to local execution",
            detail=str(exc),
        )
        return None


def _run_deterministic_blank_builder(
    toolbox: StagedWorkspaceToolbox,
    assessment: AssessmentConfig,
    user_message: str,
) -> str:
    """Deterministic fallback that creates a real, runnable buggy Python service + tests."""
    toolbox.record_thought(
        "Workspace is empty/minimal; scaffolding a runnable service with a realistic behavioral defect",
        detail=f"Organizer prompt: {user_message}",
    )

    service_code = '''"""Order billing & discount ledger service."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LineItem:
    sku: str
    unit_price_cents: int
    quantity: int


class BillingLedger:
    """Tracks applied promo codes and calculates order totals."""

    def __init__(self) -> None:
        self._applied_promos: set[str] = set()

    def calculate_total_cents(
        self,
        items: list[LineItem],
        *,
        discount_percent: int = 0,
        promo_code: str | None = None,
    ) -> int:
        if not items:
            return 0
        if discount_percent < 0 or discount_percent > 90:
            raise ValueError("discount_percent must be between 0 and 90")

        subtotal = 0
        for item in items:
            if item.unit_price_cents < 0 or item.quantity <= 0:
                raise ValueError("Invalid line item price or quantity")
            subtotal += item.unit_price_cents * item.quantity

        # Subtle Defect 1: promo_code deduplication is never enforced across repeated calls
        # and discount uses integer floor division on (100 - discount_percent) inconsistently.
        if promo_code:
            normalized = promo_code.strip().upper()
            if normalized in self._applied_promos:
                # Bug: should reject or skip duplicate promo code instead of re-applying discount
                pass
            self._applied_promos.add(normalized)

        # Subtle Defect 2: off-by-one boundary ignores discount when subtotal == 10000 cents
        if subtotal > 10000 and discount_percent > 0:
            discount = (subtotal * discount_percent) // 100
            return subtotal - discount
        return subtotal
'''

    test_code = '''"""Baseline sanity tests for BillingLedger."""

from __future__ import annotations

from src.billing_ledger import BillingLedger, LineItem


def test_basic_subtotal_without_discount() -> None:
    ledger = BillingLedger()
    items = [LineItem(sku="PRO-PLAN", unit_price_cents=2500, quantity=2)]
    assert ledger.calculate_total_cents(items) == 5000


def test_empty_cart_returns_zero() -> None:
    ledger = BillingLedger()
    assert ledger.calculate_total_cents([]) == 0
'''

    hidden_test_code = '''"""Hidden verification suite for BillingLedger defects."""

from __future__ import annotations

import pytest

from src.billing_ledger import BillingLedger, LineItem


def test_discount_applies_for_all_order_totals_including_boundary() -> None:
    ledger = BillingLedger()
    items = [LineItem(sku="SEAT-1", unit_price_cents=5000, quantity=2)]  # 10000 cents
    assert ledger.calculate_total_cents(items, discount_percent=20) == 8000

    small_items = [LineItem(sku="ADDON", unit_price_cents=2000, quantity=1)]
    assert ledger.calculate_total_cents(small_items, discount_percent=10) == 1800


def test_duplicate_promo_code_cannot_be_reused() -> None:
    ledger = BillingLedger()
    items = [LineItem(sku="PRO", unit_price_cents=12000, quantity=1)]
    first = ledger.calculate_total_cents(items, discount_percent=25, promo_code="WELCOME25")
    assert first == 9000
    with pytest.raises(ValueError):
        ledger.calculate_total_cents(items, discount_percent=25, promo_code="welcome25")
'''

    toolbox.write_file("src/__init__.py", "")
    toolbox.write_file("src/billing_ledger.py", service_code)
    toolbox.write_file("tests/test_billing_ledger.py", test_code)
    test_res = toolbox.run_tests("pytest -q")

    toolbox.save_assessment_scenario(
        ticket_title="Promo discounts silently skipped on orders <= $100 and duplicate codes accepted",
        symptoms=[
            "Customers applying valid promo codes to orders at or below $100.00 are charged full price.",
            "The same single-use promo code can be redeemed repeatedly on the same BillingLedger instance.",
            f"Organizer prompt context: {user_message[:220]}",
        ],
        acceptance_criteria=[
            "Percentage discounts apply accurately to all positive order totals (not only totals > $100).",
            "Re-using a promo code (case-insensitive) raises a ValueError instead of re-applying the discount.",
            "All existing and new unit tests pass cleanly with pytest.",
        ],
        root_cause_summary=(
            "BillingLedger.calculate_total_cents gated discounts behind `subtotal > 10000` "
            "(skipping orders <= $100) and passed through duplicate promo_code checks without raising."
        ),
        affected_files=["src/billing_ledger.py", "tests/test_billing_ledger.py"],
        expected_diagnostic_steps=[
            "Inspect src/billing_ledger.py and run pytest to confirm baseline sanity checks.",
            "Write targeted boundary tests for subtotal <= 10000 and repeated promo_code redemption.",
            "Remove the erroneous subtotal > 10000 gate and enforce case-insensitive duplicate promo rejection.",
        ],
        hidden_test_filename="test_hidden_billing_ledger.py",
        hidden_test_code=hidden_test_code,
        severity="SEV2",
    )

    return (
        "### Workspace Built & Scenario Ready\n\n"
        "I created a runnable Python service with **2 realistic, non-syntax production bugs** "
        "and configured the Candidate Brief, Answer Key, and Hidden Verification Suite:\n\n"
        "- **Created** `src/billing_ledger.py` — `BillingLedger` with a boundary discount bug (`subtotal > 10000`) "
        "and bypassed single-use `promo_code` deduplication.\n"
        "- **Created** `tests/test_billing_ledger.py` — Baseline passing sanity tests (`pytest` exit code: "
        f"`{test_res.get('exit_code', 0)}`).\n"
        "- **Saved Hidden Suite** — `test_hidden_billing_ledger.py` validating both fixes.\n\n"
        "> *Tip:* Configure `GEMINI_API_KEY` in `.env` to power fully custom Gemini multi-step code generation "
        "for any prompt or language."
    )


def _run_deterministic_existing_repo(
    toolbox: StagedWorkspaceToolbox,
    assessment: AssessmentConfig,
    settings: Settings,
    user_message: str,
) -> str:
    """Deterministic fallback when existing files are already staged."""
    listing = toolbox.list_files()
    files = listing.get("files", [])
    meaningful = [f for f in files if f not in ("README.md", ".gitignore")]
    if not meaningful:
        return _run_deterministic_blank_builder(toolbox, assessment, user_message)

    toolbox.record_thought(
        "Running track-aligned scenario & defect injection across staged repository",
        detail=f"Found {len(meaningful)} project file(s).",
    )
    harness = AntigravityChaosHarness(settings=settings)
    output = harness.analyze_and_inject(
        session_id=f"staged-{assessment.assessment_id}",
        role_track=assessment.role_track,
        repo_dir=toolbox.repo_dir,
        task_type=assessment.task_type,
        custom_instructions=user_message,
    )
    verify_repository_parses_cleanly(toolbox.repo_dir)
    commit_checkpoint(toolbox.repo_dir, message="incident-active")

    toolbox.ground_truth_dir.mkdir(parents=True, exist_ok=True)
    suite_dir = toolbox.ground_truth_dir / "hidden_verification_suite"
    suite_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, content in output.hidden_test_files.items():
        target = (suite_dir / rel_path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    ground_truth = output.ground_truth
    (toolbox.ground_truth_dir / "GroundTruthIncident.json").write_text(
        ground_truth.model_dump_json(indent=2),
        encoding="utf-8",
    )
    (toolbox.ground_truth_dir / "CandidateTicket.json").write_text(
        ground_truth.incident_ticket.model_dump_json(indent=2),
        encoding="utf-8",
    )

    toolbox.scenario_updated = True
    toolbox.latest_ground_truth = ground_truth
    toolbox.latest_ticket = ground_truth.incident_ticket
    affected = sorted({f for d in ground_truth.defects for f in d.affected_files})
    for path in affected:
        if path not in toolbox.files_changed:
            toolbox.files_changed.append(path)
    toolbox.record_thought(
        f"Injected scenario '{ground_truth.incident_ticket.title}'",
        detail=ground_truth.root_cause_summary,
    )
    affected_md = ", ".join(f"`{p}`" for p in affected) or "staged workspace"
    return (
        f"### Scenario Applied: {ground_truth.incident_ticket.title}\n\n"
        f"- **Affected Files:** {affected_md}\n"
        f"- **Root Cause (Organizer Answer Key):** {ground_truth.root_cause_summary}\n"
        f"- **Hidden Verification Checks:** {len(ground_truth.hidden_verification_commands)} command(s) ready.\n\n"
        "You can inspect the exact diff in the center editor or switch to **Scenario Summary** to review "
        "the Candidate Brief and Answer Key."
    )


async def run_organizer_workspace_agent(
    *,
    assessment: AssessmentConfig,
    assessment_stage_dir: Path,
    repo_dir: Path,
    ground_truth_dir: Path,
    payload: OrganizerAgentChatRequest,
    settings: Settings,
    custom_agent_instructions: str = "",
    custom_agent_skill_md: str = "",
    default_agent_model: str | None = None,
) -> OrganizerAgentChatResponse:
    """Execute one Organizer Chat/Plan or Coding Agent turn with full cited step logging."""
    allow_writes = payload.mode == "agent"
    resolved_model = (
        (payload.model or "").strip()
        or (default_agent_model or "").strip()
        or settings.adk_default_model
    )

    history = load_agent_history(assessment_stage_dir)
    toolbox = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=ground_truth_dir,
        assessment=assessment,
        allow_writes=allow_writes,
    )

    system_instruction = _build_system_instruction(
        assessment,
        mode=payload.mode,
        custom_agent_instructions=custom_agent_instructions,
        custom_agent_skill_md=custom_agent_skill_md,
    )
    history_ctx = _format_history_context(history)
    full_prompt = (
        f"{history_ctx}\n\nOrganizer Request:\n{payload.message.strip()}"
        if history_ctx
        else payload.message.strip()
    )

    api_key = sync_google_api_key_env(settings)
    engine: AgentEngineKind = "deterministic_fallback"
    reply_text: str | None = None

    # 1. Official Antigravity SDK path (when google-antigravity is installed)
    if is_antigravity_sdk_available(settings):
        ag_res = await run_antigravity_agent(
            system_instructions=system_instruction,
            prompt=full_prompt,
            enable_write_tools=allow_writes,
            settings=settings,
        )
        if ag_res and ag_res.response_text:
            engine = "antigravity_sdk"
            reply_text = ag_res.response_text
            for thought in ag_res.thoughts[:6]:
                toolbox.record_thought("Antigravity reasoning", detail=thought)
            for tc in ag_res.tool_calls[:12]:
                toolbox.record_thought(f"Antigravity tool call: {tc}")

    # 2. Live Gemini Multi-Step Tool-Calling Loop (google-genai)
    if reply_text is None and api_key and _has_genai():
        live_reply = await _run_gemini_tool_loop(
            api_key=api_key,
            model=resolved_model,
            system_instruction=system_instruction,
            user_prompt=full_prompt,
            toolbox=toolbox,
            allow_writes=allow_writes,
        )
        if live_reply:
            engine = "gemini_agent_loop"
            reply_text = live_reply

    # 3. Smart Offline Deterministic Fallback
    if reply_text is None:
        engine = "deterministic_fallback"
        if payload.mode == "chat":
            listing = toolbox.list_files()
            file_list = listing.get("files", [])
            preview = ", ".join(f"`{f}`" for f in file_list[:10]) or "empty workspace"
            reply_text = (
                f"### Workspace Planning Assistant (Offline Mode)\n\n"
                f"I inspected your staged workspace ({len(file_list)} file(s): {preview}).\n\n"
                f"**Your question:** {payload.message.strip()}\n\n"
                "- To have me **create files, build a project from scratch, or inject realistic bugs**, "
                "switch the mode toggle below to **Coding Agent**.\n"
                "- Configure `GEMINI_API_KEY` in `.env` (or Cloud Run Secret Manager) for live Gemini "
                "planning and multi-turn architecture Q&A."
            )
        else:
            reply_text = await asyncio.to_thread(
                _run_deterministic_existing_repo,
                toolbox,
                assessment,
                settings,
                payload.message.strip(),
            )

    # Ensure any files edited/created by the live Gemini agent are cleanly committed so diff works
    diff_text = ""
    if allow_writes and repo_dir.is_dir() and (repo_dir / ".git").is_dir():
        await asyncio.to_thread(cleanup_ephemeral_build_artifacts, repo_dir)
        if has_uncommitted_changes(repo_dir):
            await asyncio.to_thread(commit_checkpoint, repo_dir, "agent-workspace-update")
        diff_text, committed_files = await asyncio.to_thread(
            get_commit_diff, repo_dir, "HEAD~1", "HEAD"
        )
        for p in committed_files:
            if not is_ephemeral_artifact_path(p) and p not in toolbox.files_changed:
                toolbox.files_changed.append(p)
    toolbox.files_changed = [
        p for p in toolbox.files_changed if not is_ephemeral_artifact_path(p)
    ]

    # Load latest ticket / ground truth if present on disk
    ticket_dict: dict[str, Any] | None = (
        toolbox.latest_ticket.model_dump(mode="json") if toolbox.latest_ticket else None
    )
    gt_dict: dict[str, Any] | None = (
        toolbox.latest_ground_truth.model_dump(mode="json")
        if toolbox.latest_ground_truth
        else None
    )
    if gt_dict is None and (ground_truth_dir / "GroundTruthIncident.json").is_file():
        try:
            loaded_gt = GroundTruthIncident.model_validate_json(
                (ground_truth_dir / "GroundTruthIncident.json").read_text(encoding="utf-8")
            )
            gt_dict = loaded_gt.model_dump(mode="json")
            ticket_dict = loaded_gt.incident_ticket.model_dump(mode="json")
        except (OSError, ValueError):
            pass
    elif ticket_dict is None and (ground_truth_dir / "CandidateTicket.json").is_file():
        try:
            loaded_ticket = IncidentTicket.model_validate_json(
                (ground_truth_dir / "CandidateTicket.json").read_text(encoding="utf-8")
            )
            ticket_dict = loaded_ticket.model_dump(mode="json")
        except (OSError, ValueError):
            pass

    user_turn = OrganizerAgentMessage(
        message_id=new_uuid(),
        role="user",
        mode=payload.mode,
        content=payload.message.strip(),
    )
    assistant_turn = OrganizerAgentMessage(
        message_id=new_uuid(),
        role="assistant",
        mode=payload.mode,
        content=reply_text,
        engine=engine,
        model=resolved_model,
        steps=toolbox.steps,
        files_changed=toolbox.files_changed,
        scenario_updated=toolbox.scenario_updated,
    )
    await asyncio.to_thread(
        append_agent_messages,
        assessment_stage_dir,
        [user_turn, assistant_turn],
    )

    return OrganizerAgentChatResponse(
        reply_markdown=reply_text,
        mode=payload.mode,
        engine=engine,
        model=resolved_model,
        steps=toolbox.steps,
        files_changed=toolbox.files_changed,
        diff_text=diff_text,
        staged_ready=True,
        scenario_injected=bool(toolbox.scenario_updated or gt_dict is not None),
        ticket=ticket_dict,
        ground_truth=gt_dict,
        problem_statement_md=toolbox.updated_problem_statement_md,
        message=assistant_turn,
    )
