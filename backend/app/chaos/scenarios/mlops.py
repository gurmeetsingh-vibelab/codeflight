"""MLOps Chaos Scenario: training-serving feature-scaling skew + stale model artifact cache."""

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

HIDDEN_MLOPS_TEST = '''"""Hidden Plane A verification suite for MLOps track."""

from __future__ import annotations

import math
import pytest

from mlservice.features import FeatureScaler
from mlservice.inference import InferenceService
from mlservice.registry import ModelArtifact, ModelRegistry


def _prod_artifact_v1() -> ModelArtifact:
    return ModelArtifact(
        version="v1",
        weights={"latency_ms": 1.1, "error_rate": 1.4, "payload_kb": 0.4},
        bias=-1.5,
        feature_means={"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0},
        feature_stds={"latency_ms": 40.0, "error_rate": 0.01, "payload_kb": 20.0},
    )


def _prod_artifact_v2() -> ModelArtifact:
    return ModelArtifact(
        version="v2",
        weights={"latency_ms": 0.6, "error_rate": 0.8, "payload_kb": 0.2},
        bias=-2.2,
        feature_means={"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0},
        feature_stds={"latency_ms": 40.0, "error_rate": 0.01, "payload_kb": 20.0},
    )


def test_feature_scaler_matches_training_statistics() -> None:
    scaler = FeatureScaler(
        means={"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0},
        stds={"latency_ms": 40.0, "error_rate": 0.01, "payload_kb": 20.0},
    )
    scaled = scaler.transform({"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0})
    assert scaled["latency_ms"] == pytest.approx(0.0, abs=1e-6)
    assert scaled["error_rate"] == pytest.approx(0.0, abs=1e-6)
    assert scaled["payload_kb"] == pytest.approx(0.0, abs=1e-6)

    shifted = scaler.transform({"latency_ms": 160.0, "error_rate": 0.03, "payload_kb": 70.0})
    assert shifted["latency_ms"] == pytest.approx(1.0, abs=1e-6)
    assert shifted["error_rate"] == pytest.approx(1.0, abs=1e-6)
    assert shifted["payload_kb"] == pytest.approx(1.0, abs=1e-6)


def test_calibrated_score_on_normal_production_traffic() -> None:
    registry = ModelRegistry([_prod_artifact_v1()])
    service = InferenceService(registry, threshold=0.7)
    pred = service.predict({"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0})
    expected = 1.0 / (1.0 + math.exp(1.5))
    assert pred.risk_score == pytest.approx(expected, abs=1e-4)
    assert pred.is_anomaly is False


def test_model_promotion_invalidates_stale_artifact_cache() -> None:
    registry = ModelRegistry([_prod_artifact_v1()])
    registry.register(_prod_artifact_v2(), activate=False)
    service = InferenceService(registry, threshold=0.7)

    # Warm inference cache with v1
    first = service.predict({"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0})
    assert first.model_version == "v1"

    # Promote v2 in registry and confirm service stops serving stale v1 artifact
    registry.promote("v2")
    second = service.predict({"latency_ms": 120.0, "error_rate": 0.02, "payload_kb": 50.0})
    assert second.model_version == "v2", (
        f"Expected promoted model v2, but InferenceService served stale {second.model_version}"
    )
    expected_v2 = 1.0 / (1.0 + math.exp(2.2))
    assert second.risk_score == pytest.approx(expected_v2, abs=1e-4)
'''


class MlopsChaosScenario:
    """Injects feature-scaling skew and stale model artifact cache bug."""

    track: RoleTrack = "mlops"

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        features_path = repo_dir / "mlservice" / "features.py"
        if features_path.is_file():
            original_features = features_path.read_text(encoding="utf-8")
            # Defect 1: Training-serving skew — omit mean centering during online scaling
            mutated_features = original_features.replace(
                "            scaled[name] = (value - mean) / denom",
                "            scaled[name] = value / denom",
            )
            features_path.write_text(mutated_features, encoding="utf-8")

        inference_path = repo_dir / "mlservice" / "inference.py"
        if inference_path.is_file():
            original_inf = inference_path.read_text(encoding="utf-8")
            # Defect 2: Stale model artifact cache — never invalidates when active_version changes
            mutated_inf = original_inf.replace(
                "        active_ver = self.registry.active_version\n"
                "        if self._cached_artifact is None or self._cached_version != active_ver:\n"
                "            artifact = self.registry.get_active()\n"
                "            self._cached_artifact = artifact\n"
                "            self._cached_version = artifact.version\n"
                "        return self._cached_artifact",
                "        if self._cached_artifact is None:\n"
                "            artifact = self.registry.get_active()\n"
                "            self._cached_artifact = artifact\n"
                "            self._cached_version = artifact.version\n"
                "        return self._cached_artifact",
            )
            inference_path.write_text(mutated_inf, encoding="utf-8")

        ground_truth = GroundTruthIncident(
            session_id=session_id,
            role_track="mlops",
            defect_count=2,
            defects=[
                InjectedDefect(
                    category="training_serving_feature_skew",
                    affected_files=["mlservice/features.py"],
                    affected_symbols=["FeatureScaler.transform"],
                    symptom_description=(
                        "Online FeatureScaler divides by std without subtracting training mean, "
                        "skewing calibrated anomaly probabilities toward 1.0 on normal traffic."
                    ),
                    why_not_syntax_error=(
                        "Valid Python arithmetic; passes zero-mean unit-variance smoke tests "
                        "but produces severe false positives with non-zero production means."
                    ),
                ),
                InjectedDefect(
                    category="stale_model_artifact_cache",
                    affected_files=["mlservice/inference.py"],
                    affected_symbols=["InferenceService.get_active_artifact"],
                    symptom_description=(
                        "InferenceService caches the initial ModelArtifact indefinitely and "
                        "ignores subsequent ModelRegistry.promote() version switches."
                    ),
                    why_not_syntax_error=(
                        "Valid Python caching logic; passes single-version unit tests but "
                        "serves stale model weights after canary/production promotion."
                    ),
                ),
            ],
            root_cause_summary=(
                "FeatureScaler.transform omits centering by the offline training mean `(value - mean) / std`, "
                "causing training-serving feature skew on non-zero production baselines. In addition, "
                "InferenceService.get_active_artifact only checks `self._cached_artifact is None` without "
                "comparing `self._cached_version` against `self.registry.active_version`, locking workers on v1."
            ),
            expected_diagnostic_sequence=[
                "Run baseline pytest suite and observe zero-mean single-version smoke tests pass.",
                "Inspect mlservice/features.py, mlservice/registry.py, and mlservice/inference.py.",
                "Reproduce production telemetry with non-zero training means and model v1 -> v2 promotion.",
                "Restore z-score mean subtraction in FeatureScaler and active_version cache check in InferenceService.",
            ],
            canonical_fix_summary=(
                "Compute `(value - mean) / denom` in FeatureScaler.transform and reload the cached "
                "artifact in InferenceService.get_active_artifact whenever registry.active_version changes."
            ),
            hidden_verification_commands=[
                HiddenTestCommand(
                    test_id="mlops_hidden_skew_and_cache",
                    description="Verify z-score standardization matches training stats and model promotion invalidates cache.",
                    command=[
                        "python",
                        "-m",
                        "pytest",
                        "-q",
                        "hidden_verification_suite/test_hidden_mlops.py",
                    ],
                    timeout_seconds=30,
                    weight=1.0,
                    must_pass=True,
                )
            ],
            socratic_hint_ladder=[
                SocraticHintTier(
                    level=1,
                    focus_area="Training-serving skew diagnosis",
                    guidance="Baseline tests use mean=0, std=1. Check what FeatureScaler outputs for normal production traffic where latency_ms averages 120ms.",
                    guiding_questions=[
                        "Why does a zero-mean test pass even if mean subtraction is missing?"
                    ],
                ),
                SocraticHintTier(
                    level=2,
                    focus_area="Model promotion lifecycle",
                    guidance="Trace what happens inside InferenceService when ModelRegistry.promote('v2') is called after one prediction has already been served.",
                    guiding_questions=[
                        "Is self._cached_version ever compared against self.registry.active_version?"
                    ],
                ),
                SocraticHintTier(
                    level=3,
                    focus_area="Pinpointing the fixes",
                    guidance="Restore `(value - mean) / denom` in FeatureScaler.transform and reload from registry whenever `_cached_version != registry.active_version`.",
                    guiding_questions=[
                        "How can you write unit tests covering both non-zero training means and live model version promotion?"
                    ],
                ),
            ],
            incident_ticket=IncidentTicket(
                ticket_id="MLOPS-219",
                source="PAGERDUTY",
                severity="SEV1",
                title="Anomaly model false-positive storm on normal traffic & v2 rollout stuck on v1",
                environment="ml-inference-prod",
                observed_symptoms=[
                    "98% of healthy baseline requests (latency ~120ms, error_rate ~0.02) are flagged as high-risk anomalies (>0.95 score).",
                    "After promoting calibrated model v2 in ModelRegistry, live inference responses still report model_version='v1'.",
                ],
                reproduction_clues=[
                    "Baseline tests in tests/test_inference.py still pass because they only test zero-mean inputs on v1.",
                    "Compare offline training standardization formula against online FeatureScaler.transform and inspect artifact caching.",
                ],
                acceptance_criteria=[
                    "FeatureScaler.transform produces exact z-scores `(x - mean) / std` using persisted training statistics.",
                    "Promoting a new version in ModelRegistry immediately takes effect on the next InferenceService.predict() call.",
                    "All baseline and new unit tests pass.",
                ],
            ),
        )
        return ChaosInjectionOutput(
            ground_truth=ground_truth,
            hidden_suite_files={"test_hidden_mlops.py": HIDDEN_MLOPS_TEST},
        )
