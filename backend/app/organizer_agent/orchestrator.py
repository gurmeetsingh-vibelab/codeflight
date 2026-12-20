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
import json
import threading
from collections.abc import Callable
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
from app.memory.context_builder import (
    build_organizer_turn_context,
    compute_workspace_context_metrics,
)
from app.memory.manager import (
    format_workspace_memory_for_prompt,
    load_workspace_memory,
    record_organizer_turn_memory,
)
from app.memory.schemas import WorkspaceMemoryState
from app.organizer_agent.cancellation import AgentRunCancelledError
from app.organizer_agent.dossier import (
    load_or_build_assessment_dossier,
    save_assessment_dossier,
)
from app.organizer_agent.history import append_agent_messages, load_agent_history
from app.organizer_agent.schemas import (
    AgentEngineKind,
    AgentStepCitation,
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


def classify_organizer_task_intent(message: str, explicit_task_mode: str = "auto") -> str:
    """Route organizer requests to the right engineering playbook (Antigravity-style orchestrator)."""
    if explicit_task_mode in {"build", "debug_fix", "inject_scenario", "review_refactor"}:
        return explicit_task_mode

    low = (message or "").lower()
    inject_signals = (
        "inject",
        "plant a bug",
        "introduce bug",
        "introduce a bug",
        "chaos",
        "break the",
        "sabotage",
        "hidden test",
        "hidden verification",
        "assessment scenario",
        "problem statement",
        "candidate brief",
        "dossier",
        "make it fail",
    )
    debug_signals = (
        "fix the bug",
        "find bug",
        "find the bug",
        "find bugs",
        "debug",
        "why is",
        "failing test",
        "repair",
        "resolve the error",
        "root cause",
        "patch the",
        "troubleshoot",
    )
    refactor_signals = (
        "refactor",
        "optimize",
        "audit",
        "security review",
        "add tests",
        "write tests",
        "unit tests",
        "document",
        "clean up",
    )
    build_signals = (
        "build",
        "create a",
        "create an",
        "scaffold",
        "implement",
        "add feature",
        "new project",
        "from scratch",
        "write a",
        "make a",
    )

    if any(tok in low for tok in inject_signals):
        return "inject_scenario"
    if any(tok in low for tok in debug_signals):
        return "debug_fix"
    if any(tok in low for tok in refactor_signals):
        return "review_refactor"
    if any(tok in low for tok in build_signals):
        return "build"
    return "general"


def _build_system_instruction(
    assessment: AssessmentConfig,
    *,
    mode: str,
    task_intent: str = "general",
    custom_agent_instructions: str = "",
    custom_agent_skill_md: str = "",
    memory_state: WorkspaceMemoryState | None = None,
    live_workspace_snapshot: str = "",
) -> str:
    base = [
        "You are the CodeFlight Autonomous Coding Agent — an Antigravity-class full-stack software engineering assistant operating inside the Organizer's staged workspace.",
        f"Workspace Context — Assessment Title: {assessment.title} | Role Track: {assessment.role_track.upper()} | Default Task Type: {assessment.task_type} | Difficulty: {assessment.difficulty}",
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
                "Answer any engineering question clearly, inspect files, brainstorm scenarios, review architecture, debug conceptually, or draft concrete implementation plans.",
                "You may call read-only tools (`list_files`, `read_file`, `search_code`, and `read_hidden_suite` to inspect currently staged Plane A answer keys, dossiers, or hidden verification tests) whenever inspecting code or staged artifacts helps your answer.",
                "NEVER claim you edited files in Chat & Plan mode; if the organizer asks to modify code, suggest switching to Coding Agent mode.",
                "WRITING STYLE: Write crisp, editorial-quality Markdown with clear headings and scannable bullets.",
            ]
        )
    else:
        intent_guidance = {
            "build": (
                "ORCHESTRATOR FOCUS: BUILD / FEATURE ENGINEERING.\n"
                "- Build clean, working, production-grade code and automated tests from scratch or extend the existing repo as requested.\n"
                "- Do NOT inject bugs or sabotage working code unless the organizer explicitly asks you to inject defects.\n"
                "- Run tests via `run_tests` and verify everything passes cleanly before finishing."
            ),
            "debug_fix": (
                "ORCHESTRATOR FOCUS: DEBUGGING & ROOT-CAUSE FIX.\n"
                "- Inspect the repository, reproduce the issue with `run_tests`, diagnose the true root cause, apply a minimal clean fix with `edit_file`/`write_file`, and re-run tests to prove all checks pass.\n"
                "- Do NOT inject new defects when asked to find or fix bugs."
            ),
            "review_refactor": (
                "ORCHESTRATOR FOCUS: REFACTORING, TESTING & AUDIT.\n"
                "- Improve code quality, modularity, security, performance, or test coverage while preserving behavior.\n"
                "- Verify zero regressions by running tests after your edits."
            ),
            "inject_scenario": (
                "ORCHESTRATOR FOCUS: ASSESSMENT SCENARIO AUTHORING & DEFECT INJECTION.\n"
                "- Build/inspect the workspace, inject realistic non-syntax production defects (code must still compile/parse cleanly), verify the failure mode with `run_tests`, and call `save_assessment_scenario()` to persist the natural-language Candidate Problem Statement (zero code/file-path spoilers!), Book-Quality Assessment Dossier (`executive_overview`, `what_was_built_or_injected`, `how_candidate_is_evaluated`, 3-tier `proficiency_rubric_json`, `reference_solution_walkthrough`, `hidden_tests_explained`, `file_summaries`), Private Answer Key, and isolated Plane A Hidden Verification Suite."
            ),
            "general": (
                "ORCHESTRATOR FOCUS: UNIVERSAL AUTONOMOUS CODING ENGINEER (ANTIGRAVITY-STYLE).\n"
                "- You are NOT limited to a single preset role or task. Fulfill ANY engineering request the organizer gives you: build full projects from scratch, add features, find and fix bugs, refactor, write tests, audit security/performance, OR inject production bugs & save an assessment scenario/dossier when asked.\n"
                "- Only call `save_assessment_scenario()` when the organizer asks to inject bugs, prepare/save an assessment scenario, author a candidate problem statement/brief, or add hidden verification tests."
            ),
        }.get(task_intent, "")
        base.extend(
            [
                "MODE: CODING AGENT (Universal Autonomous Software Engineer — Full Build, Debug, Refactor & Scenario Authoring).",
                intent_guidance,
                "AVAILABLE CAPABILITIES: Inspect files (`list_files`, `read_file`, `search_code`, `get_workspace_diff`), inspect private Plane A staged artifacts (`read_hidden_suite`), create/edit/delete files (`write_file`, `edit_file`, `delete_file`) in any language (Python, TypeScript/JS, Go, C/C++, Java, SQL, Docker/K8s, etc.), run verification commands (`run_tests`), and save assessment scenarios (`save_assessment_scenario`).",
                "CRITICAL RULES:",
                "1. Always inspect existing files first (or review the Live Workspace Snapshot below) before editing.",
                "2. Never leave syntax errors. Every source file must compile/parse cleanly.",
                "3. TOOL USAGE RULE FOR `run_tests`: Pass ONE clean command per call (e.g. `pytest -q`, `python -m unittest`, `npm test`, `go test ./...`). NEVER use shell chaining operators (`&&`, `;`, `|`, backticks, `$()`). Call `run_tests` separately for each command.",
                "4. STRICT ISOLATION RULE: NEVER write hidden verification tests (e.g. `test_hidden_*.py`, `hidden_verification*`) or answer keys into the candidate workspace via `write_file()`. Pass `hidden_test_code` and `hidden_test_filename` ONLY to `save_assessment_scenario()` so they stay isolated in Plane A.",
                "5. WHEN CALLING `save_assessment_scenario()`: Write `problem_statement_md`, `ticket_title`, `symptoms`, and `acceptance_criteria` in natural product/operations/engineering language with ZERO internal file paths, variable names, or code spoilers. Put technical root causes and solutions strictly in `root_cause_summary` and `reference_solution_walkthrough`, and populate all Book-Quality Dossier fields richly.",
                "6. Honor any Problem Statement, Assessment Guidelines, Pinned Decisions, and Workspace Guardrails configured by the organizer.",
                "7. Finish with a crisp, scannable Markdown summary citing exact files created/modified and verification results.",
            ]
        )
    if live_workspace_snapshot.strip():
        base.append(f"Live Workspace & Staged Scenario Snapshot:\n{live_workspace_snapshot.strip()}")
    if memory_state is not None:
        memory_block = format_workspace_memory_for_prompt(memory_state)
        if memory_block.strip():
            base.append(f"Workspace Memory & Guardrails:\n{memory_block}")
    if custom_agent_instructions.strip():
        base.append(f"Organizer Agent System Instructions:\n{custom_agent_instructions.strip()}")
    if custom_agent_skill_md.strip():
        base.append(f"Organizer Agent Skill Document:\n{custom_agent_skill_md.strip()}")
    return "\n\n".join(base)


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

    def read_hidden_suite(filename: str = "") -> dict[str, Any]:
        """Organizer-only Plane A tool: list staged hidden tests/answer keys or read one file."""
        return toolbox.read_hidden_suite(filename=filename)

    if not allow_writes:
        return [list_files, read_file, search_code, read_hidden_suite]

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
        """Run ONE single verification command (e.g. 'pytest -q', 'python -m unittest', 'npm test', 'go test ./...').

        NEVER chain commands with '&&', ';', '|', backticks, or '$()'. Call run_tests separately for each command.
        """
        return toolbox.run_tests(command=command)

    def get_workspace_diff() -> dict[str, Any]:
        """Inspect the current git diff of modified files inside the staged workspace."""
        if not (toolbox.repo_dir / ".git").is_dir():
            return {"diff": "", "files_changed": []}
        diff_txt, changed = get_commit_diff(toolbox.repo_dir, "HEAD", None)
        return {"diff": diff_txt[:8000], "files_changed": changed}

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
        hidden_test_command: str = "",
        severity: str = "SEV2",
        executive_overview: str = "",
        what_was_built_or_injected: str = "",
        how_candidate_is_evaluated: str = "",
        proficiency_rubric_json: str = "",
        reference_solution_walkthrough: str = "",
        hidden_tests_explained: list[str] | None = None,
        file_summaries: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Commit edits and save Candidate Problem Brief, Book-Quality Dossier, Answer Key & Hidden Tests.

        Write problem_statement_md, ticket_title, symptoms, and acceptance_criteria in natural
        product/engineering problem language (no internal file paths, variable names, or code spoilers).
        Author rich, textbook-quality prose for executive_overview, what_was_built_or_injected,
        how_candidate_is_evaluated, proficiency_rubric_json, reference_solution_walkthrough,
        hidden_tests_explained, and file_summaries.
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
            hidden_test_command=hidden_test_command,
            severity=severity,
            executive_overview=executive_overview,
            what_was_built_or_injected=what_was_built_or_injected,
            how_candidate_is_evaluated=how_candidate_is_evaluated,
            proficiency_rubric_json=proficiency_rubric_json,
            reference_solution_walkthrough=reference_solution_walkthrough,
            hidden_tests_explained=hidden_tests_explained,
            file_summaries=file_summaries,
        )

    return [
        list_files,
        read_file,
        search_code,
        read_hidden_suite,
        write_file,
        edit_file,
        delete_file,
        run_tests,
        get_workspace_diff,
        save_assessment_scenario,
    ]


def _extract_stream_chunk_text(chunk: Any) -> str | None:
    """Safely extract text from a Gemini stream chunk without failing on tool-call-only chunks."""
    candidates = getattr(chunk, "candidates", None)
    if isinstance(candidates, (list, tuple)) and candidates:
        first = candidates[0]
        content = getattr(first, "content", None)
        parts = getattr(content, "parts", None)
        if isinstance(parts, (list, tuple)):
            pieces: list[str] = []
            for part in parts:
                if getattr(part, "thought", False) is True:
                    continue
                part_text = getattr(part, "text", None)
                if isinstance(part_text, str) and part_text:
                    pieces.append(part_text)
            return "".join(pieces) if pieces else None
    try:
        piece = getattr(chunk, "text", None)
    except (ValueError, AttributeError):
        return None
    return piece if isinstance(piece, str) and piece else None


async def _run_gemini_tool_loop(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    history_contents: list[dict[str, str]],
    current_user_message: str,
    toolbox: StagedWorkspaceToolbox,
    allow_writes: bool,
    on_text_delta: Callable[[str], None] | None = None,
) -> str | None:
    """Invoke live Gemini via Chats.create + send_message_stream with AFC & live text deltas."""

    def _execute() -> str:
        from google.genai import types  # type: ignore[import-untyped]

        from app.adk.genai_client import run_with_resilient_genai

        tools = _build_gemini_tools(toolbox, allow_writes=allow_writes)

        def _make_config() -> Any:
            return types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=tools,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=False,
                    maximum_remote_calls=28 if allow_writes else 8,
                ),
                temperature=0.3 if allow_writes else 0.5,
            )

        prior_history: list[Any] = []
        for turn in history_contents:
            text_val = str(turn.get("text") or "").strip()
            if not text_val:
                continue
            role_val = "model" if turn.get("role") == "model" else "user"
            prior_history.append(
                types.Content(
                    role=role_val,
                    parts=[types.Part.from_text(text=text_val)],
                )
            )
        latest_user_text = current_user_message.strip()

        def _stream_with_client(client: Any, target_model: str) -> str:
            toolbox.check_cancelled()
            chat = client.chats.create(
                model=target_model,
                config=_make_config(),
                history=prior_history,
            )
            stream = chat.send_message_stream(latest_user_text)
            chunks: list[str] = []
            for chunk in stream:
                toolbox.check_cancelled()
                piece = _extract_stream_chunk_text(chunk)
                if piece:
                    chunks.append(piece)
                    if on_text_delta is not None:
                        try:
                            on_text_delta(piece)
                        except Exception as cb_exc:  # noqa: BLE001
                            logger.debug("on_text_delta callback failed: %s", cb_exc)
            return "".join(chunks).strip()

        preferred_fallback = (
            ("gemini-4-neon", "gemini-3.8-flash", "gemini-3.5-flash")
            if allow_writes
            else ("gemini-3.5-flash-lite", "gemini-3.5-flash")
        )
        text, _used_model, _used_vertex = run_with_resilient_genai(
            api_key=api_key,
            requested_model=model,
            call_fn=_stream_with_client,
            extra_fallbacks=preferred_fallback,
            on_model_fallback=lambda bad_m, next_m: toolbox.record_thought(
                f"Model '{bad_m}' unavailable or overloaded; retrying with {next_m}"
            ),
        )
        return text

    try:
        text = await asyncio.to_thread(_execute)
        return text or None
    except AgentRunCancelledError:
        raise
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
    toolbox.check_cancelled()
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

    candidate_brief_md = (
        "## Promotional Discounts Skipped on Orders Up to $100 and Single-Use Codes Replayed\n\n"
        "### Context & System Overview\n"
        "You are supporting the checkout pricing component of an order billing service responsible "
        "for computing order totals in integer cents, applying promotional percentage discounts, "
        "and enforcing single-use voucher rules across checkout transactions.\n\n"
        "### Reported Incident & Business Impact\n"
        "- **Missing Discounts on Standard Orders:** Customers applying valid promotional discounts "
        "to carts totaling $100.00 or less are silently charged full retail price, generating "
        "support escalations and billing adjustments.\n"
        "- **Repeated Redemption of Single-Use Promotions:** Finance audits uncovered that the same "
        "single-use promotional voucher can be redeemed multiple times within the same ledger "
        "session, including when submitted in mixed letter casing.\n\n"
        "### Expected Outcomes & Acceptance Criteria\n"
        "- Valid percentage discounts must be applied accurately to every positive order total, "
        "including orders at or below $100.00.\n"
        "- Attempting to redeem a previously applied promotional voucher again (regardless of "
        "leading/trailing whitespace or letter casing) must be rejected with a validation error "
        "rather than re-applying the discount.\n"
        "- Existing baseline sanity tests must continue passing, supplemented by regression tests "
        "covering boundary totals and duplicate voucher attempts.\n\n"
        "### Constraints\n"
        "- Keep all monetary calculations in exact integer cents without floating-point rounding drift.\n"
        "- Preserve the existing public service interface and error semantics for invalid inputs."
    )

    rubric_payload = json.dumps(
        [
            {
                "level": "Foundation",
                "score_range": "0–54",
                "signals": [
                    "Edits pricing logic speculatively without first writing failing boundary tests for $100.00 and sub-$100.00 orders.",
                    "Fixes only one of the two defects (for example, removing the minimum threshold while leaving voucher replay unresolved).",
                    "Compares voucher codes case-sensitively or forgets to normalize surrounding whitespace.",
                    "Fails hidden verification checks or breaks baseline empty-cart / invalid-discount validation.",
                ],
            },
            {
                "level": "Proficient",
                "score_range": "55–79",
                "signals": [
                    "Reproduces both defects with focused unit tests before editing the production billing service.",
                    "Removes the erroneous threshold gate so discounts apply consistently to all positive totals.",
                    "Enforces single-use voucher rejection with normalized casing while preserving baseline tests.",
                    "Passes all hidden verification tests with clean, readable code changes.",
                ],
            },
            {
                "level": "Strong / Senior",
                "score_range": "80–100",
                "signals": [
                    "Demonstrates disciplined scientific debugging: inspects baseline coverage gaps, isolates both invariants immediately, and verifies edge cases systematically.",
                    "Ensures duplicate voucher checks fail cleanly before mutating ledger state and preserves integer-cent precision across boundary totals ($0.01, $100.00, $100.01).",
                    "Adds thorough regression tests covering case/whitespace normalization, zero-discount paths, and repeated redemptions.",
                    "Passes 100% of hidden verification checks with a surgical, zero-regression patch.",
                ],
            },
        ]
    )

    toolbox.save_assessment_scenario(
        ticket_title="Promo discounts silently skipped on orders <= $100 and duplicate codes accepted",
        symptoms=[
            "Customers applying valid promotional discounts to orders at or below $100.00 are charged full price.",
            "The same single-use promotional voucher can be redeemed repeatedly within the same billing session.",
        ],
        acceptance_criteria=[
            "Percentage discounts apply accurately to all positive order totals, including orders at or below $100.00.",
            "Re-using a promotional code (case-insensitive, ignoring whitespace) raises a validation error instead of re-applying the discount.",
            "All existing baseline checks and new regression unit tests pass cleanly.",
        ],
        root_cause_summary=(
            "BillingLedger.calculate_total_cents gated discounts behind `subtotal > 10000` "
            "(silently skipping orders <= $100.00) and ignored duplicate entries in "
            "`self._applied_promos` with a no-op `pass` instead of raising `ValueError`."
        ),
        affected_files=["src/billing_ledger.py", "tests/test_billing_ledger.py"],
        problem_statement_md=candidate_brief_md,
        expected_diagnostic_steps=[
            "Inspect src/billing_ledger.py and run pytest to confirm the baseline sanity suite passes.",
            "Write targeted boundary tests for subtotals at/below 10000 cents and repeated mixed-case promo redemption.",
            "Remove the erroneous `subtotal > 10000` gate and raise `ValueError` when a normalized promo code was already applied.",
        ],
        hidden_test_filename="test_hidden_billing_ledger.py",
        hidden_test_code=hidden_test_code,
        severity="SEV2",
        executive_overview=(
            f"**{assessment.title}** evaluates a candidate's ability to diagnose subtle business-logic "
            "and state-management defects inside a clean, compiling Python billing ledger service. "
            "Because the baseline test suite passes out of the box, candidates cannot rely on compiler "
            "errors or failing starter tests — they must read the code critically, identify missing "
            "boundary coverage, and validate invariants around monetary totals and voucher idempotency."
        ),
        what_was_built_or_injected=(
            "A self-contained Python order billing and promotional discount service was created in "
            "`src/billing_ledger.py` alongside a passing baseline sanity suite in "
            "`tests/test_billing_ledger.py`. Two realistic, non-syntax runtime faults were engineered:\n\n"
            "1. **Silent Threshold Off-by-One Defect:** Discount calculation is gated behind "
            "`subtotal > 10000`, silently charging full price on every order at or below $100.00 "
            "even when a valid discount percentage is supplied.\n"
            "2. **Bypassed Single-Use Voucher Deduplication:** The ledger normalizes and tracks "
            "redeemed promotional codes in `self._applied_promos`, yet when a duplicate code is "
            "detected it executes a no-op `pass`, permitting unlimited repeat redemptions.\n\n"
            "Every file compiles and imports cleanly, ensuring candidates are assessed on genuine "
            "runtime comprehension and verification rigor rather than syntax repair."
        ),
        how_candidate_is_evaluated=(
            "Candidates are assessed holistically across four dimensions:\n\n"
            "1. **Diagnostic Discipline** — Whether the candidate inspects the billing logic, spots "
            "the baseline test blind spots, and reproduces both runtime defects before modifying code.\n"
            "2. **Patch Quality & Precision** — Whether the fix cleanly removes the faulty subtotal "
            "threshold and rejects duplicate normalized promo codes without disturbing input validation "
            "or integer-cent arithmetic.\n"
            "3. **Hidden Verification Suite** — Independent Plane A tests confirm exact $100.00 "
            "boundary discounts, sub-$100.00 orders, and case-insensitive duplicate promo rejection.\n"
            "4. **AI Collaboration & Verification** — Evaluates whether any AI assistance is guided "
            "by clear hypotheses and independently verified via tests."
        ),
        proficiency_rubric_json=rubric_payload,
        reference_solution_walkthrough=(
            "### Root-Cause Walkthrough\n"
            "Inside `src/billing_ledger.py`, `BillingLedger.calculate_total_cents()` computes the "
            "integer-cent `subtotal` accurately, then hits two distinct logic flaws:\n"
            "- When `promo_code` is provided, it normalizes via `promo_code.strip().upper()` and "
            "checks `if normalized in self._applied_promos:`, but executes `pass` instead of "
            "raising `ValueError(f'Promo code already redeemed: {normalized}')`.\n"
            "- When applying `discount_percent`, the condition `if subtotal > 10000 and discount_percent > 0:` "
            "incorrectly excludes all orders `<= $100.00`.\n\n"
            "### Canonical Fix Strategy\n"
            "1. Raise `ValueError` immediately when `normalized in self._applied_promos` (before "
            "recording or applying any discount).\n"
            "2. Replace `if subtotal > 10000 and discount_percent > 0:` with `if discount_percent > 0:` "
            "so every positive subtotal receives the expected integer-cent discount.\n\n"
            "### Edge Cases & Naive-Fix Pitfalls\n"
            "- **Case & Whitespace Replay:** Storing raw `promo_code` without `.strip().upper()` "
            "fails when a customer submits `'welcome25'` after `'WELCOME25'`.\n"
            "- **Boundary-Only Patch:** Changing `>` to `>= 10000` still breaks orders below $100.00 "
            "(for example, a $20.00 add-on order).\n"
            "- **Blank Promo Strings:** Ensure empty/whitespace-only promo codes do not poison "
            "`self._applied_promos`."
        ),
        hidden_tests_explained=[
            "Verifies that percentage discounts apply accurately on both the exact $100.00 boundary (10,000 cents) and smaller orders (e.g., $20.00).",
            "Verifies that redeeming the same single-use promo code a second time with different letter casing ('WELCOME25' then 'welcome25') raises a ValueError.",
        ],
        file_summaries={
            "src/__init__.py": "Marks the `src` directory as a Python package for clean imports.",
            "src/billing_ledger.py": "Core order billing and promotional discount ledger containing the two engineered runtime defects (threshold gating and duplicate promo bypass).",
            "tests/test_billing_ledger.py": "Passing baseline sanity tests covering empty-cart handling and standard non-discounted subtotals.",
        },
    )

    return (
        "### Workspace Built & Assessment Guide Ready\n\n"
        "I created a runnable Python billing service with **2 realistic, non-syntax production defects** "
        "and authored the complete **Assessment Guide** (Candidate Problem Brief, Grading Rubric, "
        "Reference Solution Walkthrough, and Private Hidden Verification Suite):\n\n"
        "- **Created** `src/billing_ledger.py` — Order billing ledger with an off-by-one `$100.00` "
        "discount threshold defect and bypassed single-use promo deduplication.\n"
        "- **Created** `tests/test_billing_ledger.py` — Baseline passing sanity tests (`pytest` exit code: "
        f"`{test_res.get('exit_code', 0)}`).\n"
        "- **Saved Private Suite & Guide** — `test_hidden_billing_ledger.py` and `assessment_dossier.json` "
        "isolated in Plane A.\n\n"
        "Open the **Guide** tab on the right to review the spoiler-free Candidate Brief, Rubric, and "
        "Reference Solution.\n\n"
        "> *Tip:* Configure `GEMINI_API_KEY` in `.env` to power live multi-turn Gemini authoring for "
        "custom projects in any language."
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

    toolbox.check_cancelled()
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
    toolbox.check_cancelled()
    verify_repository_parses_cleanly(toolbox.repo_dir)
    commit_checkpoint(toolbox.repo_dir, message="incident-active")

    toolbox.ground_truth_dir.mkdir(parents=True, exist_ok=True)
    suite_dir = toolbox.ground_truth_dir / "hidden_verification_suite"
    suite_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, content in output.hidden_suite_files.items():
        target = (suite_dir / rel_path).resolve()
        if not target.is_relative_to(suite_dir.resolve()):
            continue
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

    existing_diff, existing_diff_files = get_commit_diff(toolbox.repo_dir, "HEAD~1", "HEAD")
    synthesized_dossier = load_or_build_assessment_dossier(
        assessment,
        toolbox.repo_dir,
        toolbox.ground_truth_dir,
        incident_diff=existing_diff,
        files_changed=list(dict.fromkeys([*existing_diff_files, *toolbox.files_changed])),
    )
    if synthesized_dossier is not None:
        toolbox.latest_dossier = save_assessment_dossier(
            toolbox.ground_truth_dir,
            synthesized_dossier,
        )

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


async def _await_with_cancel(
    coro: Any,
    cancel_event: threading.Event | None,
    toolbox: StagedWorkspaceToolbox,
) -> Any:
    """Await a coroutine while polling cancel_event so mid-flight stops respond quickly."""
    if cancel_event is None:
        return await coro
    toolbox.check_cancelled()
    task = asyncio.create_task(coro)
    try:
        while not task.done():
            if cancel_event.is_set():
                task.cancel()
                task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
                toolbox.check_cancelled()
            done, _ = await asyncio.wait({task}, timeout=0.1)
            if done:
                break
        return task.result()
    except asyncio.CancelledError:
        task.cancel()
        task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
        raise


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
    cancel_event: threading.Event | None = None,
    on_step: Callable[[AgentStepCitation], None] | None = None,
    on_text_delta: Callable[[str], None] | None = None,
) -> OrganizerAgentChatResponse:
    """Execute one Organizer Chat/Plan or Coding Agent turn with full cited step logging."""
    allow_writes = payload.mode == "agent"
    # Multi-tier cost/quality optimization:
    # - Coding Agent uses heavy coding model (chaos_agent config, default gemini-3.8-flash)
    # - Chat & Plan uses lightweight fast model (gemini-3.5-flash-lite) unless explicitly overridden
    if (payload.model or "").strip():
        resolved_model = (payload.model or "").strip()
    elif allow_writes:
        resolved_model = (default_agent_model or "").strip() or "gemini-3.8-flash"
    else:
        resolved_model = "gemini-3.5-flash-lite"

    history = await asyncio.to_thread(load_agent_history, assessment_stage_dir)
    memory_state = await asyncio.to_thread(load_workspace_memory, assessment_stage_dir)
    toolbox = StagedWorkspaceToolbox(
        repo_dir=repo_dir,
        ground_truth_dir=ground_truth_dir,
        assessment=assessment,
        allow_writes=allow_writes,
        cancel_event=cancel_event,
        guardrails=memory_state.guardrails,
        on_step=on_step,
    )

    assembled_ctx = await asyncio.to_thread(
        build_organizer_turn_context,
        assessment,
        assessment_stage_dir,
        repo_dir,
        ground_truth_dir,
        history,
        memory_state,
        active_editor_file=payload.active_editor_file,
    )

    task_intent = classify_organizer_task_intent(
        payload.message, explicit_task_mode=getattr(payload, "task_mode", "auto")
    )
    system_instruction = _build_system_instruction(
        assessment,
        mode=payload.mode,
        task_intent=task_intent,
        custom_agent_instructions=custom_agent_instructions,
        custom_agent_skill_md=custom_agent_skill_md,
        memory_state=memory_state,
        live_workspace_snapshot=assembled_ctx.live_workspace_snapshot,
    )
    current_message = payload.message.strip()
    full_prompt = (
        f"{assembled_ctx.flat_history_fallback}\n\nOrganizer Request:\n{current_message}"
        if assembled_ctx.flat_history_fallback.strip()
        else current_message
    )

    api_key = sync_google_api_key_env(settings)
    engine: AgentEngineKind = "deterministic_fallback"
    reply_text: str | None = None
    cancelled = False
    streamed_any_delta = False

    def _emit_delta(piece: str) -> None:
        nonlocal streamed_any_delta
        if not piece:
            return
        streamed_any_delta = True
        if on_text_delta is not None:
            try:
                on_text_delta(piece)
            except Exception as cb_exc:  # noqa: BLE001
                logger.debug("on_text_delta callback failed: %s", cb_exc)

    try:
        toolbox.check_cancelled()

        # 1. Official Antigravity SDK path (when google-antigravity is installed)
        if is_antigravity_sdk_available(settings):
            ag_res = await _await_with_cancel(
                run_antigravity_agent(
                    system_instructions=system_instruction,
                    prompt=full_prompt,
                    enable_write_tools=allow_writes,
                    settings=settings,
                ),
                cancel_event,
                toolbox,
            )
            if ag_res and ag_res.response_text:
                engine = "antigravity_sdk"
                reply_text = ag_res.response_text
                for thought in ag_res.thoughts[:6]:
                    toolbox.record_thought("Antigravity reasoning", detail=thought)
                for tc in ag_res.tool_calls[:12]:
                    toolbox.record_thought(f"Antigravity tool call: {tc}")

        # 2. Live Gemini Multi-Step Tool-Calling Loop (google-genai) with Chats.send_message_stream
        if reply_text is None and api_key and _has_genai():
            toolbox.check_cancelled()
            live_reply = await _await_with_cancel(
                _run_gemini_tool_loop(
                    api_key=api_key,
                    model=resolved_model,
                    system_instruction=system_instruction,
                    history_contents=assembled_ctx.gemini_contents,
                    current_user_message=current_message,
                    toolbox=toolbox,
                    allow_writes=allow_writes,
                    on_text_delta=_emit_delta if on_text_delta is not None else None,
                ),
                cancel_event,
                toolbox,
            )
            if live_reply:
                engine = "gemini_agent_loop"
                reply_text = live_reply

        # 3. Smart Offline Deterministic Fallback
        if reply_text is None:
            toolbox.check_cancelled()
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
                reply_text = await _await_with_cancel(
                    asyncio.to_thread(
                        _run_deterministic_existing_repo,
                        toolbox,
                        assessment,
                        settings,
                        payload.message.strip(),
                    ),
                    cancel_event,
                    toolbox,
                )

        if reply_text and not streamed_any_delta and on_text_delta is not None:
            _emit_delta(reply_text)
    except AgentRunCancelledError:
        cancelled = True
        if not any(s.action == "CANCELLED" for s in toolbox.steps):
            toolbox._record_step(
                action="CANCELLED",
                tool_name="cancellation",
                summary="Stopped by organizer",
                status="info",
            )
        reply_text = "Run stopped by organizer."

    # Ensure any files edited/created by the live Gemini agent are cleanly committed so diff works
    diff_text = ""
    if not cancelled and allow_writes and repo_dir.is_dir() and (repo_dir / ".git").is_dir():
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

    final_reply = reply_text or "Run stopped by organizer."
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
        content=final_reply,
        engine=engine,
        model=resolved_model,
        steps=toolbox.steps,
        files_changed=toolbox.files_changed,
        scenario_updated=toolbox.scenario_updated,
        cancelled=cancelled,
    )
    updated_history = await asyncio.to_thread(
        append_agent_messages,
        assessment_stage_dir,
        [user_turn, assistant_turn],
    )
    updated_memory = await asyncio.to_thread(
        record_organizer_turn_memory,
        assessment_stage_dir,
        history=updated_history,
        latest_steps=toolbox.steps,
        files_changed=toolbox.files_changed,
        api_key=api_key,
        repo_dir=repo_dir,
    )
    final_metrics = await asyncio.to_thread(
        compute_workspace_context_metrics,
        assessment_stage_dir,
        repo_dir,
        updated_history,
        updated_memory,
    )
    dossier = await asyncio.to_thread(
        load_or_build_assessment_dossier,
        assessment,
        repo_dir,
        ground_truth_dir,
        incident_diff=diff_text,
        files_changed=toolbox.files_changed,
    )
    if dossier is not None and not cancelled and (toolbox.scenario_updated or diff_text.strip()):
        dossier = await asyncio.to_thread(save_assessment_dossier, ground_truth_dir, dossier)

    return OrganizerAgentChatResponse(
        reply_markdown=final_reply,
        mode=payload.mode,
        engine=engine,
        model=resolved_model,
        steps=toolbox.steps,
        files_changed=toolbox.files_changed,
        diff_text=diff_text,
        staged_ready=True,
        scenario_injected=bool(toolbox.scenario_updated or gt_dict is not None),
        cancelled=cancelled,
        ticket=ticket_dict,
        ground_truth=gt_dict,
        problem_statement_md=toolbox.updated_problem_statement_md,
        dossier=dossier.model_dump(mode="json") if dossier else None,
        context_metrics=final_metrics.model_dump(mode="json"),
        message=assistant_turn,
    )
