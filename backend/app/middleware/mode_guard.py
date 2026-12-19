"""Strict EVAL_MODE HTTP 403 Forbidden middleware and session expiry guards."""

from __future__ import annotations

import re

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.schemas.common import utc_now
from app.schemas.session import SessionConfig

RESTRICTED_EVAL_PATH_PATTERN = re.compile(
    r"^/api/v1/sessions/(?P<session_id>[^/]+)/(?:coach(?:/.*)?|ground-truth)$"
)


class EvalModeGuardMiddleware(BaseHTTPMiddleware):
    """Fail-closed middleware rejecting hints, coach, observer-log, and ground-truth in EVAL_MODE."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        match = RESTRICTED_EVAL_PATH_PATTERN.match(request.url.path)
        if match:
            session_id = match.group("session_id")
            repo = getattr(request.app.state, "repository", None)
            if repo is None:
                return JSONResponse(
                    status_code=503,
                    content={"error": "REPOSITORY_UNAVAILABLE", "status_code": 503},
                )
            session = await repo.get_session(session_id)
            if session is not None and session.mode == "EVAL_MODE":
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": "EVAL_MODE_RESTRICTED",
                        "message": (
                            "Hints, Socratic coaching, live observer logs, and ground-truth "
                            "endpoints are strictly disabled in EVAL_MODE."
                        ),
                        "status_code": 403,
                    },
                )
        return await call_next(request)


def ensure_session_not_expired(session: SessionConfig) -> None:
    """Raise HTTP 410 Gone if a session was stopped, submitted, or passed its deadline."""
    if session.status in {"EXPIRED", "COMPLETED"}:
        raise HTTPException(
            status_code=410,
            detail={
                "error": "SESSION_CLOSED",
                "message": f"Session is already {session.status.lower()} and can no longer be modified.",
            },
        )
    if session.expires_at is not None and utc_now() > session.expires_at:
        raise HTTPException(
            status_code=410,
            detail={
                "error": "SESSION_EXPIRED",
                "message": "Session time limit has expired.",
            },
        )
