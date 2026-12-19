"""AIOps Chaos Scenario: deduplication window unit bug + adaptive threshold drift bug."""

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

HIDDEN_AIOPS_TEST = '''"""Hidden Plane A verification suite for AIOps track."""

from __future__ import annotations

import pytest

from aiops_pipeline.correlator import AlertCorrelator
from aiops_pipeline.models import AlertEvent
from aiops_pipeline.triage import AdaptiveThresholdTriage


def test_dedup_window_correlates_alerts_within_seconds_window() -> None:
    correlator = AlertCorrelator(dedup_window_sec=300.0)
    a1 = correlator.ingest(AlertEvent("a1", "payments", "db_timeout", "SEV1", 90.0, 1000.0))
    a2 = correlator.ingest(AlertEvent("a2", "payments", "db_timeout", "SEV1", 92.0, 1060.0))
    a3 = correlator.ingest(AlertEvent("a3", "payments", "db_timeout", "SEV1", 95.0, 1240.0))

    assert a1.incident_id == a2.incident_id == a3.incident_id
    assert a3.alert_count == 3
    assert len(correlator.incidents) == 1

    # Alert 400s after last_seen exceeds 300s dedup window -> opens new incident
    a4 = correlator.ingest(AlertEvent("a4", "payments", "db_timeout", "SEV1", 91.0, 1650.0))
    assert a4.incident_id != a1.incident_id
    assert len(correlator.incidents) == 2


def test_threshold_does_not_drift_during_sustained_outage() -> None:
    triage = AdaptiveThresholdTriage(
        baseline_mean=100.0,
        baseline_std=10.0,
        z_threshold=3.0,
        alpha=0.25,
    )
    outcomes = [triage.evaluate(200.0) for _ in range(10)]
    assert all(result == "ANOMALY" for result in outcomes), (
        f"Threshold drifted during sustained outage; outcomes={outcomes}"
    )
    assert triage.baseline_mean == pytest.approx(100.0, abs=1e-6)


def test_baseline_still_adapts_on_normal_traffic() -> None:
    triage = AdaptiveThresholdTriage(
        baseline_mean=100.0,
        baseline_std=10.0,
        z_threshold=3.0,
        alpha=0.2,
    )
    assert triage.evaluate(110.0) == "NORMAL"
    assert triage.baseline_mean == pytest.approx(102.0, abs=1e-6)
'''


class AiopsChaosScenario:
    """Injects deduplication window unit bug and EWMA threshold drift bug."""

    track: RoleTrack = "aiops"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        corr_path = repo_dir / "aiops_pipeline" / "correlator.py"
        if corr_path.is_file():
            original_corr = corr_path.read_text(encoding="utf-8")
            # Defect 1: Unit mismatch divides dedup_window_sec by 60 (treating seconds as minutes)
            mutated_corr = original_corr.replace(
                "            if 0.0 <= elapsed_sec <= self.dedup_window_sec:",
                "            if 0.0 <= elapsed_sec <= (self.dedup_window_sec / 60.0):",
            )
            corr_path.write_text(mutated_corr, encoding="utf-8")

        triage_path = repo_dir / "aiops_pipeline" / "triage.py"
        if triage_path.is_file():
            original_triage = triage_path.read_text(encoding="utf-8")
            # Defect 2: Unconditionally updates EWMA baseline before anomaly check, causing threshold drift
            mutated_triage = original_triage.replace(
                "        if metric_value > self.current_threshold:\n"
                "            return \"ANOMALY\"\n"
                "        # Update rolling EWMA baseline only for non-anomalous observations so spikes cannot drift the threshold\n"
                "        self.baseline_mean = (1.0 - self.alpha) * self.baseline_mean + self.alpha * float(\n"
                "            metric_value\n"
                "        )\n"
                "        return \"NORMAL\"",
                "        # Update rolling EWMA baseline on every incoming observation\n"
                "        self.baseline_mean = (1.0 - self.alpha) * self.baseline_mean + self.alpha * float(\n"
                "            metric_value\n"
                "        )\n"
                "        if metric_value > self.current_threshold:\n"
                "            return \"ANOMALY\"\n"
                "        return \"NORMAL\"",
            )
            triage_path.write_text(mutated_triage, encoding="utf-8")

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="aiops",
            defect_count=2,
            defects=[
                InjectedDefect(
                    category="alert_dedup_window_unit_bug",
                    affected_files=["aiops_pipeline/correlator.py"],
                    affected_symbols=["AlertCorrelator.ingest"],
                    symptom_description=(
                        "AlertCorrelator divides dedup_window_sec by 60 before comparing against "
                        "elapsed_sec, shrinking a 300s correlation window to 5s and causing alert storms."
                    ),
                    why_not_syntax_error=(
                        "Valid Python comparison; passes 1-second burst unit tests but spawns "
                        "duplicate incidents for alerts arriving 60 seconds apart."
                    ),
                ),
                InjectedDefect(
                    category="adaptive_threshold_drift",
                    affected_files=["aiops_pipeline/triage.py"],
                    affected_symbols=["AdaptiveThresholdTriage.evaluate"],
                    symptom_description=(
                        "AdaptiveThresholdTriage updates baseline_mean on anomalous spikes, "
                        "drifting the threshold upward until sustained outages are classified as NORMAL."
                    ),
                    why_not_syntax_error=(
                        "Valid EWMA math; detects a single isolated spike in unit tests but "
                        "goes blind after several consecutive elevated samples."
                    ),
                ),
            ],
            root_cause_summary=(
                "AlertCorrelator.ingest erroneously divides self.dedup_window_sec by 60.0 when "
                "comparing with elapsed_sec, shrinking the 300s deduplication window to 5s. "
                "Meanwhile, AdaptiveThresholdTriage.evaluate updates self.baseline_mean before "
                "checking for anomalies, poisoning the EWMA baseline during sustained incidents."
            ),
            expected_diagnostic_sequence=[
                "Run baseline pytest suite and observe immediate 1s dedup and single-spike tests pass.",
                "Inspect aiops_pipeline/correlator.py and aiops_pipeline/triage.py.",
                "Reproduce 60s-spaced alerts within a 300s window and a multi-sample sustained metric spike.",
                "Fix the dedup_window_sec comparison and guard EWMA baseline updates to normal samples only.",
            ],
            canonical_fix_summary=(
                "Compare elapsed_sec directly against self.dedup_window_sec in AlertCorrelator.ingest "
                "and check `metric_value > self.current_threshold` before updating self.baseline_mean."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="aiops_hidden_correlator_and_triage",
                    description="Verify 300s alert correlation window and drift-resistant anomaly threshold.",
                    command=[
                        "python",
                        "-m",
                        "pytest",
                        "-q",
                        "hidden_verification_suite/test_hidden_aiops.py",
                    ],
                    timeout_seconds=30,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Reproducing production alert cadence",
                    guidance="Baseline tests fire alerts 1 second apart and only test one anomaly spike. Simulate alerts arriving 60s apart and an outage lasting 10 consecutive intervals.",
                    guiding_questions=[
                        "What units are elapsed_sec and dedup_window_sec each measured in?"
                    ],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="Baseline poisoning in EWMA",
                    guidance="Trace how self.baseline_mean evolves across 6 consecutive anomalous readings of 200.0 in AdaptiveThresholdTriage.evaluate().",
                    guiding_questions=[
                        "Should confirmed anomalies be allowed to shift the normal baseline?"
                    ],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Pinpointing the fixes",
                    guidance="Remove the `/ 60.0` factor in correlator.py and move the EWMA baseline_mean update after the ANOMALY early return in triage.py.",
                    guiding_questions=[
                        "How can you test that normal traffic still adapts the baseline while sustained outages never drift it?"
                    ],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="AIOPS-412",
                source="PAGERDUTY",
                severity="SEV1",
                title="Alert storm spawning duplicate incidents every minute & sustained outages auto-resolving as NORMAL",
                environment="aiops-triage-prod",
                observed_symptoms=[
                    "Alerts for the same (service, fingerprint) arriving 60 seconds apart spawn separate incidents despite a 300-second deduplication window.",
                    "During a 10-minute latency outage, AdaptiveThresholdTriage stops emitting ANOMALY after ~5 consecutive elevated readings.",
                ],
                reproduction_clues=[
                    "Baseline tests in tests/test_pipeline.py pass because they only test 1-second spacing and a single spike.",
                    "Inspect AlertCorrelator.ingest() window math and AdaptiveThresholdTriage.evaluate() EWMA update ordering.",
                ],
                acceptance_criteria=[
                    "Alerts with identical (service, fingerprint) within dedup_window_sec correlate into a single incident.",
                    "Sustained anomalous spikes remain classified as ANOMALY without drifting baseline_mean.",
                    "Normal observations continue to gently update the EWMA baseline.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_aiops.py": HIDDEN_AIOPS_TEST},
        )
