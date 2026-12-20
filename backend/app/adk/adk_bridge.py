"""Google ADK (google-adk) runtime bridge with clean offline deterministic detection."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from app.config import Settings
from app.logging_utils import get_logger

logger = get_logger("adk.bridge", plane="PLANE_A")

TModel = TypeVar("TModel", bound=BaseModel)


def _has_module(module_name: str) -> bool:
    """Safely test whether an optional SDK module is installed."""
    try:
        return importlib.util.find_spec(module_name) is not None
    except ModuleNotFoundError:
        return False


def sync_google_api_key_env(settings: Settings) -> str | None:
    """Sync Plane A GEMINI_API_KEY from Settings (.env / Cloud Run secret) into os.environ.

    google-adk's LlmAgent / InMemoryRunner reads GOOGLE_API_KEY (or GEMINI_API_KEY)
    from process environment variables. Syncing here lets developers configure only
    `.env` (or Cloud Run Secret Manager) without exporting duplicate shell vars.
    Plane B candidate PTYs remain strictly isolated via env_scrubber allowlisting.
    """
    key = (settings.gemini_api_key or "").strip()
    if not key:
        return None
    if os.environ.get("GOOGLE_API_KEY") != key:
        os.environ["GOOGLE_API_KEY"] = key
    if os.environ.get("GEMINI_API_KEY") != key:
        os.environ["GEMINI_API_KEY"] = key
    return key


def is_adk_live_available(settings: Settings) -> bool:
    """Return True when google-adk is installed AND a Plane A GEMINI_API_KEY is configured."""
    if not sync_google_api_key_env(settings):
        return False
    return _has_module("google.adk")


def get_ai_runtime_status(settings: Settings) -> dict[str, Any]:
    """Return a secret-safe status summary of live Gemini, ADK, and Antigravity SDK readiness."""
    synced_key = sync_google_api_key_env(settings)
    gemini_key_configured = bool(synced_key)
    antigravity_key_configured = bool((settings.antigravity_api_key or "").strip())

    has_genai = _has_module("google.genai")
    has_adk = _has_module("google.adk")
    has_antigravity = _has_module("google.antigravity")

    live_gemini_chat = gemini_key_configured and has_genai
    live_adk_jury = gemini_key_configured and has_adk
    live_antigravity_sdk = (antigravity_key_configured or gemini_key_configured) and has_antigravity

    if live_gemini_chat and live_adk_jury:
        mode = "live"
    elif live_gemini_chat or live_adk_jury or live_antigravity_sdk:
        mode = "partial"
    else:
        mode = "offline_fallback"

    root_env = Path(__file__).resolve().parents[3] / ".env"
    env_file_detected = Path(".env").is_file() or root_env.is_file()

    return {
        "mode": mode,
        "live_gemini_chat": live_gemini_chat,
        "live_adk_jury": live_adk_jury,
        "live_antigravity_sdk": live_antigravity_sdk,
        "gemini_key_configured": gemini_key_configured,
        "antigravity_key_configured": antigravity_key_configured,
        "sdk_installed": {
            "google_genai": has_genai,
            "google_adk": has_adk,
            "google_antigravity": has_antigravity,
        },
        "default_model": settings.adk_default_model,
        "env_file_detected": env_file_detected,
    }


async def run_adk_structured_agent(
    *,
    agent_name: str,
    instruction: str,
    prompt: str,
    output_schema: type[TModel],
    settings: Settings,
    model: str | None = None,
) -> TModel | None:
    """Run a Google ADK LlmAgent with schema-enforced output when live ADK is available.

    Returns None when running in offline/deterministic mode (no API key or google-adk absent)
    so callers cleanly use their deterministic structured evaluators.
    """
    if not is_adk_live_available(settings):
        return None

    from google.adk.agents import LlmAgent  # type: ignore[import-untyped]
    from google.adk.runners import InMemoryRunner  # type: ignore[import-untyped]
    from google.genai import types  # type: ignore[import-untyped]

    resolved_model = (model or "").strip() or settings.adk_default_model

    async def _invoke(target_model: str) -> TModel | None:
        agent = LlmAgent(
            name=agent_name,
            model=target_model,
            instruction=instruction,
            output_schema=output_schema,
        )
        runner = InMemoryRunner(agent=agent, app_name="codeflight_plane_a")
        session = await runner.session_service.create_session(
            app_name="codeflight_plane_a", user_id="plane_a_evaluator"
        )
        user_msg = types.Content(role="user", parts=[types.Part(text=prompt)])

        final_text: str | None = None
        async for event in runner.run_async(
            user_id="plane_a_evaluator",
            session_id=session.id,
            new_message=user_msg,
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final_text = event.content.parts[0].text

        if not final_text:
            logger.warning("ADK agent %s returned empty response", agent_name)
            return None
        return output_schema.model_validate_json(final_text)

    from app.adk.genai_client import candidate_model_chain

    models_to_try = candidate_model_chain(resolved_model)
    last_exc: Exception | None = None
    for idx, candidate_model in enumerate(models_to_try):
        try:
            return await _invoke(candidate_model)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            msg = str(exc)
            if (
                idx == 0
                and (settings.gemini_api_key or "").strip().startswith("AQ.")
                and os.environ.get("GOOGLE_GENAI_USE_VERTEXAI") != "TRUE"
                and any(
                    tok in msg
                    for tok in ("UNAUTHENTICATED", "API_KEY_INVALID", "API key not valid", "401", "403")
                )
            ):
                os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE"
                try:
                    logger.info(
                        "ADK agent %s switching AQ key to Vertex AI Express mode", agent_name
                    )
                    return await _invoke(candidate_model)
                except Exception as retry_exc:  # noqa: BLE001
                    last_exc = retry_exc
                    msg = str(retry_exc)
            if any(
                tok in msg
                for tok in ("NOT_FOUND", "404", "503", "UNAVAILABLE", "high demand", "429", "RESOURCE_EXHAUSTED")
            ):
                logger.info(
                    "ADK agent %s model=%s unavailable/overloaded; trying next fallback",
                    agent_name,
                    candidate_model,
                )
                continue
            break

    logger.warning(
        "ADK agent %s live invocation failed (model=%s); using deterministic fallback: %s",
        agent_name,
        resolved_model,
        last_exc,
    )
    return None


def build_adk_jury_topology(settings: Settings) -> dict[str, Any]:
    """Return a declarative description of the 4-stage ADK evaluation pipeline topology."""
    return {
        "framework": "google-adk",
        "mode": "live" if is_adk_live_available(settings) else "deterministic_offline",
        "model": settings.adk_default_model,
        "workflow": {
            "type": "SequentialAgent",
            "stages": [
                {
                    "type": "ParallelAgent",
                    "name": "observers_and_hidden_verifier",
                    "sub_agents": [
                        "observer_execution",
                        "observer_ai_collab",
                        "hidden_verification_suite",
                    ],
                },
                {
                    "type": "LlmAgent",
                    "name": "code_diff_review_agent",
                },
                {
                    "type": "ParallelAgent",
                    "name": "parallel_three_judge_panel",
                    "sub_agents": [
                        "judge_root_cause",
                        "judge_ai_collab",
                        "judge_patch_quality",
                    ],
                },
                {
                    "type": "LlmAgent",
                    "name": "jury_synthesizer",
                },
            ],
        },
    }
