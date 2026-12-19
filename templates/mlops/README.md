# MLOps Feature Pipeline & Model Inference Service

Production anomaly-scoring inference service backed by a versioned `ModelRegistry` and z-score `FeatureScaler`.

## Structure
- `mlservice/features.py` — z-score feature standardization against training statistics.
- `mlservice/registry.py` — versioned `ModelArtifact` store and active-version promotion.
- `mlservice/inference.py` — cached active-model loader and logistic anomaly scoring.
- `tests/test_inference.py` — unit tests.

## Running Tests
```bash
pytest -q
```
