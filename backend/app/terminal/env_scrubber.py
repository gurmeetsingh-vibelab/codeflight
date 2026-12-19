"""Allowlist-only environment builder scrubbing all Plane A secrets from Plane B PTYs."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from app.config import get_settings

if TYPE_CHECKING:
    from app.config import Settings

SAFE_POSIX_VARS = ("PATH", "LANG", "LC_ALL")
SAFE_WINDOWS_VARS = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP")


def _prepend_python_bin_to_path(existing_path: str) -> str:
    """Prepend the active Python interpreter's bin/Scripts directory onto PATH."""
    py_bin_dir = str(Path(sys.executable).parent)
    parts = [entry for entry in existing_path.split(os.pathsep) if entry]
    if not py_bin_dir:
        return os.pathsep.join(parts)
    norm_py = os.path.normcase(py_bin_dir)
    deduped = [entry for entry in parts if os.path.normcase(entry) != norm_py]
    return os.pathsep.join([py_bin_dir, *deduped])


def build_scrubbed_pty_env(
    workspace_repo: Path,
    session_id: str,
    api_base_url: str | None = None,
    settings: Settings | None = None,
    candidate_api_key: str | None = None,
) -> dict[str, str]:
    """Return a minimal, secret-free environment dict for candidate terminal processes.

    Guarantees GEMINI_API_KEY, ANTIGRAVITY_API_KEY, GOOGLE_API_KEY, DB secrets,
    and PLANE_A_* variables are NEVER visible in the candidate's shell.
    Exposes ONLY a session-scoped Plane B Gemini Proxy URL (and optional
    CANDIDATE_GEMINI_API_KEY when sandbox API access is enabled) so candidates can
    write and run custom Gemini/agentic workflow scripts safely.
    """
    resolved_base = (
        api_base_url.rstrip("/")
        if api_base_url
        else (settings or get_settings()).public_api_base_url
    )
    env: dict[str, str] = {
        "TERM": "xterm-256color",
        "HOME": str(workspace_repo),
        "BUGFORGE_SESSION": session_id,
        "BUGFORGE_PLANE": "PLANE_B",
        "BUGFORGE_GEMINI_ENDPOINT": f"{resolved_base}/api/v1/sessions/{session_id}/sandbox/gemini",
        "BUGFORGE_SANDBOX_INFO_ENDPOINT": f"{resolved_base}/api/v1/sessions/{session_id}/sandbox/info",
        "PYTHONPATH": str(workspace_repo),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
    }
    if candidate_api_key and candidate_api_key.strip():
        cleaned_cand_key = candidate_api_key.strip()
        # Defense-in-depth: NEVER export raw upstream Google/Gemini API keys into Plane B PTYs.
        # Only opaque per-session proxy tokens (`bf_cand_...`) are allowed in candidate terminals.
        if cleaned_cand_key.startswith("bf_cand_"):
            env["CANDIDATE_GEMINI_API_KEY"] = cleaned_cand_key
    safe_keys = SAFE_WINDOWS_VARS if os.name == "nt" else SAFE_POSIX_VARS
    for key in safe_keys:
        if key in os.environ:
            env[key] = os.environ[key]
    env["PATH"] = _prepend_python_bin_to_path(env.get("PATH", ""))
    return env


def build_safe_subprocess_env(workspace_dir: Path) -> dict[str, str]:
    """Construct a secret-free allowlist environment for running tests on untrusted repos."""
    env: dict[str, str] = {
        "PYTHONPATH": str(workspace_dir),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(workspace_dir),
    }
    safe_keys = SAFE_WINDOWS_VARS if os.name == "nt" else SAFE_POSIX_VARS
    for key in safe_keys:
        if key in os.environ:
            env[key] = os.environ[key]
    env["PATH"] = _prepend_python_bin_to_path(env.get("PATH", ""))
    return env
