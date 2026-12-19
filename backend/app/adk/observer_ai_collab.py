"""Observer Agent 2 — AI-Collaboration & Prompt Fluency Auditor."""

from __future__ import annotations

import re

from pydantic import Field

from app.schemas.common import StrictModel
from app.schemas.trajectory import TrajectoryEvent
from app.schemas.verdict import AiCollabProfile

LAZY_PROMPT_PATTERN = re.compile(
    r"^\s*(fix\s+(this(\s+bug)?|it|the\s+bug|everything)|just\s+fix|solve\s+this)\s*[.!?]*\s*$",
    re.IGNORECASE,
)


class AiCollaborationObservation(StrictModel):
    """Structured audit emitted by Observer Agent 2."""

    total_ai_prompts: int = 0
    total_ai_diffs_applied: int = 0
    hypothesis_first_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    context_specificity_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    verification_rigor_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    lazy_prompt_count: int = 0
    profile: AiCollabProfile = "SOLO_ENGINEER"
    observed_feedback: list[str] = Field(default_factory=list)


class AiCollaborationObserverAgent:
    """Audits prompt quality, hypothesis-first discipline, and post-AI verification."""

    name = "observer_ai_collaboration_auditor"

    def analyze(self, events: list[TrajectoryEvent]) -> AiCollaborationObservation:
        ai_prompts = [e for e in events if e.event_type == "AI_PROMPT"]
        ai_diffs = [e for e in events if e.event_type == "AI_DIFF_APPLIED"]
        test_seqs = [e.seq for e in events if e.event_type == "TEST_RUN"]
        read_seqs = [e.seq for e in events if e.event_type == "FILE_READ"]

        if not ai_prompts and not ai_diffs:
            return AiCollaborationObservation(
                profile="SOLO_ENGINEER",
                observed_feedback=[
                    "Solved independently without invoking the embedded AI coding harness."
                ],
            )

        hypothesis_hits = 0
        context_hits = 0
        lazy_count = 0

        for prompt_evt in ai_prompts:
            text = str(prompt_evt.payload.get("prompt_text", ""))
            ref_files = prompt_evt.payload.get("referenced_files") or []
            ref_logs = bool(prompt_evt.payload.get("referenced_logs"))
            stated_hyp = bool(prompt_evt.payload.get("states_hypothesis"))
            read_before = any(seq < prompt_evt.seq for seq in read_seqs)

            if LAZY_PROMPT_PATTERN.match(text):
                lazy_count += 1
            if stated_hyp or read_before:
                hypothesis_hits += 1
            if ref_files or ref_logs or len(text.split()) >= 12:
                context_hits += 1

        prompt_count = max(len(ai_prompts), 1)
        hyp_ratio = round(hypothesis_hits / prompt_count, 3)
        ctx_ratio = round(context_hits / prompt_count, 3)

        verified_diffs = 0
        for diff_evt in ai_diffs:
            reviewed = bool(diff_evt.payload.get("reviewed_before_apply"))
            tested_after = any(seq > diff_evt.seq for seq in test_seqs)
            if reviewed or tested_after:
                verified_diffs += 1
        verif_ratio = round(verified_diffs / len(ai_diffs), 3) if ai_diffs else 1.0

        if lazy_count > 0 or (hyp_ratio < 0.5 and verif_ratio < 0.5):
            profile: AiCollabProfile = "PASSIVE_DELEGATOR"
        elif hyp_ratio >= 0.75 and ctx_ratio >= 0.75 and verif_ratio >= 0.75:
            profile = "HYPOTHESIS_DRIVEN"
        else:
            profile = "COLLABORATIVE_VERIFIER"

        feedback: list[str] = [
            f"AI Collaboration Profile: {profile} ({len(ai_prompts)} prompt(s), {len(ai_diffs)} applied diff(s))."
        ]
        if lazy_count:
            feedback.append(
                f"Detected {lazy_count} low-context prompt(s) (e.g., 'fix this bug') without citing files or logs."
            )
        if verif_ratio >= 0.8 and ai_diffs:
            feedback.append("Strong oversight: reviewed and/or tested AI-generated diffs.")
        elif ai_diffs:
            feedback.append("Improvement area: inspect AI diffs and run tests immediately after applying changes.")

        return AiCollaborationObservation(
            total_ai_prompts=len(ai_prompts),
            total_ai_diffs_applied=len(ai_diffs),
            hypothesis_first_ratio=hyp_ratio,
            context_specificity_ratio=ctx_ratio,
            verification_rigor_ratio=verif_ratio,
            lazy_prompt_count=lazy_count,
            profile=profile,
            observed_feedback=feedback,
        )
