"""Tests for .env GOOGLE_API_KEY auto-sync and secret-safe /api/v1/organizer/ai-status."""

from __future__ import annotations

import os
from pathlib import Path

from app.adk import get_ai_runtime_status, sync_google_api_key_env
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def _make_settings(tmp_path: Path, gemini_api_key: str | None) -> Settings:
    return Settings(
        _env_file=None,
        persistence_backend="local",
        sqlite_db_path=tmp_path / "ai_status.db",
        plane_a_root=tmp_path / "control",
        plane_b_root=tmp_path / "workspaces",
        templates_root=Path(__file__).resolve().parents[2] / "templates",
        gemini_api_key=gemini_api_key,
    )


def test_sync_google_api_key_env_and_alias_choices(monkeypatch, tmp_path: Path) -> None:
    orig_gemini = os.environ.get("GEMINI_API_KEY")
    orig_google = os.environ.get("GOOGLE_API_KEY")
    try:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

        # GOOGLE_API_KEY alone populates Settings.gemini_api_key via AliasChoices
        monkeypatch.setenv("GOOGLE_API_KEY", "AIza-test-google-key-123")
        loaded = Settings(_env_file=None)
        assert loaded.gemini_api_key == "AIza-test-google-key-123"

        # sync_google_api_key_env mirrors Settings.gemini_api_key into GOOGLE_API_KEY & GEMINI_API_KEY
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
        s = _make_settings(tmp_path, gemini_api_key="AIza-synced-key-456")
        synced = sync_google_api_key_env(s)
        assert synced == "AIza-synced-key-456"
        assert os.environ["GOOGLE_API_KEY"] == "AIza-synced-key-456"
        assert os.environ["GEMINI_API_KEY"] == "AIza-synced-key-456"
    finally:
        if orig_gemini is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = orig_gemini
        if orig_google is None:
            os.environ.pop("GOOGLE_API_KEY", None)
        else:
            os.environ["GOOGLE_API_KEY"] = orig_google


def test_organizer_ai_status_endpoint_is_secret_safe(monkeypatch, tmp_path: Path) -> None:
    orig_gemini = os.environ.get("GEMINI_API_KEY")
    orig_google = os.environ.get("GOOGLE_API_KEY")
    try:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

        # 1. Offline mode (no key)
        offline_settings = _make_settings(tmp_path / "off", gemini_api_key=None)
        with TestClient(create_app(offline_settings)) as client:
            res = client.get("/api/v1/organizer/ai-status")
            assert res.status_code == 200
            body = res.json()
            assert body["mode"] == "offline_fallback"
            assert body["gemini_key_configured"] is False
            assert body["live_gemini_chat"] is False
            assert body["live_adk_jury"] is False

        # 2. Live key configured — status reflects live mode without leaking raw key
        secret = "AIzaSy-SUPER-SECRET-NEVER-LEAK-999"
        live_settings = _make_settings(tmp_path / "live", gemini_api_key=secret)
        with TestClient(create_app(live_settings)) as client:
            res = client.get("/api/v1/organizer/ai-status")
            assert res.status_code == 200
            assert secret not in res.text
            body = res.json()
            assert body["gemini_key_configured"] is True
            assert body["sdk_installed"]["google_genai"] is True
            assert body["sdk_installed"]["google_adk"] is True
            assert body["live_gemini_chat"] is True
            assert body["live_adk_jury"] is True
            assert body["mode"] == "live"

        # Also validate helper directly
        status = get_ai_runtime_status(live_settings)
        assert status["mode"] == "live"
    finally:
        if orig_gemini is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = orig_gemini
        if orig_google is None:
            os.environ.pop("GOOGLE_API_KEY", None)
        else:
            os.environ["GOOGLE_API_KEY"] = orig_google
