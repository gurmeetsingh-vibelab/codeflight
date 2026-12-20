"""Resilient Google GenAI client factory with automatic AQ/Vertex Express & model fallback.

Handles both:
- Standard Google AI Studio keys (`AIza...` or `AQ...` with `vertexai=False`)
- Google Cloud / Vertex AI Express Mode keys (`AQ...` requiring `vertexai=True`)
- Automatic fallback across model IDs (`gemini-3.5-flash` / `gemini-3.8-flash` / `gemini-2.5-flash` / `gemini-2.0-flash`)
  when a specific model ID returns `NOT_FOUND` on a given key/project tier.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from typing import Any, TypeVar

from app.logging_utils import get_logger

logger = get_logger("adk.genai_client", plane="PLANE_A")

T = TypeVar("T")

# Cache working auth mode (vertexai=True vs False) per key fingerprint to avoid double calls
_KEY_VERTEX_MODE_CACHE: dict[str, bool] = {}

DEFAULT_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-2.0-flash",
)

_AUTH_ERROR_MARKERS = (
    "UNAUTHENTICATED",
    "API_KEY_INVALID",
    "API key not valid",
    "ACCESS_TOKEN_TYPE_UNSUPPORTED",
    "INVALID_ARGUMENT",
    "401",
    "PERMISSION_DENIED",
    "403",
)


def _key_fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.strip().encode("utf-8")).hexdigest()[:16]


def candidate_model_chain(requested_model: str, *, extra_fallbacks: tuple[str, ...] = ()) -> list[str]:
    """Return deduplicated ordered model fallback list starting with requested_model."""
    ordered: list[str] = []
    for candidate in (requested_model.strip(), *extra_fallbacks, *DEFAULT_FALLBACK_MODELS):
        if candidate and candidate not in ordered:
            ordered.append(candidate)
    return ordered


def _should_try_vertex_mode(api_key: str) -> list[bool]:
    """Return ordered list of `vertexai` flags to try for this API key."""
    env_flag = (os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") or "").strip().lower()
    if env_flag in {"1", "true", "yes"}:
        return [True, False]
    if env_flag in {"0", "false", "no"}:
        return [False, True]

    fp = _key_fingerprint(api_key)
    cached = _KEY_VERTEX_MODE_CACHE.get(fp)
    if cached is not None:
        return [cached, not cached]

    # Try standard Gemini API first; for AQ. keys, seamlessly fall back to Vertex AI Express Mode.
    if api_key.strip().startswith("AQ."):
        return [False, True]
    return [False]


def _is_auth_mode_error(exc: Exception) -> bool:
    msg = str(exc)
    return any(marker in msg for marker in _AUTH_ERROR_MARKERS)


def _is_transient_overload(exc: Exception) -> bool:
    msg = str(exc)
    return any(
        marker in msg
        for marker in ("503", "UNAVAILABLE", "overloaded", "high demand", "429", "RESOURCE_EXHAUSTED")
    )


def _is_model_not_found(exc: Exception) -> bool:
    msg = str(exc)
    return "NOT_FOUND" in msg or "404" in msg or "not found" in msg.lower()


def create_genai_client(api_key: str, *, vertexai: bool | None = None) -> Any:
    """Instantiate google.genai.Client respecting cached Vertex AI Express detection."""
    from google import genai  # type: ignore[import-untyped]

    cleaned = api_key.strip()
    if vertexai is None:
        fp = _key_fingerprint(cleaned)
        if fp in _KEY_VERTEX_MODE_CACHE:
            vertexai = _KEY_VERTEX_MODE_CACHE[fp]
        else:
            env_flag = (os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") or "").strip().lower()
            vertexai = env_flag in {"1", "true", "yes"}

    if vertexai:
        return genai.Client(vertexai=True, api_key=cleaned)
    return genai.Client(api_key=cleaned)


def run_with_resilient_genai(
    *,
    api_key: str,
    requested_model: str,
    call_fn: Callable[[Any, str], T],
    extra_fallbacks: tuple[str, ...] = (),
    on_model_fallback: Callable[[str, str], None] | None = None,
) -> tuple[T, str, bool]:
    """Execute `call_fn(client, model)` with automatic AQ/Vertex Express & model fallback.

    Returns `(result, resolved_model, used_vertexai)`.
    """
    cleaned_key = api_key.strip()
    fp = _key_fingerprint(cleaned_key)
    modes = _should_try_vertex_mode(cleaned_key)
    models = candidate_model_chain(requested_model, extra_fallbacks=extra_fallbacks)

    last_exc: Exception | None = None
    for vertex_mode in modes:
        client = create_genai_client(cleaned_key, vertexai=vertex_mode)
        auth_failed_for_mode = False
        for idx, model_id in enumerate(models):
            try:
                result = call_fn(client, model_id)
                _KEY_VERTEX_MODE_CACHE[fp] = vertex_mode
                if vertex_mode and os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") != "TRUE":
                    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
                return result, model_id, vertex_mode
            except Exception as exc:
                last_exc = exc
                if _is_model_not_found(exc) or _is_transient_overload(exc):
                    reason = "unavailable" if _is_model_not_found(exc) else "overloaded (503/429)"
                    logger.info(
                        "Gemini model '%s' %s (vertexai=%s); trying next fallback",
                        model_id,
                        reason,
                        vertex_mode,
                    )
                    if on_model_fallback is not None and idx + 1 < len(models):
                        on_model_fallback(model_id, models[idx + 1])
                    continue
                if _is_auth_mode_error(exc) and len(modes) > 1:
                    logger.info(
                        "Gemini auth mode vertexai=%s rejected key; switching mode: %s",
                        vertex_mode,
                        exc,
                    )
                    auth_failed_for_mode = True
                    break
                raise
        if not auth_failed_for_mode and last_exc is not None:
            # All models returned NOT_FOUND in this mode; try alternate mode if available
            continue

    assert last_exc is not None
    raise last_exc


def probe_live_gemini(api_key: str | None, model: str) -> dict[str, Any]:
    """Run a tiny live connectivity probe returning secret-safe diagnostics."""
    if not api_key or not api_key.strip():
        return {"ok": False, "error": "GEMINI_API_KEY not configured"}
    try:
        from google.genai import types  # type: ignore[import-untyped]

        def _ping(client: Any, target_model: str) -> str:
            resp = client.models.generate_content(
                model=target_model,
                contents="Reply with OK",
                config=types.GenerateContentConfig(max_output_tokens=8, temperature=0.0),
            )
            return (resp.text or "").strip()

        reply, used_model, used_vertex = run_with_resilient_genai(
            api_key=api_key,
            requested_model=model,
            call_fn=_ping,
        )
        return {
            "ok": True,
            "resolved_model": used_model,
            "vertexai_express": used_vertex,
            "sample_reply": reply[:40],
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": str(exc)[:300],
        }
