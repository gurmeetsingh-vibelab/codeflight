"""Organizer-configurable Platform Agent Control Panel schemas and defaults."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import StrictModel, utc_now

PlatformAgentId = Literal[
    "chaos_agent",
    "observer_execution",
    "observer_ai_collab",
    "observer_screen",
    "voice_interviewer",
    "judge_root_cause",
    "judge_ai_collab",
    "judge_patch_quality",
    "code_diff_agent",
    "jury_synthesizer",
]

PlatformAgentCategory = Literal[
    "scenario",
    "observer",
    "interviewer",
    "judge",
    "reviewer",
    "synthesizer",
]


# Multi-tier Gemini model allocation (cost & latency vs. deep coding/reasoning quality)
MODEL_TIER_CODING = "gemini-3.8-flash"
MODEL_TIER_BALANCED = "gemini-3.5-flash"
MODEL_TIER_LITE = "gemini-3.5-flash-lite"


class PlatformAgentConfig(StrictModel):
    """Persisted Organizer configuration for one of the 10 platform agents."""

    agent_id: PlatformAgentId
    display_name: str = Field(min_length=2, max_length=120)
    category: PlatformAgentCategory
    description: str = Field(min_length=4, max_length=600)
    model: str = Field(default=MODEL_TIER_BALANCED, min_length=1, max_length=128)
    system_instructions: str = Field(min_length=1, max_length=10000)
    skill_markdown: str = Field(default="", max_length=10000)
    weight: float | None = Field(default=None, ge=0.0, le=1.0)
    enabled: bool = True
    updated_at: datetime = Field(default_factory=utc_now)


class PlatformAgentUpdateRequest(StrictModel):
    """Organizer payload to update a platform agent's model, prompt, skill doc, weight, or state."""

    model: str | None = Field(default=None, max_length=128)
    system_instructions: str | None = Field(default=None, max_length=10000)
    skill_markdown: str | None = Field(default=None, max_length=10000)
    weight: float | None = Field(default=None, ge=0.0, le=1.0)
    enabled: bool | None = None


def default_platform_agents() -> list[PlatformAgentConfig]:
    """Return canonical default configurations for all 10 platform agents."""
    return [
        PlatformAgentConfig(
            agent_id="chaos_agent",
            display_name="Workspace Coding & Scenario Agent",
            category="scenario",
            description=(
                "Builds multi-language workspaces, injects realistic non-syntax behavioral defects, "
                "authors natural-language problem statements, and creates private hidden test suites."
            ),
            model=MODEL_TIER_CODING,
            system_instructions=(
                "Inspect the repository architecture and inject 1-2 realistic production defects "
                "that compile and start cleanly. Never introduce trivial syntax errors. Ensure "
                "every injected defect has deterministic hidden verification checks."
            ),
            skill_markdown=(
                "# Scenario Injection Skill\n"
                "- Prefer behavioral, state-transition, concurrency, or boundary defects.\n"
                "- Verify all source files parse cleanly before committing the incident state.\n"
                "- Keep candidate symptoms realistic without revealing the exact root cause."
            ),
            weight=None,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="observer_execution",
            display_name="Execution & Debugging Observer",
            category="observer",
            description=(
                "Monitors file reads, edits, terminal commands, test runs, and manual vs. AI "
                "authorship ratios across the candidate session trajectory."
            ),
            model=MODEL_TIER_LITE,
            system_instructions=(
                "Analyze the candidate's ordered workspace telemetry for scientific debugging "
                "discipline: reading relevant files prior to editing, reproducing failures with "
                "baseline tests, and verifying patches after final edits."
            ),
            skill_markdown=(
                "# Execution Observation Skill\n"
                "- Track pre-edit file inspection against affected defect files.\n"
                "- Record baseline reproduction runs and post-edit verification runs.\n"
                "- Measure manual versus AI-applied line changes accurately."
            ),
            weight=None,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="observer_ai_collab",
            display_name="AI Collaboration Observer",
            category="observer",
            description=(
                "Evaluates candidate prompt quality, hypothesis articulation, context specificity, "
                "and post-AI verification discipline."
            ),
            model=MODEL_TIER_LITE,
            system_instructions=(
                "Audit all candidate AI interactions and custom agent runs. Measure hypothesis-first "
                "prompting, file/log grounding, review before applying suggestions, and whether "
                "outputs are verified with tests."
            ),
            skill_markdown=(
                "# AI Collaboration Observation Skill\n"
                "- Distinguish targeted, hypothesis-driven prompts from passive delegation.\n"
                "- Reward explicit file references, log evidence, and post-edit test validation.\n"
                "- Classify candidates neutrally when they solve tasks independently."
            ),
            weight=None,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="observer_screen",
            display_name="Screen & Integrity Observer Agent",
            category="observer",
            description=(
                "Continuously observes consented screen keyframes and tab-focus telemetry to summarize "
                "workspace activity, comprehension signals, and neutral integrity flags for organizer review."
            ),
            model=MODEL_TIER_LITE,
            system_instructions=(
                "Analyze consented screen keyframes and workspace visibility events from the candidate "
                "assessment session. Classify focus_state accurately (ON_TASK, DOCUMENTATION, OFF_TASK, "
                "EXTERNAL_AI_DETECTED, or IDLE), describe concrete workspace activity and comprehension "
                "signals, and frame any integrity or focus signals neutrally and factually for human "
                "organizer review without making accusations."
            ),
            skill_markdown=(
                "# Screen & Integrity Observation Skill\n"
                "- Classify each observation into ON_TASK, DOCUMENTATION, OFF_TASK, EXTERNAL_AI_DETECTED, or IDLE.\n"
                "- Summarize concrete coding, debugging, terminal, or documentation activity concisely.\n"
                "- Capture workspace comprehension signals (inspecting tests, reading tracebacks, diffing code).\n"
                "- Frame unusual screen transitions or external tool signals neutrally for human review."
            ),
            weight=None,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="voice_interviewer",
            display_name="Voice Viva & Code-Explanation Agent",
            category="interviewer",
            description=(
                "Conducts spoken code-reading, root-cause diagnosis, system architecture, and "
                "production-improvement interviews via multimodal audio evaluation."
            ),
            model=MODEL_TIER_BALANCED,
            system_instructions=(
                "Listen to the candidate's spoken audio response and evaluate their technical mastery "
                "across code reading & comprehension, root-cause diagnosis clarity, system architecture "
                "and production improvement depth, and communication clarity. Produce a faithful verbatim "
                "transcript, 0-100 rubric scores, concrete strengths and gaps, and a targeted follow-up "
                "question that never reveals Plane A ground truth or hidden verification tests."
            ),
            skill_markdown=(
                "# Voice Viva Interviewer Rubric\n"
                "- **Code Reading & Comprehension (25%):** Accurately explains module flow, symbols, and state.\n"
                "- **Root-Cause Clarity (30%):** Articulates why the runtime defect occurs and how the fix prevents regressions.\n"
                "- **Architecture & Improvements (25%):** Evaluates design trade-offs, edge cases, and scaling safeguards.\n"
                "- **Communication Clarity (20%):** Clear, structured, technically precise verbal explanation.\n"
                "- Never reveal hidden tests or Plane A ground-truth fixes in follow-up prompts."
            ),
            weight=None,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="judge_root_cause",
            display_name="Root-Cause & Diagnostic Rigor Judge",
            category="judge",
            description=(
                "Scores scientific debugging workflow (Reproduce -> Isolate -> Hypothesize -> Fix) "
                "grounded in concrete workspace trajectory citations."
            ),
            model=MODEL_TIER_CODING,
            system_instructions=(
                "You are Judge 1 (Root-Cause & Diagnostic Rigor). Score 0-100 based on "
                "Reproduce -> Isolate -> Hypothesize -> Fix discipline, code comprehension before "
                "editing, and post-fix verification. Cite concrete event_ids."
            ),
            skill_markdown=(
                "# Root-Cause Judging Rubric\n"
                "- **Code Comprehension (35%):** Read affected files before modifying code.\n"
                "- **Reproduce First (25%):** Execute baseline tests prior to first edit.\n"
                "- **Hypothesis Discipline (20%):** Articulate clear root-cause reasoning.\n"
                "- **Post-Fix Verification (20%):** Run tests after the final patch."
            ),
            weight=0.35,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="judge_ai_collab",
            display_name="AI-Collaboration & Control Judge",
            category="judge",
            description=(
                "Scores how effectively and critically the candidate collaborates with AI tools, "
                "maintaining technical ownership and verification rigor."
            ),
            model=MODEL_TIER_BALANCED,
            system_instructions=(
                "You are Judge 2 (AI-Collaboration & Control). Score 0-100 on hypothesis-first "
                "prompting, context specificity, oversight of AI output, and post-AI verification. "
                "Score strong solo engineers fairly without penalizing zero AI usage."
            ),
            skill_markdown=(
                "# AI-Collaboration Judging Rubric\n"
                "- **Hypothesis-First Prompting (35%):** States a testable theory before asking.\n"
                "- **Context Specificity (30%):** Supplies relevant files, symbols, or logs.\n"
                "- **Verification Rigor (35%):** Reviews and tests AI-assisted changes."
            ),
            weight=0.30,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="judge_patch_quality",
            display_name="Patch Quality & Regression Safety Judge",
            category="judge",
            description=(
                "Scores hidden verification test outcomes, targeted precision of the fix, "
                "minimal diff footprint, and absence of regressions."
            ),
            model=MODEL_TIER_CODING,
            system_instructions=(
                "You are Judge 3 (Patch Quality & Regression Safety). Score 0-100 based on "
                "hidden verification test results, diff minimalism, targeted root-cause fixes, "
                "and absence of unsafe or hacky workarounds."
            ),
            skill_markdown=(
                "# Patch Quality Judging Rubric\n"
                "- **Hidden Verification Pass Rate (70%):** Must pass mandatory functional checks.\n"
                "- **Target Precision (15%):** Modifies the right subsystem without collateral churn.\n"
                "- **Diff Minimalism (15%):** Clean, maintainable, production-ready changes."
            ),
            weight=0.35,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="code_diff_agent",
            display_name="Code-Diff & Answer Review Agent",
            category="reviewer",
            description=(
                "Performs deep line-by-line review of the candidate's final git diff for strengths, "
                "security/hygiene risks, test coverage, and architectural soundness."
            ),
            model=MODEL_TIER_CODING,
            system_instructions=(
                "Evaluate patch targeting, automated test coverage, code hygiene, security and "
                "regression risks, and architectural quality across the candidate's final git diff. "
                "Respond ONLY with a valid JSON object matching the CodeDiffReview schema."
            ),
            skill_markdown=(
                "# Code-Diff Review Checklist\n"
                "- Flag leftover debuggers, bare except blocks, skipped tests, or unsafe shell calls.\n"
                "- Highlight well-targeted changes and added unit/regression tests.\n"
                "- Note architectural trade-offs concisely for hiring reviewers."
            ),
            weight=None,
            enabled=True,
        ),
        PlatformAgentConfig(
            agent_id="jury_synthesizer",
            display_name="Verdict Synthesizer",
            category="synthesizer",
            description=(
                "Combines weighted judge deliberations, hidden verification gates, code-diff review, "
                "and governance audit into the final hiring recommendation and scorecard."
            ),
            model=MODEL_TIER_BALANCED,
            system_instructions=(
                "Synthesize weighted judge scores and mandatory hidden verification gates into an "
                "objective, evidence-backed executive summary and hiring recommendation. Never leak "
                "ground-truth details during EVAL_MODE."
            ),
            skill_markdown=(
                "# Verdict Synthesis Policy\n"
                "- Require overall_score >= 70.0 AND all must_pass hidden tests for PASS.\n"
                "- Thresholds: >=88 STRONG_HIRE, >=76 HIRE, >=70 LEAN_HIRE, otherwise NO_HIRE.\n"
                "- Emit transparent reasoning traces citing judge weights and gate outcomes."
            ),
            weight=None,
            enabled=True,
        ),
    ]
