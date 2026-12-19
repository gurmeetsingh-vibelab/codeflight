# AIOps Alert Correlation & Incident Triage Pipeline

Streaming alert deduplication and adaptive threshold anomaly triage service.

## Structure
- `aiops_pipeline/models.py` — `AlertEvent` and `CorrelatedIncident` dataclasses.
- `aiops_pipeline/correlator.py` — time-windowed alert deduplication by `(service, fingerprint)`.
- `aiops_pipeline/triage.py` — EWMA adaptive threshold anomaly detector.
- `tests/test_pipeline.py` — unit tests.

## Running Tests
```bash
pytest -q
```
