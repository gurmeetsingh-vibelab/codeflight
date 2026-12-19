"""In-memory versioned model artifact registry supporting canary/active promotion."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelArtifact:
    """Immutable trained linear-logistic anomaly scoring model artifact."""

    version: str
    weights: dict[str, float]
    bias: float
    feature_means: dict[str, float]
    feature_stds: dict[str, float]


class ModelRegistry:
    """Tracks registered model artifacts and the currently promoted active version."""

    def __init__(self, initial_artifacts: list[ModelArtifact] | None = None) -> None:
        self._artifacts: dict[str, ModelArtifact] = {}
        self.active_version: str | None = None
        for artifact in initial_artifacts or []:
            self.register(artifact, activate=self.active_version is None)

    def register(self, artifact: ModelArtifact, *, activate: bool = False) -> None:
        """Store a model artifact and optionally mark it active."""
        self._artifacts[artifact.version] = artifact
        if activate or self.active_version is None:
            self.active_version = artifact.version

    def promote(self, version: str) -> ModelArtifact:
        """Promote an existing artifact version to active serving."""
        if version not in self._artifacts:
            raise KeyError(f"Unknown model version: {version}")
        self.active_version = version
        return self._artifacts[version]

    def get_active(self) -> ModelArtifact:
        """Return the currently promoted active ModelArtifact."""
        if self.active_version is None or self.active_version not in self._artifacts:
            raise RuntimeError("No active model artifact registered")
        return self._artifacts[self.active_version]
