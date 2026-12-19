"""Feature preprocessing and standardization matching offline training statistics."""

from __future__ import annotations

from collections.abc import Mapping

FEATURE_ORDER: tuple[str, ...] = ("latency_ms", "error_rate", "payload_kb")


class FeatureScaler:
    """Standardizes raw request telemetry using persisted training means and stds."""

    def __init__(
        self,
        means: Mapping[str, float],
        stds: Mapping[str, float],
        feature_order: tuple[str, ...] = FEATURE_ORDER,
    ) -> None:
        self.means = dict(means)
        self.stds = dict(stds)
        self.feature_order = feature_order

    def transform(self, raw_features: Mapping[str, float]) -> dict[str, float]:
        """Compute z-score standardized features `(x - mean) / std` for each feature."""
        scaled: dict[str, float] = {}
        for name in self.feature_order:
            if name not in raw_features:
                raise KeyError(f"Missing required feature: {name}")
            value = float(raw_features[name])
            mean = float(self.means.get(name, 0.0))
            std = float(self.stds.get(name, 1.0))
            denom = std if std > 1e-9 else 1.0
            scaled[name] = (value - mean) / denom
        return scaled
