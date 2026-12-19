"""Repository factory selecting Local SQLite vs GCP Firestore/GCS backend."""

from __future__ import annotations

from app.config import Settings
from app.persistence.base import SessionRepository
from app.persistence.gcp_store import GcpRepository
from app.persistence.local_sqlite import LocalSqliteRepository


def create_repository(settings: Settings) -> SessionRepository:
    """Instantiate the configured persistence repository."""
    if settings.persistence_backend == "gcp":
        return GcpRepository(
            project_id=settings.gcp_project_id,
            bucket_name=settings.gcs_artifacts_bucket,
        )
    return LocalSqliteRepository(
        db_path=settings.sqlite_db_path,
        control_root=settings.plane_a_root,
    )
