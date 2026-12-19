"""Registry mapping RoleTrack -> ChaosScenario for clean plug-in extensibility."""

from __future__ import annotations

from app.chaos.base import ChaosScenario
from app.chaos.scenarios.aiops import AiopsChaosScenario
from app.chaos.scenarios.devops import DevOpsChaosScenario
from app.chaos.scenarios.greenfield import GreenfieldChaosScenario
from app.chaos.scenarios.mlops import MlopsChaosScenario
from app.chaos.scenarios.qa import QaChaosScenario
from app.chaos.scenarios.sde import SdeChaosScenario
from app.chaos.scenarios.security import SecurityChaosScenario
from app.schemas.common import RoleTrack


class ScenarioRegistry:
    """Extensible registry allowing new tracks/scenarios to be added or removed cleanly."""

    def __init__(self) -> None:
        self._scenarios: dict[RoleTrack, ChaosScenario] = {}

    def register(self, scenario: ChaosScenario) -> None:
        self._scenarios[scenario.track] = scenario

    def unregister(self, track: RoleTrack) -> None:
        self._scenarios.pop(track, None)

    def get(self, track: RoleTrack) -> ChaosScenario:
        if track not in self._scenarios:
            raise KeyError(f"No ChaosScenario registered for track: {track!r}")
        return self._scenarios[track]

    def list_tracks(self) -> list[RoleTrack]:
        return list(self._scenarios.keys())


def build_default_registry() -> ScenarioRegistry:
    """Return a registry pre-populated with all 7 BugForge engineering tracks."""
    registry = ScenarioRegistry()
    registry.register(SdeChaosScenario())
    registry.register(DevOpsChaosScenario())
    registry.register(SecurityChaosScenario())
    registry.register(QaChaosScenario())
    registry.register(MlopsChaosScenario())
    registry.register(AiopsChaosScenario())
    registry.register(GreenfieldChaosScenario())
    return registry
