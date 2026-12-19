"""Antigravity Coding Agent / Harness abstraction for codebase comprehension & defect injection."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.chaos.base import ChaosInjectionOutput
from app.chaos.custom_repo import (
    build_arbitrary_repo_output,
    is_curated_template_repo,
    tailor_output_for_organizer,
)
from app.chaos.scenarios.registry import ScenarioRegistry, build_default_registry
from app.config import Settings
from app.logging_utils import get_logger
from app.schemas.common import RoleTrack, TaskType

logger = get_logger("chaos.antigravity_harness", plane="PLANE_A")


class ChaosAgentBackend(Protocol):
    """Protocol for any pluggable Chaos Agent backend (Antigravity live vs deterministic)."""

    def analyze_and_inject(
        self,
        *,
        session_id: str,
        role_track: RoleTrack,
        repo_dir: Path,
        task_type: TaskType = "BUG_FIX",
        custom_instructions: str = "",
    ) -> ChaosInjectionOutput:
        ...


class AntigravityChaosHarness:
    """Inspects a repository and injects domain-authentic non-syntax defects.

    Uses the pluggable ScenarioRegistry for curated fast-boot templates, supports
    greenfield/EMPTY_PROJECT scaffolding, and handles arbitrary local/GitHub
    repositories cleanly while keeping all Plane A artifacts strictly isolated.
    """

    def __init__(
        self,
        settings: Settings,
        registry: ScenarioRegistry | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry or build_default_registry()

    def inspect_repo_summary(self, repo_dir: Path, max_files: int = 50) -> list[str]:
        """Collect relative file paths inside repo_dir for architectural comprehension."""
        files: list[str] = []
        for path in sorted(repo_dir.rglob("*")):
            if not path.is_file() or ".git" in path.parts:
                continue
            files.append(path.relative_to(repo_dir).as_posix())
            if len(files) >= max_files:
                break
        return files

    def analyze_and_inject(
        self,
        *,
        session_id: str,
        role_track: RoleTrack,
        repo_dir: Path,
        task_type: TaskType = "BUG_FIX",
        custom_instructions: str = "",
    ) -> ChaosInjectionOutput:
        """Analyze repo structure and execute track-appropriate defect injection or scaffolding."""
        discovered_files = self.inspect_repo_summary(repo_dir)
        logger.info(
            "Antigravity harness inspected %d files for track=%s task_type=%s",
            len(discovered_files),
            role_track,
            task_type,
            extra={"session_id": session_id},
        )

        if is_curated_template_repo(role_track, repo_dir):
            scenario = self.registry.get(role_track)
            output = scenario.inject(session_id=session_id, repo_dir=repo_dir)
            return tailor_output_for_organizer(
                output,
                task_type=task_type,
                custom_instructions=custom_instructions,
            )

        if task_type == "NEW_PROJECT" and set(discovered_files).issubset({"README.md", ".gitignore"}):
            scenario = self.registry.get("greenfield")
            output = scenario.inject(session_id=session_id, repo_dir=repo_dir)
            return tailor_output_for_organizer(
                output,
                task_type=task_type,
                custom_instructions=custom_instructions,
            )

        return build_arbitrary_repo_output(
            session_id=session_id,
            role_track=role_track,
            discovered_files=discovered_files,
            task_type=task_type,
            custom_instructions=custom_instructions,
        )
