"""Time-windowed alert deduplication and incident correlation engine."""

from __future__ import annotations

from aiops_pipeline.models import AlertEvent, CorrelatedIncident


class AlertCorrelator:
    """Correlates repeated alerts for the same (service, fingerprint) inside dedup_window_sec."""

    def __init__(self, dedup_window_sec: float = 300.0) -> None:
        if dedup_window_sec <= 0:
            raise ValueError("dedup_window_sec must be positive")
        self.dedup_window_sec = float(dedup_window_sec)
        self._active_by_key: dict[tuple[str, str], CorrelatedIncident] = {}
        self.incidents: list[CorrelatedIncident] = []

    def ingest(self, alert: AlertEvent) -> CorrelatedIncident:
        """Correlate alert into an active incident or open a new incident if outside window."""
        key = (alert.service, alert.fingerprint)
        existing = self._active_by_key.get(key)
        if existing is not None:
            elapsed_sec = alert.timestamp_sec - existing.last_seen_sec
            if 0.0 <= elapsed_sec <= self.dedup_window_sec:
                existing.last_seen_sec = max(existing.last_seen_sec, alert.timestamp_sec)
                existing.alert_ids.append(alert.alert_id)
                return existing

        incident = CorrelatedIncident(
            incident_id=f"INC-{len(self.incidents) + 1:04d}",
            service=alert.service,
            fingerprint=alert.fingerprint,
            severity=alert.severity,
            first_seen_sec=alert.timestamp_sec,
            last_seen_sec=alert.timestamp_sec,
            alert_ids=[alert.alert_id],
        )
        self._active_by_key[key] = incident
        self.incidents.append(incident)
        return incident
