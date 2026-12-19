"""JWT authentication and tenant identity extraction."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt

SECRET_KEY = "vault-signing-secret-demo-key-32-bytes!"
ALLOWED_ALGORITHMS = ["HS256"]


class AuthError(Exception):
    """Raised when a bearer token is invalid, expired, or uses a disallowed algorithm."""


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: str


def issue_token(user_id: str, tenant_id: str, role: str = "member", ttl_seconds: int = 300) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm="HS256")


def verify_token(token: str) -> Principal:
    try:
        claims = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=ALLOWED_ALGORITHMS,
            options={"verify_exp": True, "require": ["sub", "tenant_id", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError(f"Invalid or expired token: {exc}") from exc

    return Principal(
        user_id=str(claims["sub"]),
        tenant_id=str(claims["tenant_id"]),
        role=str(claims.get("role", "member")),
    )
