"""Baseline unit tests for the AIOps alert correlation and triage pipeline."""

from __future__ import annotations

from aiops_pipeline.correlator import AlertCorrelator
from aiops_pipeline.models import AlertEvent
from aiops_pipeline.triage import AdaptiveThresholdTriage


def test_immediate_duplicate_alerts_correlate() -> None:
    correlator = AlertCorrelator(dedup_window_sec=300.0)
    first = correlator.ingest(
        AlertEvent("a1", "checkout", "http_5xx", "SEV1", 12.0, timestamp_sec=1000.0)
    )
    second = correlator.ingest(
        AlertEvent("a2", "checkout", "http_5xx", "SEV1", 14.0, timestamp_sec=1001.0)
    )
    assert first.incident_id == second.incident_id
    assert second.alert_count == 2


def test_single_spike_flagged_as_anomaly() -> None:
    triage = AdaptiveThresholdTriage(baseline_mean=100.0, baseline_std=10.0, z_threshold=3.0)
    assert triage.evaluate(105.0) == "NORMAL"
    assert triage.evaluate(200.0) == "ANOMALY"
