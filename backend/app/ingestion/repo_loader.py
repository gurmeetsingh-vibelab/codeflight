"""Repository ingestion orchestrator supporting TEMPLATE, GITHUB_URL, LOCAL_DIR, EMPTY_PROJECT, and UPLOADED_FOLDER."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from app.config import Settings
from app.ingestion.git_ops import initialize_clean_baseline, remove_tree_safely
from app.ingestion.validator import (
    validate_github_url,
    validate_local_directory,
    validate_template_ref,
)
from app.logging_utils import get_logger
from app.schemas.common import RepoSourceType

logger = get_logger("ingestion.repo_loader", plane="PLANE_A")

EMPTY_PROJECT_README = """# New Project Workspace

Clean greenfield workspace provisioned by CodeFlight.
Review the Problem statement and Instructions panel to implement your solution and unit tests.
"""

EMPTY_PROJECT_GITIGNORE = """__pycache__/
*.py[cod]
.pytest_cache/
.venv/
node_modules/
.env
"""


class IngestionError(RuntimeError):
    """Raised when repository ingestion into Plane B fails."""


def _copy_tree_safely(src: Path, dst: Path) -> None:
    """Copy source files into destination workspace without following external symlinks."""
    if dst.exists():
        remove_tree_safely(dst)
    shutil.copytree(
        src,
        dst,
        symlinks=False,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"),
    )


def _initialize_empty_project(dst: Path) -> None:
    """Create a clean empty project workspace with minimal README.md and .gitignore."""
    if dst.exists():
        remove_tree_safely(dst)
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "README.md").write_text(EMPTY_PROJECT_README, encoding="utf-8")
    (dst / ".gitignore").write_text(EMPTY_PROJECT_GITIGNORE, encoding="utf-8")


SAFE_GIT_CLONE_ENV_VARS = (
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "SSL_CERT_FILE",
    "REQUESTS_CA_BUNDLE",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
)


def build_safe_git_clone_env() -> dict[str, str]:
    """Build an allowlisted OS environment for git clone without leaking Plane A secrets.

    Preserves Windows DNS/WinSock variables (SYSTEMROOT, WINDIR, TEMP, USERPROFILE, etc.)
    and proxy/TLS settings while strictly excluding GEMINI_API_KEY, ANTIGRAVITY_API_KEY,
    and other Plane A credentials.
    """
    env: dict[str, str] = {}
    for key in SAFE_GIT_CLONE_ENV_VARS:
        value = os.environ.get(key)
        if value is not None:
            env[key] = value
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


def _shallow_clone_github(url: str, dst: Path, timeout_seconds: int) -> None:
    """Perform a shallow clone (--depth 1) with shell=False and credential prompts disabled."""
    if dst.exists():
        remove_tree_safely(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["git", "clone", "--depth", "1", "--single-branch", url, str(dst)],
        capture_output=True,
        text=True,
        shell=False,
        timeout=timeout_seconds,
        env=build_safe_git_clone_env(),
        check=False,
    )
    if result.returncode != 0:
        raise IngestionError(f"GitHub shallow clone failed: {result.stderr.strip()}")


def ingest_into_directory(
    *,
    target_dir: Path,
    source_type: RepoSourceType,
    source_ref: str,
    settings: Settings,
) -> str:
    """Ingest a repository into target_dir and commit `baseline-clean`, returning baseline SHA."""
    target_dir.parent.mkdir(parents=True, exist_ok=True)

    if source_type == "TEMPLATE":
        template_dir = validate_template_ref(source_ref, settings.templates_root)
        _copy_tree_safely(template_dir, target_dir)
    elif source_type == "LOCAL_DIR":
        local_dir = validate_local_directory(source_ref, settings.allowed_local_roots)
        _copy_tree_safely(local_dir, target_dir)
    elif source_type == "GITHUB_URL":
        sanitized_url = validate_github_url(source_ref)
        _shallow_clone_github(sanitized_url, target_dir, settings.git_clone_timeout_seconds)
    elif source_type == "EMPTY_PROJECT":
        _initialize_empty_project(target_dir)
    elif source_type == "UPLOADED_FOLDER":
        staged_candidate = Path(source_ref) if source_ref and source_ref != "uploaded" else None
        if staged_candidate and staged_candidate.is_dir():
            resolved_candidate = staged_candidate.resolve()
            assessments_root = (settings.plane_a_root / "assessments").resolve()
            if resolved_candidate.is_relative_to(assessments_root):
                _copy_tree_safely(resolved_candidate, target_dir)
            else:
                _initialize_empty_project(target_dir)
        else:
            _initialize_empty_project(target_dir)
    else:
        raise IngestionError(f"Unsupported repository source type: {source_type}")

    return initialize_clean_baseline(target_dir)


def ingest_repository(
    *,
    session_id: str,
    source_type: RepoSourceType,
    source_ref: str,
    settings: Settings,
) -> tuple[Path, str]:
    """Ingest a repository into Plane B and commit `baseline-clean`.

    Returns:
        Tuple of (workspace_repo_path, baseline_commit_sha).
    """
    workspace_repo = settings.workspace_repo_dir(session_id)
    baseline_sha = ingest_into_directory(
        target_dir=workspace_repo,
        source_type=source_type,
        source_ref=source_ref,
        settings=settings,
    )
    logger.info(
        "Ingested %s (%s) -> baseline-clean %s",
        source_type,
        source_ref or "empty",
        baseline_sha[:8],
        extra={"session_id": session_id},
    )
    return workspace_repo, baseline_sha
