"""Chaos & Defect Injection Engine (Plane A)."""

from app.chaos.antigravity_harness import AntigravityChaosHarness, ChaosAgentBackend
from app.chaos.base import ChaosInjectionOutput, ChaosScenario
from app.chaos.injector import (
    IsolationViolationError,
    ProvisionedIncident,
    inject_incident,
)
from app.chaos.scenarios.registry import ScenarioRegistry, build_default_registry
from app.chaos.syntax_guard import SyntaxGuardError, verify_repository_parses_cleanly

__all__ = [
    "AntigravityChaosHarness",
    "ChaosAgentBackend",
    "ChaosInjectionOutput",
    "ChaosScenario",
    "IsolationViolationError",
    "ProvisionedIncident",
    "ScenarioRegistry",
    "SyntaxGuardError",
    "build_default_registry",
    "inject_incident",
    "verify_repository_parses_cleanly",
]
