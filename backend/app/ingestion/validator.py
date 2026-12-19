"""Strict input validation for GitHub URLs, templates, and local directories."""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from urllib.parse import urlparse

from app.schemas.session import GITHUB_URL_PATTERN

FORBIDDEN_SHELL_TOKENS = (";", "&&", "||", "|", "`", "$(", "\n", "\r", "\x00")
VALID_TEMPLATE_TRACKS = {"sde", "devops", "security", "qa", "mlops", "aiops", "greenfield"}


class ValidationError(ValueError):
    """Raised when an ingestion source fails security or format validation."""


def validate_github_url(url: str) -> str:
    """Allowlist public HTTPS GitHub repository URLs and block injection/SSRF."""
    cleaned = url.strip()
    for token in FORBIDDEN_SHELL_TOKENS:
        if token in cleaned:
            raise ValidationError(f"Disallowed shell metacharacter in URL: {token!r}")

    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ValidationError("Only https:// GitHub repository URLs are permitted")
    if parsed.hostname != "github.com":
        raise ValidationError("Only github.com hosts are permitted")
    if parsed.username or parsed.password or parsed.port is not None:
        raise ValidationError("Embedded credentials or custom ports are not permitted")

    # Reject IP literals or metadata host tricks defensively
    try:
        ipaddress.ip_address(parsed.hostname or "")
        raise ValidationError("Direct IP targets are not permitted")
    except ValueError:
        pass

    if not GITHUB_URL_PATTERN.match(cleaned):
        raise ValidationError(
            "URL must strictly match https://github.com/<owner>/<repo>[.git]"
        )
    if ".." in parsed.path:
        raise ValidationError("Path traversal segments are not permitted in URL")
    return cleaned


def validate_template_ref(template_ref: str, templates_root: Path) -> Path:
    """Resolve and verify a curated starter template directory."""
    name = template_ref.strip().lower()
    if name not in VALID_TEMPLATE_TRACKS or not re.fullmatch(r"[a-z0-9_-]+", name):
        raise ValidationError(f"Unknown starter template: {template_ref!r}")
    root = templates_root.resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(root) or not target.is_dir():
        raise ValidationError(f"Starter template directory not found: {name}")
    return target


def validate_local_directory(local_path: str, allowed_roots: list[str]) -> Path:
    """Validate a local directory source against allowed root boundaries."""
    candidate = Path(local_path).expanduser().resolve()
    if not candidate.exists() or not candidate.is_dir():
        raise ValidationError(f"Local repository directory does not exist: {local_path}")
    if allowed_roots:
        resolved_roots = [Path(r).expanduser().resolve() for r in allowed_roots]
        if not any(candidate.is_relative_to(r) for r in resolved_roots):
            raise ValidationError("Local directory is outside allowed ingestion roots")
    return candidate
