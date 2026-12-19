"""Cloud Run readiness / health check router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.adk import build_adk_jury_topology
from app.api.deps import get_app_settings
from app.chaos.antigravity_sdk import is_antigravity_sdk_available

router = APIRouter(tags=["system"])


@router.get("/health")
async def health_check(request: Request) -> dict[str, object]:
    """Liveness probe for Google Cloud Run and Docker healthchecks."""
    settings = get_app_settings(request)
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "persistence_backend": settings.persistence_backend,
        "antigravity_sdk_live": is_antigravity_sdk_available(settings),
        "adk_topology": build_adk_jury_topology(settings),
    }


@router.get("/ready")
async def readiness_check(request: Request) -> dict[str, object]:
    """Readiness probe verifying persistence initialization and Two-Plane roots."""
    settings = get_app_settings(request)
    repo = getattr(request.app.state, "repository", None)
    if repo is None:
        raise HTTPException(status_code=503, detail="Persistence repository not initialized")

    plane_a_root = settings.plane_a_root.resolve()
    plane_b_root = settings.plane_b_root.resolve()
    plane_a_root.mkdir(parents=True, exist_ok=True)
    plane_b_root.mkdir(parents=True, exist_ok=True)

    return {
        "status": "ready",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "persistence_backend": settings.persistence_backend,
        "planes_isolated": not (
            plane_a_root == plane_b_root
            or plane_a_root.is_relative_to(plane_b_root)
            or plane_b_root.is_relative_to(plane_a_root)
        ),
    }
