"""Resilient Google GenAI client factory with automatic AQ/Vertex Express, backoff & model discovery.

Handles:
- Standard Google AI Studio keys (`AIza...` or `AQ...` with `vertexai=False`)
- Google Cloud / Vertex AI Express Mode keys (`AQ...` requiring `vertexai=True`)
- Short exponential backoff retry on transient `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED`
  before switching models (so mid-turn demand spikes don't abandon a working coding session)
- Live discovery of available generative Gemini models via `client.models.list()` (cached 5 min)
"""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Callable
from typing import Any, TypeVar

from app.logging_utils import get_logger

logger = get_logger("adk.genai_client", plane="PLANE_A")

T = TypeVar("T")

# Cache working auth mode (vertexai=True vs False) per key fingerprint
_KEY_VERTEX_MODE_CACHE: dict[str, bool] = {}

# Cache discovered models per key fingerprint: (expires_monotonic, models_list)
_MODEL_LIST_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}
_MODEL_CACHE_TTL_SECONDS = 300.0

CURATED_MODELS: tuple[dict[str, str], ...] = (
    {"id": "gemini-4-neon", "label": "Gemini 4 Neon (Flagship Coding)", "tier": "coding"},
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash (Fast Coding)", "tier": "coding"},
    {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash (Balanced)", "tier": "balanced"},
    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash Lite (Fast Chat)", "tier": "lite"},
    {"id": "gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash Lite", "tier": "lite"},
    {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "tier": "coding"},
    {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "tier": "balanced"},
    {"id": "gemini-2.5-flash-lite", "label": "Gemini 2.5 Flash Lite", "tier": "lite"},
)

# Active models prioritized first so fallback doesn't waste hops on retired legacy models
DEFAULT_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-4-neon",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-pro",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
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


def candidate_model_chain(
    requested_model: str, *, extra_fallbacks: tuple[str, ...] = ()
) -> list[str]:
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
    retry_overload_backoff_seconds: float = 1.5,
) -> tuple[T, str, bool]:
    """Execute `call_fn(client, model)` with backoff retry, AQ/Vertex Express & model fallback.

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
            # Allow 1 short backoff retry on the SAME model for transient 503/429 spikes
            attempts = 0
            while True:
                attempts += 1
                try:
                    result = call_fn(client, model_id)
                    _KEY_VERTEX_MODE_CACHE[fp] = vertex_mode
                    if vertex_mode and os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") != "TRUE":
                        os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
                    return result, model_id, vertex_mode
                except Exception as exc:
                    last_exc = exc
                    if _is_transient_overload(exc) and attempts == 1 and retry_overload_backoff_seconds > 0:
                        logger.info(
                            "Gemini model '%s' hit transient 503/429; retrying once after %.1fs",
                            model_id,
                            retry_overload_backoff_seconds,
                        )
                        time.sleep(retry_overload_backoff_seconds)
                        continue
                    if _is_model_not_found(exc) or _is_transient_overload(exc):
                        reason = (
                            "not available (404)"
                            if _is_model_not_found(exc)
                            else "experiencing high demand (503/429)"
                        )
                        logger.info(
                            "Gemini model '%s' %s (vertexai=%s); trying next fallback",
                            model_id,
                            reason,
                            vertex_mode,
                        )
                        if on_model_fallback is not None and idx + 1 < len(models):
                            on_model_fallback(model_id, models[idx + 1])
                        break
                    if _is_auth_mode_error(exc) and len(modes) > 1:
                        logger.info(
                            "Gemini auth mode vertexai=%s rejected key; switching mode: %s",
                            vertex_mode,
                            exc,
                        )
                        auth_failed_for_mode = True
                        break
                    raise
            if auth_failed_for_mode:
                break
        if not auth_failed_for_mode and last_exc is not None:
            continue

    assert last_exc is not None
    raise last_exc


def list_available_gemini_models(api_key: str | None) -> dict[str, Any]:
    """Return live generative Gemini models available on this API key (with curated fallback)."""
    curated = [dict(item, live_verified=False) for item in CURATED_MODELS]
    if not api_key or not api_key.strip():
        return {
            "source": "curated_offline",
            "models": curated,
            "recommended_coding": "gemini-4-neon",
            "recommended_chat": "gemini-3.5-flash-lite",
        }

    cleaned = api_key.strip()
    fp = _key_fingerprint(cleaned)
    now = time.monotonic()
    cached = _MODEL_LIST_CACHE.get(fp)
    if cached and cached[0] > now:
        live_models = cached[1]
        return {
            "source": "live_api_cached",
            "models": live_models,
            "recommended_coding": _pick_recommended(live_models, ("gemini-4-neon", "gemini-3.8-flash", "gemini-2.5-pro", "gemini-3.5-flash", "gemini-2.5-flash")),
            "recommended_chat": _pick_recommended(live_models, ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-flash")),
        }

    discovered: list[dict[str, str]] = []
    seen: set[str] = set()
    for vertex_mode in _should_try_vertex_mode(cleaned):
        try:
            client = create_genai_client(cleaned, vertexai=vertex_mode)
            for m in client.models.list():
                raw_name = str(getattr(m, "name", "") or "")
                model_id = raw_name.removeprefix("models/").strip()
                if not model_id or not model_id.startswith("gemini-"):
                    continue
                if any(
                    skip in model_id.lower()
                    for skip in ("embedding", "imagen", "veo", "aqa", "tts", "audio", "live", "robotics", "computer-use")
                ):
                    continue
                supported = getattr(m, "supported_actions", None) or getattr(
                    m, "supported_generation_methods", None
                )
                if supported and not any("generateContent" in str(a) for a in supported):
                    continue
                if model_id in seen:
                    continue
                seen.add(model_id)
                display = str(getattr(m, "display_name", "") or model_id).strip()
                tier = (
                    "coding"
                    if any(k in model_id for k in ("neon", "pro", "3.8", "ultra"))
                    else ("lite" if "lite" in model_id else "balanced")
                )
                discovered.append({"id": model_id, "label": display, "tier": tier})
            if discovered:
                _KEY_VERTEX_MODE_CACHE[fp] = vertex_mode
                break
        except Exception as exc:  # noqa: BLE001
            logger.info("Live Gemini model listing failed (vertexai=%s): %s", vertex_mode, exc)

    if not discovered:
        return {
            "source": "curated_fallback",
            "models": curated,
            "recommended_coding": "gemini-4-neon",
            "recommended_chat": "gemini-3.5-flash-lite",
        }

    # Sort with newest / strongest coding models at the top
    priority = {m["id"]: idx for idx, m in enumerate(CURATED_MODELS)}
    discovered.sort(key=lambda item: (priority.get(item["id"], 999), item["id"]))
    _MODEL_LIST_CACHE[fp] = (now + _MODEL_CACHE_TTL_SECONDS, discovered)
    return {
        "source": "live_api",
        "models": discovered,
        "recommended_coding": _pick_recommended(discovered, ("gemini-4-neon", "gemini-3.8-flash", "gemini-2.5-pro", "gemini-3.5-flash", "gemini-2.5-flash")),
        "recommended_chat": _pick_recommended(discovered, ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-flash")),
    }


def _pick_recommended(models: list[dict[str, str]], preference: tuple[str, ...]) -> str:
    ids = {m["id"] for m in models}
    for pref in preference:
        if pref in ids:
            return pref
    return models[0]["id"] if models else preference[0]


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
            retry_overload_backoff_seconds=1.0,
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
