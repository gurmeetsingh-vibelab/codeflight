"""Base contracts for pluggable Chaos scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.schemas.common import RoleTrack
from app.schemas.incident import GroundTruthIncident


@dataclass(frozen=True)
class ChaosInjectionOutput:
    """Artifacts produced by a Chaos scenario prior to committing incident-active."""

    ground_truth: GroundTruthIncident
    hidden_suite_files: dict[str, str]


class ChaosScenario(Protocol):
    """Pluggable interface for role-track defect injection scenarios."""

    track: RoleTrack

    def inject(self, session_id: str, repo_dir: Path) -> ChaosInjectionOutput:
        """Mutate repo_dir with 1-2 non-syntax defects and return Plane A ground truth."""
        ...
