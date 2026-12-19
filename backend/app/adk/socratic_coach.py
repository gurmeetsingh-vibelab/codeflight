"""Socratic Coach Agent (PREP_MODE ONLY — fail-closed in EVAL_MODE)."""

from __future__ import annotations

from typing import Literal

from app.adk.adk_bridge import run_adk_structured_agent
from app.config import Settings
from app.schemas.harness import HintResponse
from app.schemas.incident import GroundTruthIncident
from app.schemas.session import SessionConfig


class EvalModeForbiddenError(PermissionError):
    """Defense-in-depth error raised if Socratic coaching is ever called in EVAL_MODE."""


class SocraticCoachAgent:
    """Generates progressive Socratic hints without spoiling exact patch lines."""

    name = "socratic_coach_prep_only"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def generate_hint(
        self,
        *,
        session: SessionConfig,
        ground_truth: GroundTruthIncident,
        level: Literal[1, 2, 3] = 1,
        question: str | None = None,
    ) -> HintResponse:
        """Return a Socratic hint for PREP_MODE; strictly refuse EVAL_MODE."""
        if session.mode == "EVAL_MODE":
            raise EvalModeForbiddenError(
                "Socratic Coach is strictly forbidden in EVAL_MODE."
            )

        tier = next(
            (t for t in ground_truth.socratic_hint_ladder if t.level == level),
            ground_truth.socratic_hint_ladder[0],
        )

        # Optional live Google ADK refinement when GEMINI_API_KEY is configured
        live_hint = await run_adk_structured_agent(
            agent_name=self.name,
            instruction=(
                "You are a Socratic engineering coach. Guide the learner with questions and "
                "high-level direction WITHOUT giving copy-paste code patches."
            ),
            prompt=(
                f"Track: {ground_truth.role_track}\n"
                f"Hint Level: {level}\n"
                f"Focus: {tier.focus_area}\n"
                f"Base Guidance: {tier.guidance}\n"
                f"Learner Question: {question or 'General guidance requested'}"
            ),
            output_schema=HintResponse,
            settings=self.settings,
        )
        if live_hint is not None:
            return live_hint

        guidance = tier.guidance
        if question:
            guidance = f"[{tier.focus_area}] Regarding your question: {tier.guidance}"

        return HintResponse(
            hint_level=level,
            socratic_guidance=guidance,
            guiding_questions=list(tier.guiding_questions),
        )
