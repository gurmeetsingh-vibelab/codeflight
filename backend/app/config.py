"""Centralized configuration for Plane A and Plane B boundaries."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Application settings loaded from environment variables (Cloud Run native)."""

    model_config = SettingsConfigDict(
        env_file=(".env", str(_PROJECT_ROOT_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CodeFlight"
    app_version: str = "0.1.0"
    port: int = Field(default=8080, alias="PORT")
    environment: Literal["local", "staging", "production"] = "local"
    internal_api_url: str | None = Field(default=None, alias="BUGFORGE_INTERNAL_API_URL")

    # Persistence backend selection (local SQLite+JSON vs GCP Firestore+GCS)
    persistence_backend: Literal["local", "gcp"] = "local"
    sqlite_db_path: Path = Path("./data/bugforge.db")
    gcp_project_id: str | None = Field(default=None, alias="GCP_PROJECT_ID")
    gcs_artifacts_bucket: str | None = Field(default=None, alias="GCS_ARTIFACTS_BUCKET")

    # Strict Two-Plane filesystem roots (Plane A MUST remain outside Plane B)
    plane_a_root: Path = Path("./data/control")
    plane_b_root: Path = Path("./data/workspaces")
    templates_root: Path = Path("./templates")
    frontend_dist_dir: Path | None = Field(default=None, alias="FRONTEND_DIST_DIR")

    # Ingestion guardrails
    max_repo_size_mb: int = 100
    git_clone_timeout_seconds: int = 60
    allowed_local_roots: list[str] = Field(default_factory=list)

    # Plane A-only AI/ADK credentials (NEVER propagated to Plane B PTY env)
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    )
    antigravity_api_key: str | None = Field(default=None, alias="ANTIGRAVITY_API_KEY")
    adk_default_model: str = "gemini-3.5-flash"

    @property
    def public_api_base_url(self) -> str:
        """Internal/public API base URL exposed to Plane B PTYs for the Sandbox Gemini proxy."""
        if self.internal_api_url and self.internal_api_url.strip():
            return self.internal_api_url.strip().rstrip("/")
        return f"http://127.0.0.1:{self.port}"

    def control_session_dir(self, session_id: str) -> Path:
        """Plane A directory for a session's hidden ground truth & verification suite."""
        return (self.plane_a_root / session_id).resolve()

    def ground_truth_dir(self, session_id: str) -> Path:
        """Plane A directory holding GroundTruthIncident.json and hidden_verification_suite/."""
        return (self.control_session_dir(session_id) / "ground_truth").resolve()

    def workspace_session_dir(self, session_id: str) -> Path:
        """Plane B root directory for a candidate session."""
        return (self.plane_b_root / session_id).resolve()

    def workspace_repo_dir(self, session_id: str) -> Path:
        """Plane B jailed repository path accessible to the candidate."""
        return (self.workspace_session_dir(session_id) / "repo").resolve()


def get_settings() -> Settings:
    """Factory returning current settings instance (easily overridden in tests)."""
    return Settings()
