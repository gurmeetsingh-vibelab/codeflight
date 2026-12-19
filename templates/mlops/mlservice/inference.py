"""Model inference service with active artifact caching and probability calibration."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from mlservice.features import FEATURE_ORDER, FeatureScaler
from mlservice.registry import ModelArtifact, ModelRegistry


@dataclass(frozen=True)
class PredictionResult:
    """Structured inference output."""

    model_version: str
    risk_score: float
    is_anomaly: bool
    scaled_features: dict[str, float]


def _sigmoid(logit: float) -> float:
    clamped = max(-50.0, min(50.0, logit))
    return 1.0 / (1.0 + math.exp(-clamped))


class InferenceService:
    """Serves real-time anomaly predictions using the registry's active model artifact."""

    def __init__(self, registry: ModelRegistry, threshold: float = 0.7) -> None:
        self.registry = registry
        self.threshold = threshold
        self._cached_artifact: ModelArtifact | None = None
        self._cached_version: str | None = None

    def get_active_artifact(self) -> ModelArtifact:
        """Return cached active artifact, reloading whenever active_version changes."""
        active_ver = self.registry.active_version
        if self._cached_artifact is None or self._cached_version != active_ver:
            artifact = self.registry.get_active()
            self._cached_artifact = artifact
            self._cached_version = artifact.version
        return self._cached_artifact

    def predict(self, raw_features: Mapping[str, float]) -> PredictionResult:
        """Standardize input telemetry and score anomaly probability."""
        artifact = self.get_active_artifact()
        scaler = FeatureScaler(
            means=artifact.feature_means,
            stds=artifact.feature_stds,
            feature_order=FEATURE_ORDER,
        )
        scaled = scaler.transform(raw_features)
        logit = artifact.bias + sum(
            artifact.weights.get(name, 0.0) * scaled[name] for name in FEATURE_ORDER
        )
        score = _sigmoid(logit)
        return PredictionResult(
            model_version=artifact.version,
            risk_score=score,
            is_anomaly=score >= self.threshold,
            scaled_features=scaled,
        )
