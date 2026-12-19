"""Repository ingestion, URL sanitization, and git checkpoint operations."""

from app.ingestion.git_ops import (
    GitOperationError,
    commit_checkpoint,
    copy_git_repo_safely,
    get_commit_diff,
    get_commit_sha,
    get_unified_diff,
    has_uncommitted_changes,
    initialize_clean_baseline,
    remove_tree_safely,
    reset_to_baseline_commit,
)
from app.ingestion.repo_loader import (
    IngestionError,
    build_safe_git_clone_env,
    ingest_into_directory,
    ingest_repository,
)
from app.ingestion.validator import (
    ValidationError,
    validate_github_url,
    validate_local_directory,
    validate_template_ref,
)

__all__ = [
    "GitOperationError",
    "IngestionError",
    "ValidationError",
    "build_safe_git_clone_env",
    "commit_checkpoint",
    "copy_git_repo_safely",
    "get_commit_diff",
    "get_commit_sha",
    "get_unified_diff",
    "has_uncommitted_changes",
    "ingest_into_directory",
    "ingest_repository",
    "initialize_clean_baseline",
    "remove_tree_safely",
    "reset_to_baseline_commit",
    "validate_github_url",
    "validate_local_directory",
    "validate_template_ref",
]
