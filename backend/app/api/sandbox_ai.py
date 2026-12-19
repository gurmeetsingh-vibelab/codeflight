"""Candidate-scoped Plane B Gemini API proxy for custom agentic scripts & workflows.

Lets candidates write custom Python/Node agent loops in the editor or terminal and
invoke Gemini models via $BUGFORGE_GEMINI_ENDPOINT without ever exposing Plane A's
raw GEMINI_API_KEY inside Plane B. Every call is budget-checked and audited by Observer 2.
"""

from __future__ import annotations

import importlib.util
import secrets
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from app.adk.genai_client import run_with_resilient_genai
from app.api.deps import get_app_settings, get_collector, get_repo, get_session_or_404
from app.middleware import ensure_session_not_expired
from app.schemas.session import (
    SessionConfig,
    generate_sandbox_proxy_token,
    is_scoped_sandbox_token,
)

router = APIRouter(prefix="/api/v1/sessions/{session_id}/sandbox", tags=["sandbox-ai"])


class SandboxMessage(BaseModel):
    """Single message turn for multi-turn candidate agentic conversations."""

    role: Literal["user", "model", "assistant", "system"] = "user"
    content: str = Field(min_length=1, max_length=16000)


class SandboxGeminiRequest(BaseModel):
    """Request body accepted by POST /api/v1/sessions/{session_id}/sandbox/gemini."""

    prompt: str | None = Field(default=None, max_length=16000)
    messages: list[SandboxMessage] = Field(default_factory=list, max_length=50)
    system_instruction: str = Field(
        default="You are a helpful Gemini coding model called by a candidate's custom workflow.",
        max_length=4000,
    )
    model: str | None = Field(default=None, max_length=64)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)

    @model_validator(mode="after")
    def require_prompt_or_messages(self) -> SandboxGeminiRequest:
        has_prompt = bool(self.prompt and self.prompt.strip())
        if not has_prompt and not self.messages:
            raise ValueError("Either 'prompt' or non-empty 'messages' must be provided.")
        return self


def _assemble_prompt_text(payload: SandboxGeminiRequest) -> str:
    """Flatten structured messages + prompt into a clean prompt transcript."""
    parts: list[str] = []
    for msg in payload.messages:
        role_label = "model" if msg.role == "assistant" else msg.role
        parts.append(f"[{role_label}]: {msg.content}")
    if payload.prompt and payload.prompt.strip():
        parts.append(payload.prompt.strip())
    return "\n\n".join(parts)


async def _ensure_sandbox_proxy_token(session: SessionConfig, repo: object) -> str:
    """Guarantee a session-scoped opaque proxy token (`bf_cand_...`) without exposing raw API keys."""
    if is_scoped_sandbox_token(session.candidate_sandbox_token):
        return (session.candidate_sandbox_token or "").strip()
    if is_scoped_sandbox_token(session.candidate_api_key):
        # Cleanly migrate legacy sessions that stored bf_cand_* in candidate_api_key
        session.candidate_sandbox_token = (session.candidate_api_key or "").strip()
        session.candidate_api_key = None
    else:
        session.candidate_sandbox_token = generate_sandbox_proxy_token()
    await repo.save_session(session)  # type: ignore[attr-defined]
    return session.candidate_sandbox_token


@router.get("/info")
async def get_sandbox_ai_info(session_id: str, request: Request) -> dict[str, object]:
    """Return safe, non-secret Sandbox Gemini API metadata for the candidate Instructions panel."""
    session = await get_session_or_404(session_id, request)
    settings = get_app_settings(request)
    repo = get_repo(request)

    events = await repo.list_events(session_id)
    prior_prompts = [e for e in events if e.event_type == "AI_PROMPT"]
    used_prompts = len(prior_prompts)
    used_tokens = sum(
        int(e.payload.get("tokens_in", 0)) + int(e.payload.get("tokens_out", 0))
        for e in prior_prompts
    )
    rem_prompts = (
        max(0, session.ai_prompt_budget - used_prompts)
        if session.ai_prompt_budget is not None
        else None
    )
    rem_tokens = (
        max(0, session.ai_token_budget - used_tokens)
        if session.ai_token_budget is not None
        else None
    )

    proxy_token: str | None = None
    key_source: str | None = None
    if session.sandbox_gemini_api_enabled:
        proxy_token = await _ensure_sandbox_proxy_token(session, repo)
        has_organizer_key = bool(
            session.candidate_api_key
            and session.candidate_api_key.strip()
            and not is_scoped_sandbox_token(session.candidate_api_key)
        )
        key_source = "organizer_key_proxied" if has_organizer_key else "scoped_proxy_token"

    return {
        "session_id": session_id,
        "enabled": session.sandbox_gemini_api_enabled,
        "endpoint_url": f"{settings.public_api_base_url}/api/v1/sessions/{session_id}/sandbox/gemini",
        "env_var_name": "BUGFORGE_GEMINI_ENDPOINT",
        "api_key": proxy_token,
        "key_source": key_source,
        "prompts_used": used_prompts,
        "prompt_budget": session.ai_prompt_budget,
        "remaining_prompts": rem_prompts,
        "tokens_used": used_tokens,
        "token_budget": session.ai_token_budget,
        "remaining_tokens": rem_tokens,
    }


def _extract_candidate_key_header(request: Request) -> str | None:
    """Extract optional X-API-Key or Authorization: Bearer <key> header."""
    api_key = request.headers.get("x-api-key")
    if api_key is not None and api_key.strip():
        return api_key.strip()
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            return token
    return None


@router.post("/gemini")
async def call_sandbox_gemini(
    session_id: str,
    payload: SandboxGeminiRequest,
    request: Request,
) -> dict[str, object]:
    """Proxy a Gemini text generation call for a candidate's custom script with full telemetry."""
    session = await get_session_or_404(session_id, request)
    ensure_session_not_expired(session)
    if not session.sandbox_gemini_api_enabled:
        raise HTTPException(
            status_code=403,
            detail="Organizer disabled Gemini API access for custom workflows in this assessment.",
        )

    repo = get_repo(request)
    expected_token = await _ensure_sandbox_proxy_token(session, repo)
    provided_key = _extract_candidate_key_header(request)
    if not provided_key or not secrets.compare_digest(provided_key, expected_token):
        raise HTTPException(
            status_code=401,
            detail=(
                "Missing or invalid candidate sandbox proxy token. "
                "Pass X-API-Key: $CANDIDATE_GEMINI_API_KEY (or Authorization: Bearer ...)."
            ),
        )

    events = await repo.list_events(session_id)
    prior_prompts = [e for e in events if e.event_type == "AI_PROMPT"]
    used_prompts = len(prior_prompts)
    used_tokens = sum(
        int(e.payload.get("tokens_in", 0)) + int(e.payload.get("tokens_out", 0))
        for e in prior_prompts
    )
    if session.ai_prompt_budget is not None and used_prompts >= session.ai_prompt_budget:
        raise HTTPException(status_code=429, detail="Session AI prompt budget exhausted")
    if session.ai_token_budget is not None and used_tokens >= session.ai_token_budget:
        raise HTTPException(status_code=429, detail="Session AI token budget exhausted")

    resolved_model = (payload.model or "").strip() or session.candidate_gemini_model
    assembled_prompt = _assemble_prompt_text(payload)

    settings = get_app_settings(request)
    cand_key = (session.candidate_api_key or "").strip()
    effective_gemini_key: str | None = None
    if cand_key and not cand_key.startswith("bf_cand_"):
        effective_gemini_key = cand_key
    elif settings.gemini_api_key:
        effective_gemini_key = settings.gemini_api_key

    used_live = False
    if effective_gemini_key and importlib.util.find_spec("google.genai") is not None:
        try:
            from google.genai import types  # type: ignore[import-untyped]

            config_kwargs: dict[str, object] = {}
            if payload.system_instruction:
                config_kwargs["system_instruction"] = payload.system_instruction
            if payload.temperature is not None:
                config_kwargs["temperature"] = payload.temperature
            cfg = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None

            def _call(client: object, target_model: str) -> str:
                resp = client.models.generate_content(  # type: ignore[attr-defined]
                    model=target_model,
                    contents=assembled_prompt,
                    config=cfg,
                )
                return resp.text or ""

            text, resolved_model, _used_vertex = run_with_resilient_genai(
                api_key=effective_gemini_key,
                requested_model=resolved_model,
                call_fn=_call,
            )
            used_live = True
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Upstream Gemini API call failed: {exc}",
            ) from exc
    else:
        turns = len(payload.messages) + (1 if payload.prompt and payload.prompt.strip() else 0)
        temp_note = f", temperature={payload.temperature}" if payload.temperature is not None else ""
        text = (
            f"[Sandbox Gemini Proxy — Offline Dev Mode | model={resolved_model}{temp_note}]\n"
            f"Received {turns} turn(s) ({len(assembled_prompt)} chars). Configure GEMINI_API_KEY in Plane A "
            "to route live Gemini model responses to candidate custom agent scripts."
        )

    tokens_in = max(1, len(assembled_prompt.split()) * 2)
    tokens_out = max(1, len(text.split()) * 2)
    rem_prompts = (
        max(0, session.ai_prompt_budget - used_prompts - 1)
        if session.ai_prompt_budget is not None
        else None
    )
    rem_tokens = (
        max(0, session.ai_token_budget - used_tokens - tokens_in - tokens_out)
        if session.ai_token_budget is not None
        else None
    )

    await get_collector(request).record(
        session_id=session_id,
        event_type="AI_PROMPT",
        actor="CUSTOM_AGENT_SCRIPT",
        payload={
            "prompt_text": assembled_prompt[:4000],
            "referenced_files": [],
            "referenced_logs": False,
            "states_hypothesis": (
                "because" in assembled_prompt.lower() or "hypothesis" in assembled_prompt.lower()
            ),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "tool_calls": [f"sandbox_gemini_proxy({resolved_model})"],
        },
    )
    return {
        "model": resolved_model,
        "live": used_live,
        "text": text,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "remaining_prompts": rem_prompts,
        "remaining_tokens": rem_tokens,
    }
