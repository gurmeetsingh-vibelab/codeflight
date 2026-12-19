"""QA / SDET Chaos Scenario: Over-mocked webhook tests + shared mutable fixture flakiness."""

from __future__ import annotations

from pathlib import Path

from app.chaos.base import ChaosInjectionOutput
from app.schemas.common import RoleTrack
from app.schemas.incident import (
    GroundTruthIncident,
    HiddenTestCommand,
    IncidentTicket,
    InjectedDefect,
    SocraticHintTier,
)

HIDDEN_QA_TEST = r'''"""Hidden Plane A verification suite for QA/SDET track (mutation testing)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path.cwd()


def _run_candidate_tests(work_dir: Path) -> subprocess.CompletedProcess[str]:
    env = dict(subprocess.os.environ)
    env["PYTHONPATH"] = str(work_dir)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/"],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        shell=False,
        env=env,
        timeout=30,
        check=False,
    )


def test_candidate_suite_passes_cleanly_on_fixed_code() -> None:
    res = _run_candidate_tests(ROOT)
    assert res.returncode == 0, f"Candidate tests failed on fixed code:\\n{res.stdout}\\n{res.stderr}"


def test_candidate_suite_catches_duplicate_charge_mutant() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        mutant_dir = Path(tmp) / "repo"
        shutil.copytree(ROOT, mutant_dir, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
        proc_file = mutant_dir / "payments" / "processor.py"
        code = proc_file.read_text(encoding="utf-8")
        # Introduce duplicate-charge regression mutant
        mutated = code.replace(
            "        if self.store.is_duplicate(event.event_id):\n            return False",
            "        if False and self.store.is_duplicate(event.event_id):\n            return False",
        )
        proc_file.write_text(mutated, encoding="utf-8")
        res = _run_candidate_tests(mutant_dir)
        assert res.returncode != 0, (
            "Candidate test suite STILL PASSED against a broken duplicate-charge mutant! "
            "Tests are over-mocking or missing real idempotency assertions."
        )
'''


class QaChaosScenario:
    """Injects over-mocking that hides duplicate charges + shared mutable session fixture."""

    track: RoleTrack = "qa"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        conftest_path = repo_dir / "tests" / "conftest.py"
        # Defect 1: Shared module-scoped mutable processor causing order-dependent flakiness
        conftest_path.write_text(
            '"""Shared mutable fixture (causes cross-test state pollution)."""\n\n'
            "from __future__ import annotations\n\n"
            "import pytest\n\n"
            "from payments.idempotency import IdempotencyStore\n"
            "from payments.processor import PaymentWebhookProcessor\n\n"
            "_SHARED_PROCESSOR = PaymentWebhookProcessor(store=IdempotencyStore())\n\n\n"
            "@pytest.fixture\n"
            "def processor() -> PaymentWebhookProcessor:\n"
            "    return _SHARED_PROCESSOR\n",
            encoding="utf-8",
        )

        test_path = repo_dir / "tests" / "test_webhooks.py"
        # Defect 2: Over-mocking idempotency store to always return False, masking duplicate charges
        test_path.write_text(
            '"""Webhook tests with over-mocking that hides duplicate charge regressions."""\n\n'
            "from __future__ import annotations\n\n"
            "from unittest.mock import MagicMock\n"
            "import pytest\n\n"
            "from payments.processor import PaymentWebhookProcessor, WebhookEvent\n\n\n"
            "@pytest.mark.asyncio\n"
            "async def test_webhook_processes_event(processor: PaymentWebhookProcessor) -> None:\n"
            "    processor.store.is_duplicate = MagicMock(return_value=False)\n"
            "    evt = WebhookEvent(event_id='evt_100', customer_id='cus_1', amount_cents=5000)\n"
            "    assert await processor.handle_webhook(evt) is True\n"
            "    assert len(processor.ledger) >= 1\n",
            encoding="utf-8",
        )

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="qa",
            defect_count=2,
            defects=[
                InjectedDefect(
                    category="over_mocking_masks_production_bug",
                    affected_files=["tests/test_webhooks.py"],
                    affected_symbols=["test_webhook_processes_event"],
                    symptom_description="Mocks processor.store.is_duplicate to always return False and omits duplicate-delivery and invalid-amount tests.",
                    why_not_syntax_error="Valid pytest suite; passes green while hiding duplicate-charge bugs.",
                ),
                InjectedDefect(
                    category="flaky_shared_mutable_fixture",
                    affected_files=["tests/conftest.py"],
                    affected_symbols=["processor"],
                    symptom_description="Reuses a global _SHARED_PROCESSOR across tests, leaking ledger and idempotency state.",
                    why_not_syntax_error="Valid pytest fixture; causes order-dependent failures under randomized runs.",
                ),
            ],
            root_cause_summary=(
                "tests/test_webhooks.py monkey-patches processor.store.is_duplicate with a MagicMock returning False, "
                "completely disabling idempotency verification, and omits non-positive amount boundary tests. "
                "Meanwhile, tests/conftest.py returns a single global _SHARED_PROCESSOR instance across all tests."
            ),
            expected_diagnostic_sequence=[
                "Run pytest and observe it passes despite the reported production duplicate-charge incident.",
                "Inspect payments/processor.py, tests/conftest.py, and tests/test_webhooks.py.",
                "Identify the MagicMock hiding idempotency checks and the shared global fixture state.",
                "Restore isolated per-test fixtures, remove over-mocking, and add real duplicate-webhook and invalid-amount tests.",
            ],
            canonical_fix_summary=(
                "Return a fresh PaymentWebhookProcessor(IdempotencyStore()) per test in tests/conftest.py, "
                "remove the MagicMock on is_duplicate, and assert real duplicate rejection and InvalidAmountError boundaries."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="qa_hidden_mutation_verification",
                    description="Run candidate test suite against clean code AND against a duplicate-charge mutant.",
                    command=["python", "-m", "pytest", "-q", "hidden_verification_suite/test_hidden_qa.py"],
                    timeout_seconds=45,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Why green CI missed a real bug",
                    guidance="If CI is green while duplicate webhooks double-charged customers, inspect whether the test suite is actually exercising the real IdempotencyStore.",
                    guiding_questions=["What is MagicMock replacing inside tests/test_webhooks.py?"],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="Fixture isolation",
                    guidance="Check tests/conftest.py to see if each test gets a clean processor and ledger or shares state across tests.",
                    guiding_questions=["What happens if two tests both use event_id='evt_100' on _SHARED_PROCESSOR?"],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Mutation-resilient tests",
                    guidance="Use a fresh fixture per test, test sending the same WebhookEvent twice asserting len(ledger) == 1, and test zero/negative amount_cents raising InvalidAmountError.",
                    guiding_questions=["If someone deleted the is_duplicate check in processor.py, would your tests fail?"],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="QA-308",
                source="JIRA",
                severity="SEV2",
                title="CI is green, yet duplicate Stripe webhooks double-charged 38 customers and tests flake randomly",
                environment="ci-github-actions",
                observed_symptoms=[
                    "Existing pytest suite passes even when idempotency checks are broken.",
                    "Adding new tests causes intermittent failures due to shared ledger state across tests.",
                ],
                reproduction_clues=[
                    "Run pytest on tests/ and inspect how mocks and fixtures are wired.",
                ],
                acceptance_criteria=[
                    "Each test receives an isolated PaymentWebhookProcessor instance.",
                    "Tests verify real duplicate webhook rejection without mocking away IdempotencyStore.",
                    "Tests cover non-positive amount boundary validation.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_qa.py": HIDDEN_QA_TEST},
        )
