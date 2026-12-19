"""Official Antigravity Python SDK (`google-antigravity`) adapter.

Follows the official SDK API (`https://antigravity.google/docs/getting-started`):
- `from google.antigravity import Agent, LocalAgentConfig, CapabilitiesConfig`
- Read-only mode omits `capabilities`; write tools pass `CapabilitiesConfig()`.
- Streams response tokens (`async for token in response`), internal reasoning
  (`response.thoughts`), and strongly-typed tool calls (`response.tool_calls`).
- Falls back cleanly when running offline without `google-antigravity` installed.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field

from app.config import Settings
from app.logging_utils import get_logger

logger = get_logger("chaos.antigravity_sdk", plane="PLANE_A")


@dataclass(frozen=True)
class AntigravityRunResult:
    """Captured output, reasoning thoughts, and tool-call trace from an Antigravity Agent turn."""

    response_text: str
    thoughts: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    used_live_sdk: bool = True


def is_antigravity_sdk_available(settings: Settings) -> bool:
    """Return True when `google-antigravity` is installed and credentials are configured."""
    if not (settings.antigravity_api_key or settings.gemini_api_key):
        return False
    try:
        return importlib.util.find_spec("google.antigravity") is not None
    except ModuleNotFoundError:
        return False


async def run_antigravity_agent(
    *,
    system_instructions: str,
    prompt: str,
    enable_write_tools: bool,
    settings: Settings,
) -> AntigravityRunResult | None:
    """Spawn a scoped Antigravity Agent via `google.antigravity.Agent`.

    Returns None when running offline so callers fall back deterministically.
    """
    if not is_antigravity_sdk_available(settings):
        return None

    from google.antigravity import (  # type: ignore[import-untyped]
        Agent,
        CapabilitiesConfig,
        LocalAgentConfig,
    )

    config_kwargs: dict[str, object] = {"system_instructions": system_instructions}
    if enable_write_tools:
        config_kwargs["capabilities"] = CapabilitiesConfig()
    config = LocalAgentConfig(**config_kwargs)

    chunks: list[str] = []
    thoughts: list[str] = []
    tool_calls: list[str] = []

    async with Agent(config) as agent:
        response = await agent.chat(prompt)
        async for token in response:
            chunks.append(token)
        if hasattr(response, "thoughts"):
            async for thought in response.thoughts:
                thoughts.append(str(thought))
        if hasattr(response, "tool_calls"):
            async for call in response.tool_calls:
                tool_calls.append(f"{call.name}({call.args})")

    logger.info(
        "Antigravity SDK completed turn (%d thoughts, %d tool calls)",
        len(thoughts),
        len(tool_calls),
    )
    return AntigravityRunResult(
        response_text="".join(chunks),
        thoughts=thoughts,
        tool_calls=tool_calls,
        used_live_sdk=True,
    )
