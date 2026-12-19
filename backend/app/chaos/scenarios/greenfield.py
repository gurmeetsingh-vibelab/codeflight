"""Greenfield Chaos Scenario: build-from-scratch scaffold & hidden specification verifier."""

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

STARTER_STUB_SERVICE = '''"""Starter scaffold for the Greenfield RateLimiter assessment.

Implement RateLimitDecision and RateLimiter according to README.md and the Problem statement.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RateLimitDecision:
    """Outcome of a single rate-limit evaluation."""

    allowed: bool
    remaining: int
    reset_after_sec: float


class RateLimiter:
    """Per-client sliding-window rate limiter to be implemented by the candidate."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    def check(self, client_id: str, now_sec: float) -> RateLimitDecision:
        """Evaluate whether `client_id` is allowed to proceed at `now_sec`."""
        raise NotImplementedError("Implement sliding-window rate limiting in starter_app/service.py")

    def reset(self, client_id: str) -> None:
        """Clear stored request timestamps for `client_id`."""
        raise NotImplementedError("Implement client quota reset in starter_app/service.py")
'''

STARTER_STUB_TEST = '''"""Starter test file for the Greenfield assessment."""

from __future__ import annotations


def test_scaffold_imports() -> None:
    import starter_app.service as service_mod

    assert hasattr(service_mod, "RateLimiter")
    assert hasattr(service_mod, "RateLimitDecision")
'''

HIDDEN_GREENFIELD_TEST = '''"""Hidden Plane A verification suite for Greenfield build-from-scratch track."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path.cwd()


def test_rate_limiter_contract_and_sliding_window() -> None:
    from starter_app.service import RateLimitDecision, RateLimiter

    with pytest.raises(ValueError):
        RateLimiter(max_requests=0, window_seconds=10.0)
    with pytest.raises(ValueError):
        RateLimiter(max_requests=5, window_seconds=-1.0)

    limiter = RateLimiter(max_requests=3, window_seconds=10.0)
    d1 = limiter.check("tenant-a", now_sec=1.0)
    d2 = limiter.check("tenant-a", now_sec=4.0)
    d3 = limiter.check("tenant-a", now_sec=8.0)
    d4 = limiter.check("tenant-a", now_sec=9.0)

    assert isinstance(d1, RateLimitDecision)
    assert d1.allowed is True and d1.remaining == 2 and d1.reset_after_sec == pytest.approx(0.0)
    assert d2.allowed is True and d2.remaining == 1
    assert d3.allowed is True and d3.remaining == 0
    assert d4.allowed is False and d4.remaining == 0
    assert d4.reset_after_sec == pytest.approx(2.0, abs=1e-6)

    # Different client has independent quota
    other = limiter.check("tenant-b", now_sec=9.0)
    assert other.allowed is True and other.remaining == 2

    # At t=11.0, the first request (t=1.0) expires -> 1 slot opens
    d5 = limiter.check("tenant-a", now_sec=11.0)
    assert d5.allowed is True and d5.remaining == 0

    # Reset clears tenant-a history
    limiter.reset("tenant-a")
    d6 = limiter.check("tenant-a", now_sec=11.5)
    assert d6.allowed is True and d6.remaining == 2


def test_candidate_authored_tests_exist_and_pass() -> None:
    tests_dir = ROOT / "tests"
    assert tests_dir.is_dir(), "Expected a tests/ directory with unit tests"
    test_files = list(tests_dir.glob("test_*.py"))
    assert len(test_files) >= 1, "Expected at least one test_*.py file under tests/"

    env = dict(subprocess.os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        shell=False,
        env=env,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"Candidate tests failed:\\n{proc.stdout}\\n{proc.stderr}"
'''


class GreenfieldChaosScenario:
    """Prepares a clean build-from-scratch scaffold (supporting both template and EMPTY_PROJECT)."""

    track: RoleTrack = "greenfield"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        service_path = repo_dir / "starter_app" / "service.py"
        if service_path.is_file():
            # Replace clean reference implementation with build-from-scratch scaffold stubs
            service_path.write_text(STARTER_STUB_SERVICE, encoding="utf-8")

        test_path = repo_dir / "tests" / "test_service.py"
        if test_path.is_file():
            test_path.write_text(STARTER_STUB_TEST, encoding="utf-8")

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="greenfield",
            defect_count=1,
            defects=[
                InjectedDefect(
                    category="unimplemented_greenfield_spec",
                    affected_files=["starter_app/service.py", "tests/test_service.py"],
                    affected_symbols=["RateLimiter.check", "RateLimiter.reset"],
                    symptom_description=(
                        "Starter scaffold has unimplemented RateLimiter methods and needs a "
                        "complete sliding-window implementation with unit tests."
                    ),
                    why_not_syntax_error=(
                        "Valid Python module scaffold with clean types and docstrings; "
                        "raises NotImplementedError until implemented."
                    ),
                )
            ],
            root_cause_summary=(
                "Greenfield build-from-scratch specification requiring a deterministic per-client "
                "sliding-window RateLimiter in starter_app/service.py with input validation, "
                "window eviction, reset support, and candidate-authored pytest coverage under tests/."
            ),
            expected_diagnostic_sequence=[
                "Read README.md and inspect the starter workspace layout.",
                "Design and implement RateLimitDecision and RateLimiter in starter_app/service.py.",
                "Write comprehensive pytest tests under tests/ covering quota limits, client isolation, expiration, and reset.",
                "Run pytest and verify all edge cases pass cleanly.",
            ],
            canonical_fix_summary=(
                "Implement per-client deque timestamp tracking with sliding-window eviction, "
                "config validation, accurate reset_after_sec calculation, and passing pytest tests."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="greenfield_hidden_spec_and_tests",
                    description="Verify RateLimiter implementation matches specification and candidate tests pass.",
                    command=[
                        "python",
                        "-m",
                        "pytest",
                        "-q",
                        "hidden_verification_suite/test_hidden_greenfield.py",
                    ],
                    timeout_seconds=30,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Data structure selection",
                    guidance="Think about how to track recent request timestamps per client_id so expired entries can be evicted in O(1) amortized time.",
                    guiding_questions=[
                        "Which Python collections data structure works best for FIFO timestamp expiration?"
                    ],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="Boundary & rejection semantics",
                    guidance="Double-check whether rejected requests should be added to the history and how reset_after_sec relates to the oldest timestamp in the window.",
                    guiding_questions=[
                        "If a request arrives at now_sec == oldest_ts + window_seconds, should oldest_ts be evicted first?"
                    ],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Verification & packaging",
                    guidance="Ensure starter_app/__init__.py and starter_app/service.py export RateLimiter and RateLimitDecision, and add thorough tests in tests/test_service.py.",
                    guiding_questions=[
                        "Have you tested invalid constructor arguments, multi-client isolation, and reset()?"
                    ],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="GF-101",
                source="JIRA",
                severity="SEV2",
                title="Build per-client sliding-window RateLimiter module & test suite from scratch",
                environment="greenfield-workspace",
                observed_symptoms=[
                    "Need a zero-dependency Python sliding-window rate limiter package at starter_app/service.py.",
                    "Must include automated unit tests under tests/ verifying all edge cases.",
                ],
                reproduction_clues=[
                    "Review README.md for the exact RateLimiter and RateLimitDecision API contract.",
                    "If starting from an EMPTY_PROJECT workspace, create starter_app/__init__.py, starter_app/service.py, and tests/test_service.py.",
                ],
                acceptance_criteria=[
                    "starter_app.service exports RateLimitDecision(allowed, remaining, reset_after_sec) and RateLimiter(max_requests, window_seconds).",
                    "RateLimiter validates positive max_requests/window_seconds, enforces per-client sliding-window quotas, computes reset_after_sec on rejection, and supports reset(client_id).",
                    "At least one pytest suite under tests/ passes cleanly.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_greenfield.py": HIDDEN_GREENFIELD_TEST},
        )
