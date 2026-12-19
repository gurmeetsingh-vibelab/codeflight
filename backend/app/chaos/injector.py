"""Plane A Chaos Injection Orchestrator enforcing Two-Plane isolation and zero syntax errors."""

from __future__ import annotations

import inspect
import os
from dataclasses import dataclass
from pathlib import Path

from app.chaos.antigravity_harness import AntigravityChaosHarness, ChaosAgentBackend
from app.chaos.syntax_guard import verify_repository_parses_cleanly
from app.config import Settings
from app.ingestion.git_ops import commit_checkpoint
from app.logging_utils import get_logger
from app.schemas.common import RoleTrack, TaskType
from app.schemas.incident import GroundTruthIncident

logger = get_logger("chaos.injector", plane="PLANE_A")


class IsolationViolationError(RuntimeError):
    """Raised if Plane A ground-truth storage ever overlaps Plane B workspace."""


@dataclass(frozen=True)
class ProvisionedIncident:
    """Result of committing incident-active and writing isolated Plane A artifacts."""

    incident_commit_sha: str
    ground_truth: GroundTruthIncident
    ground_truth_json_path: Path
    hidden_suite_dir: Path


def _assert_plane_isolation(ground_truth_dir: Path, workspace_repo_dir: Path) -> None:
    """Fail-closed assertion guaranteeing Plane A artifacts never land inside Plane B."""
    gt = ground_truth_dir.resolve()
    ws = workspace_repo_dir.resolve()
    if gt == ws or gt.is_relative_to(ws) or ws.is_relative_to(gt):
        raise IsolationViolationError(
            f"Two-Plane isolation violated: ground_truth={gt} overlaps workspace={ws}"
        )


def inject_incident(
    *,
    session_id: str,
    role_track: RoleTrack,
    workspace_repo_dir: Path,
    settings: Settings,
    harness: ChaosAgentBackend | None = None,
    task_type: TaskType = "BUG_FIX",
    custom_instructions: str = "",
) -> ProvisionedIncident:
    """Inject realistic defects, verify clean parsing, commit incident-active, and persist Plane A ground truth."""
    ground_truth_dir = settings.ground_truth_dir(session_id)
    _assert_plane_isolation(ground_truth_dir, workspace_repo_dir)

    active_harness = harness or AntigravityChaosHarness(settings=settings)
    sig = inspect.signature(active_harness.analyze_and_inject)
    kwargs: dict[str, object] = {
        "session_id": session_id,
        "role_track": role_track,
        "repo_dir": workspace_repo_dir,
    }
    if "task_type" in sig.parameters:
        kwargs["task_type"] = task_type
    if "custom_instructions" in sig.parameters:
        kwargs["custom_instructions"] = custom_instructions
    output = active_harness.analyze_and_inject(**kwargs)  # type: ignore[arg-type]

    # Non-Negotiable Invariant: Injected bugs must NEVER be trivial syntax errors
    verify_repository_parses_cleanly(workspace_repo_dir)

    incident_sha = commit_checkpoint(workspace_repo_dir, message="incident-active")

    # Persist Plane A ground truth & hidden verification suite strictly outside Plane B
    hidden_suite_dir = ground_truth_dir / "hidden_verification_suite"
    hidden_suite_dir.mkdir(parents=True, exist_ok=True)

    gt_json_path = ground_truth_dir / "GroundTruthIncident.json"
    gt_json_path.write_text(
        output.ground_truth.model_dump_json(indent=2),
        encoding="utf-8",
    )

    for rel_name, content in output.hidden_suite_files.items():
        target = (hidden_suite_dir / rel_name).resolve()
        if not target.is_relative_to(hidden_suite_dir.resolve()):
            raise IsolationViolationError(f"Invalid hidden suite filename: {rel_name!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    # Tighten POSIX permissions where supported (Linux/Cloud Run)
    if os.name == "posix":
        os.chmod(ground_truth_dir, 0o700)

    logger.info(
        "Committed incident-active %s and wrote Plane A ground truth to %s",
        incident_sha[:8],
        gt_json_path,
        extra={"session_id": session_id},
    )
    return ProvisionedIncident(
        incident_commit_sha=incident_sha,
        ground_truth=output.ground_truth,
        ground_truth_json_path=gt_json_path,
        hidden_suite_dir=hidden_suite_dir,
    )
