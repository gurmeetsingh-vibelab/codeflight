"""Baseline DevOps manifest & config smoke tests."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_yaml_manifests_parse() -> None:
    deployment = yaml.safe_load((ROOT / "k8s" / "deployment.yaml").read_text())
    service = yaml.safe_load((ROOT / "k8s" / "service.yaml").read_text())
    assert deployment["kind"] == "Deployment"
    assert service["kind"] == "Service"
