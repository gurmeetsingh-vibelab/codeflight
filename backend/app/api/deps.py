"""Shared FastAPI dependencies for Plane A/B state access."""

from __future__ import annotations

from fastapi import HTTPException, Request

from app.config import Settings
from app.harness import CandidateAiHarness
from app.persistence.base import SessionRepository
from app.schemas.session import SessionConfig
from app.telemetry import TelemetryCollector
from app.terminal import TerminalRegistry


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_repo(request: Request) -> SessionRepository:
    return request.app.state.repository


def get_collector(request: Request) -> TelemetryCollector:
    return request.app.state.telemetry


def get_ai_harness(request: Request) -> CandidateAiHarness:
    return request.app.state.ai_harness


def get_terminal_registry(request: Request) -> TerminalRegistry:
    return request.app.state.terminals


async def get_session_or_404(session_id: str, request: Request) -> SessionConfig:
    repo = get_repo(request)
    session = await repo.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return session
