"""Adaptive EWMA threshold anomaly detector for automated incident triage."""

from __future__ import annotations


class AdaptiveThresholdTriage:
    """Classifies incoming telemetry samples as NORMAL or ANOMALY using a guarded EWMA baseline."""

    def __init__(
        self,
        baseline_mean: float,
        baseline_std: float,
        *,
        z_threshold: float = 3.0,
        alpha: float = 0.25,
    ) -> None:
        self.baseline_mean = float(baseline_mean)
        self.baseline_std = float(baseline_std)
        self.z_threshold = float(z_threshold)
        self.alpha = float(alpha)

    @property
    def current_threshold(self) -> float:
        return self.baseline_mean + self.z_threshold * max(self.baseline_std, 1e-6)

    def evaluate(self, metric_value: float) -> str:
        """Return 'ANOMALY' when metric_value exceeds threshold; update baseline ONLY on normal samples."""
        if metric_value > self.current_threshold:
            return "ANOMALY"
        # Update rolling EWMA baseline only for non-anomalous observations so spikes cannot drift the threshold
        self.baseline_mean = (1.0 - self.alpha) * self.baseline_mean + self.alpha * float(
            metric_value
        )
        return "NORMAL"
