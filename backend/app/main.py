"""FastAPI application factory for BugForge Enterprise (Cloud Run native PORT=8080)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.adk import sync_google_api_key_env
from app.api import (
    coach,
    evaluation,
    harness,
    health,
    multimodal,
    organizer,
    organizer_terminal,
    organizer_workspace,
    sandbox_ai,
    sessions,
    terminal,
    voice_live,
    workspace,
)
from app.config import Settings, get_settings
from app.harness import CandidateAiHarness
from app.middleware import EvalModeGuardMiddleware
from app.persistence import create_repository
from app.telemetry import TelemetryCollector
from app.terminal import TerminalRegistry


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers on every response (Cloud Run production hardening)."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create a configured, modular BugForge FastAPI application."""
    active_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        sync_google_api_key_env(active_settings)
        repo = create_repository(active_settings)
        await repo.initialize()
        app.state.settings = active_settings
        app.state.repository = repo
        app.state.telemetry = TelemetryCollector(repo)
        app.state.ai_harness = CandidateAiHarness(active_settings)
        app.state.terminals = TerminalRegistry()
        try:
            yield
        finally:
            await app.state.terminals.close_all()

    app = FastAPI(
        title=active_settings.app_name,
        version=active_settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(EvalModeGuardMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    app.include_router(health.router)
    app.include_router(organizer.router)
    app.include_router(organizer_workspace.router)
    app.include_router(organizer_terminal.router)
    app.include_router(multimodal.router)
    app.include_router(sessions.router)
    app.include_router(workspace.router)
    app.include_router(harness.router)
    app.include_router(sandbox_ai.router)
    app.include_router(coach.router)
    app.include_router(evaluation.router)
    app.include_router(terminal.router)
    app.include_router(voice_live.router)

    _mount_frontend_spa(app, active_settings.frontend_dist_dir)

    return app


_RESERVED_SPA_PREFIXES = ("api", "ws", "health", "ready", "docs", "redoc", "openapi.json")


def _mount_frontend_spa(app: FastAPI, dist_dir: Path | None) -> None:
    """Optionally serve built React SPA assets for unified single-service Cloud Run deployments."""
    if dist_dir is None:
        return
    resolved_dist = dist_dir.resolve()
    index_html = resolved_dist / "index.html"
    if not index_html.is_file():
        return

    assets_dir = resolved_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/", include_in_schema=False)
    async def serve_spa_root() -> FileResponse:
        return FileResponse(index_html)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa_fallback(full_path: str) -> FileResponse:
        first_segment = full_path.split("/", 1)[0]
        if first_segment in _RESERVED_SPA_PREFIXES:
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = (resolved_dist / full_path).resolve()
        if candidate.is_relative_to(resolved_dist) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_html)


app = create_app()
