"""Baseline unit tests for the MLOps inference service."""

from __future__ import annotations

from mlservice.features import FeatureScaler
from mlservice.inference import InferenceService
from mlservice.registry import ModelArtifact, ModelRegistry


def _zero_mean_artifact(version: str = "v1") -> ModelArtifact:
    return ModelArtifact(
        version=version,
        weights={"latency_ms": 0.9, "error_rate": 1.2, "payload_kb": 0.3},
        bias=-1.5,
        feature_means={"latency_ms": 0.0, "error_rate": 0.0, "payload_kb": 0.0},
        feature_stds={"latency_ms": 1.0, "error_rate": 1.0, "payload_kb": 1.0},
    )


def test_scaler_unit_normal_smoke() -> None:
    scaler = FeatureScaler(
        means={"latency_ms": 0.0, "error_rate": 0.0, "payload_kb": 0.0},
        stds={"latency_ms": 1.0, "error_rate": 1.0, "payload_kb": 1.0},
    )
    out = scaler.transform({"latency_ms": 0.5, "error_rate": 0.2, "payload_kb": 1.0})
    assert out["latency_ms"] == 0.5
    assert out["error_rate"] == 0.2


def test_predict_returns_valid_probability() -> None:
    registry = ModelRegistry([_zero_mean_artifact("v1")])
    service = InferenceService(registry)
    pred = service.predict({"latency_ms": 0.1, "error_rate": 0.0, "payload_kb": 0.2})
    assert pred.model_version == "v1"
    assert 0.0 <= pred.risk_score <= 1.0
    assert pred.is_anomaly is False
