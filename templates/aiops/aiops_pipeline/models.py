"""Core data models for AIOps alert ingestion and incident correlation."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AlertEvent:
    """Single incoming monitoring alert event."""

    alert_id: str
    service: str
    fingerprint: str
    severity: str
    metric_value: float
    timestamp_sec: float
    message: str = ""


@dataclass
class CorrelatedIncident:
    """Aggregated incident grouping correlated alerts within the dedup window."""

    incident_id: str
    service: str
    fingerprint: str
    severity: str
    first_seen_sec: float
    last_seen_sec: float
    alert_ids: list[str] = field(default_factory=list)

    @property
    def alert_count(self) -> int:
        return len(self.alert_ids)
