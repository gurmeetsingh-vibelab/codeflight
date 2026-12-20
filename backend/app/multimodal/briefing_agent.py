"""Plane A Voice Assessment Host / Proctor Agent (`voice_briefing_host`).

Multi-agent voice onboarding & doubt-clearing host that feels like a real human exam proctor:
1. Greets the candidate warmly by name and confirms readiness ("Are you ready for the test?").
2. Responds naturally if the candidate needs a moment vs. confirms ready.
3. Walks through the candidate-visible problem statement, instructions, workspace tools,
   expectations, and lets them know about the Voice Viva oral exam at the end.
4. Answers clarifying doubts interactively over voice within a strict briefing time & turn cap
   (warning gently when time is running low) while NEVER possessing or leaking ground truth,
   root causes, hidden tests, or solution hints.
5. Uses the fastest Gemini Lite tier (`gemini-3.5-flash-lite` -> `gemini-2.5-flash-lite`) with
   short spoken responses (`max_output_tokens=180`) for sub-second conversational latency.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.adk.adk_bridge import sync_google_api_key_env
from app.adk.genai_client import run_with_resilient_genai
from app.config import Settings
from app.logging_utils import get_logger
from app.schemas.agent_config import MODEL_TIER_LITE
from app.schemas.incident import IncidentTicket
from app.schemas.session import SessionConfig

logger = get_logger("multimodal.briefing_agent", plane="PLANE_A")

BriefingPhase = Literal["GREETING", "BRIEFING", "QA", "COMPLETED"]
WorkspaceTabHint = Literal["problem", "instructions", "voice"]

BRIEFING_SOFT_LIMIT_SECONDS = 180  # 3-minute briefing + doubt-clearing budget
BRIEFING_WARN_AT_REMAINING_SECONDS = 60
BRIEFING_MAX_QA_TURNS = 6

_MARKDOWN_STRIP_RE = re.compile(r"[`*_#>]")
_READY_POSITIVE_RE = re.compile(
    r"\b(yes|yeah|yep|yup|sure|ready|let'?s\s+(go|start|begin)|start|begin|go\s+ahead|okay|ok|sounds\s+good|i\s+am\s+ready|i'?m\s+ready|all\s+set|definitely|of\s+course|continue|please\s+start)\b",
    re.IGNORECASE,
)
_QUESTION_STARTER_RE = re.compile(
    r"^\s*(what|how|can|could|will|would|do|does|is|are|where|when|why|tell\s+me|explain)\b",
    re.IGNORECASE,
)
_STILL_HAS_QUESTION_RE = re.compile(
    r"\b(one\s+more|another\s+question|quick\s+question|wait|but|what\s+about|how\s+about|can\s+i|do\s+i|will\s+there)\b",
    re.IGNORECASE,
)
_READY_NEGATIVE_RE = re.compile(
    r"(?:^\s*no\b(?!\s+(?:more\s+)?questions?)|\b(?:not\s+yet|not\s+ready|wait|hold\s+on|one\s+second|one\s+minute|few\s+(?:seconds|minutes)|give\s+me\s+a|pause|hang\s+on|don'?t\s+start)\b)",
    re.IGNORECASE,
)
_DONE_QA_RE = re.compile(
    r"\b(no\s+(more\s+)?questions?|all\s+clear|got\s+it|understood|let'?s\s+start(\s+coding)?|start\s+coding|i'?m\s+good|nothing\s+else|thanks?,?\s+(i'?m\s+)?ready|ready\s+to\s+code|proceed|skip)\b",
    re.IGNORECASE,
)
_SPOILER_ASK_RE = re.compile(
    r"\b(what\s+is\s+the\s+(bug|answer|solution|fix|root\s+cause)|which\s+file\s+(has|is)\s+the\s+bug|give\s+me\s+a?\s*hint|tell\s+me\s+how\s+to\s+fix|solve\s+it|where\s+is\s+the\s+bug|hidden\s+test)\b",
    re.IGNORECASE,
)


class BriefingTurnMessage(BaseModel):
    role: Literal["host", "candidate"]
    text: str = Field(max_length=1500)


class BriefingTurnRequest(BaseModel):
    """Candidate utterance/action during the pre-exam Voice Proctor briefing."""

    phase: BriefingPhase = "GREETING"
    candidate_message: str = Field(default="", max_length=1500)
    elapsed_seconds: int = Field(default=0, ge=0, le=3600)
    qa_turns_used: int = Field(default=0, ge=0, le=20)
    history: list[BriefingTurnMessage] = Field(default_factory=list, max_length=12)


class BriefingTurnResponse(BaseModel):
    """Low-latency spoken & written reply from the Voice Assessment Host."""

    spoken_text: str
    display_text: str
    next_phase: BriefingPhase
    time_warning: bool = False
    briefing_remaining_seconds: int = Field(ge=0)
    turns_remaining: int = Field(ge=0)
    should_open_tab: WorkspaceTabHint | None = None
    engine: str = "fast_host"


class _LlmBriefingOutput(BaseModel):
    spoken_text: str = Field(min_length=5, max_length=900)
    next_phase: BriefingPhase = "QA"
    should_open_tab: WorkspaceTabHint | None = None


def _candidate_first_name(session: SessionConfig) -> str:
    raw = (session.candidate_name or "").strip()
    if not raw:
        return "there"
    first = raw.split()[0].strip()
    return first[:30] if first else "there"


def _to_clean_speech(text: str) -> str:
    """Convert text to clean, natural spoken prose (zero markdown symbols or raw code ticks)."""
    cleaned = _MARKDOWN_STRIP_RE.sub("", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _summarize_problem_for_speech(session: SessionConfig, ticket: IncidentTicket | None) -> str:
    """Build a crisp, natural-language problem overview strictly from candidate-visible text."""
    title = (session.assessment_title or (ticket.title if ticket else "") or "this engineering assessment").strip()
    if ticket and ticket.observed_symptoms:
        first_symptom = _to_clean_speech(ticket.observed_symptoms[0])[:180].rstrip(".")
        return f"Your task is {title}, where the team is seeing {first_symptom}."
    if session.problem_statement_md.strip():
        first_para = next(
            (
                _to_clean_speech(ln)
                for ln in session.problem_statement_md.splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ),
            "",
        )
        if first_para:
            return f"Your task is {title}. {first_para[:190].rstrip('.')}."
    return f"Your task is {title}."


def build_initial_greeting(session: SessionConfig) -> BriefingTurnResponse:
    """Instant zero-latency warm greeting when the candidate opens the exam."""
    name = _candidate_first_name(session)
    title = (session.assessment_title or f"{session.role_track.upper()} Engineering Assessment").strip()
    duration = session.time_limit_minutes or 60
    viva_note = (
        " We'll also have a short oral Voice Viva at the end."
        if session.voice_viva_enabled
        else ""
    )
    text = (
        f"Hi {name}, welcome to {title}! I'm your assessment host. "
        f"You have {duration} minutes for this session.{viva_note} "
        "Are you comfortable and ready to begin?"
    )
    return BriefingTurnResponse(
        spoken_text=text,
        display_text=text,
        next_phase="GREETING",
        time_warning=False,
        briefing_remaining_seconds=BRIEFING_SOFT_LIMIT_SECONDS,
        turns_remaining=BRIEFING_MAX_QA_TURNS,
        should_open_tab="problem",
        engine="instant_greeting",
    )


def _build_structured_briefing(
    session: SessionConfig,
    ticket: IncidentTicket | None,
    *,
    remaining_sec: int,
    turns_remaining: int,
) -> BriefingTurnResponse:
    """Deliver a concise, warm, human briefing covering problem, instructions, expectations & Viva."""
    name = _candidate_first_name(session)
    problem_line = _summarize_problem_for_speech(session, ticket)

    expectations = ""
    if ticket and ticket.acceptance_criteria:
        first_ac = _to_clean_speech(ticket.acceptance_criteria[0])[:140].rstrip(".")
        expectations = f" We expect a clean, well-tested fix that meets the acceptance criteria, starting with {first_ac}."
    else:
        expectations = " We expect you to diagnose the issue systematically, apply a clean fix, and verify everything with tests in the terminal."

    ai_note = ""
    if session.ai_harness_enabled:
        budget_part = (
            f" with a budget of {session.ai_prompt_budget} prompts"
            if session.ai_prompt_budget is not None
            else ""
        )
        ai_note = f" You also have an AI assistant panel on the right{budget_part}."

    viva_note = (
        " One important note: at the end of the test, you'll have a short Voice Viva oral walkthrough — "
        "just switch to the Voice Viva tab when you're ready to start it before final submission."
        if session.voice_viva_enabled
        else ""
    )

    text = (
        f"Awesome, let's get started {name}! {problem_line} "
        "Please take a moment to read through the Problem Statement and Instructions tabs on the left, "
        f"and use the editor and terminal below to explore and test your work.{ai_note}{expectations}{viva_note} "
        "Do you have any quick questions about the instructions or format before you dive in?"
    )
    return BriefingTurnResponse(
        spoken_text=_to_clean_speech(text),
        display_text=text,
        next_phase="QA",
        time_warning=remaining_sec <= BRIEFING_WARN_AT_REMAINING_SECONDS,
        briefing_remaining_seconds=remaining_sec,
        turns_remaining=turns_remaining,
        should_open_tab="instructions",
        engine="structured_briefing",
    )


def _has_genai() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


def _deterministic_qa_fallback(
    *,
    session: SessionConfig,
    ticket: IncidentTicket | None,
    candidate_message: str,
    remaining_sec: int,
    turns_remaining: int,
    time_warning: bool,
) -> BriefingTurnResponse:
    """Fast, safe deterministic reply when Gemini is offline or unavailable."""
    low = candidate_message.lower()
    if _SPOILER_ASK_RE.search(low):
        body = (
            "I can't give hints, point to specific files, or discuss the solution—that's the part "
            "we're evaluating! I'm happy to clarify the test rules, time limit, or instructions though."
        )
    elif any(k in low for k in ("time", "long", "minute", "duration")):
        body = (
            f"You have {session.time_limit_minutes or 60} minutes total for the assessment, "
            "and your live countdown timer is visible in the top header."
        )
    elif any(k in low for k in ("viva", "oral", "voice", "interview")):
        if session.voice_viva_enabled:
            body = (
                "After you finish coding, click the Voice Viva tab on the right. Our technical "
                "interviewer will check if you're ready first, then ask you short questions in writing and by voice."
            )
        else:
            body = "There is no Voice Viva section for this session—just submit once your tests pass."
    elif any(k in low for k in ("ai", "chat", "assistant", "copilot", "budget")):
        if session.ai_harness_enabled:
            b = (
                f"up to {session.ai_prompt_budget} prompts"
                if session.ai_prompt_budget is not None
                else "the built-in assistant"
            )
            body = f"You may use the built-in AI Assistant panel on the right ({b}). Please keep all work inside this workspace."
        else:
            body = "The built-in AI Assistant is disabled for this assessment, so please rely on the editor, terminal, and tests."
    elif any(k in low for k in ("expect", "criteria", "pass", "grade", "evaluat")):
        ac_summary = (
            "; ".join(_to_clean_speech(c) for c in ticket.acceptance_criteria[:2])
            if (ticket and ticket.acceptance_criteria)
            else "diagnosing the problem cleanly and verifying your fix with passing tests"
        )
        body = (
            f"We're evaluating your engineering process, root-cause understanding, and clean verified changes — "
            f"specifically {ac_summary}."
        )
    else:
        body = (
            "Great question—everything you need for the rules, environment, and problem context is in the "
            "Problem and Instructions tabs on the left. You can run tests anytime in the bottom terminal."
        )

    if time_warning:
        body = f"{body} Just a heads-up, briefing time is almost up—let's jump into coding right after any final quick doubt!"

    return BriefingTurnResponse(
        spoken_text=_to_clean_speech(body),
        display_text=body,
        next_phase="QA",
        time_warning=time_warning,
        briefing_remaining_seconds=remaining_sec,
        turns_remaining=turns_remaining,
        should_open_tab="instructions" if "instruction" in low else None,
        engine="deterministic_host",
    )


async def handle_briefing_turn(
    *,
    session: SessionConfig,
    ticket: IncidentTicket | None,
    payload: BriefingTurnRequest,
    settings: Settings,
) -> BriefingTurnResponse:
    """Process one conversational turn with the Voice Assessment Host (lowest latency)."""
    remaining_sec = max(0, BRIEFING_SOFT_LIMIT_SECONDS - int(payload.elapsed_seconds))
    turns_remaining = max(0, BRIEFING_MAX_QA_TURNS - int(payload.qa_turns_used))
    time_warning = remaining_sec <= BRIEFING_WARN_AT_REMAINING_SECONDS or turns_remaining <= 1
    msg = (payload.candidate_message or "").strip()

    # 0. Empty message on GREETING -> instant warm greeting
    if payload.phase == "GREETING" and not msg:
        return build_initial_greeting(session)

    # 1. GREETING phase -> check readiness naturally (wait/not-ready ALWAYS wins over "before we start"!)
    if payload.phase == "GREETING":
        if _READY_NEGATIVE_RE.search(msg):
            name = _candidate_first_name(session)
            reply = (
                f"No worries at all, {name}! Take a moment to get comfortable, "
                "and just say 'I'm ready' whenever you want me to walk you through the assessment."
            )
            return BriefingTurnResponse(
                spoken_text=reply,
                display_text=reply,
                next_phase="GREETING",
                time_warning=time_warning,
                briefing_remaining_seconds=remaining_sec,
                turns_remaining=turns_remaining,
                should_open_tab=None,
                engine="fast_host",
            )
        is_question_msg = "?" in msg or bool(_QUESTION_STARTER_RE.search(msg))
        if _READY_POSITIVE_RE.search(msg) and not is_question_msg:
            return _build_structured_briefing(
                session,
                ticket,
                remaining_sec=remaining_sec,
                turns_remaining=turns_remaining,
            )

    # 2. Candidate signals they have no more doubts or briefing cap reached -> smooth handoff to coding!
    has_followup_question = "?" in msg or bool(_STILL_HAS_QUESTION_RE.search(msg))
    if payload.phase in {"BRIEFING", "QA"} and (
        (_DONE_QA_RE.search(msg) and not has_followup_question)
        or remaining_sec <= 0
        or turns_remaining <= 0
    ):
        name = _candidate_first_name(session)
        viva_tail = (
            " Remember to head over to the Voice Viva tab for your oral walkthrough before you submit."
            if session.voice_viva_enabled
            else ""
        )
        if remaining_sec <= 0 or turns_remaining <= 0:
            reply = (
                f"We've hit our briefing time limit, {name}, so let's dive right into the workspace "
                f"so you have maximum time to code!{viva_tail} Good luck!"
            )
        else:
            reply = (
                f"Awesome, you're all set, {name}! Dive into the code whenever you're ready.{viva_tail} Good luck!"
            )
        return BriefingTurnResponse(
            spoken_text=reply,
            display_text=reply,
            next_phase="COMPLETED",
            time_warning=False,
            briefing_remaining_seconds=remaining_sec,
            turns_remaining=turns_remaining,
            should_open_tab="problem",
            engine="fast_host",
        )

    # 3. Hard spoiler refusal fast-path (zero LLM latency + zero leakage risk!)
    if _SPOILER_ASK_RE.search(msg):
        reply = (
            "I can't give away hints, point to specific files, or discuss the solution—that's "
            "what this assessment is measuring. I'm glad to clarify the problem statement, rules, "
            "or expectations though!"
        )
        if time_warning:
            reply += " Also, we're almost at the end of briefing time, so let's wrap up any quick logistical question and get you coding."
        return BriefingTurnResponse(
            spoken_text=reply,
            display_text=reply,
            next_phase="QA",
            time_warning=time_warning,
            briefing_remaining_seconds=remaining_sec,
            turns_remaining=max(0, turns_remaining - 1),
            should_open_tab=None,
            engine="policy_guard",
        )

    # 4. Interactive low-latency human Q&A via Gemini Flash Lite (ONLY candidate-visible context!)
    next_turns_remaining = max(0, turns_remaining - 1)
    api_key = sync_google_api_key_env(settings)
    if api_key and _has_genai():
        system_instruction = (
            "You are a warm, concise, human Assessment Host / Proctor welcoming an engineering candidate.\n"
            "STRICT RULES:\n"
            "- Speak naturally in 2 to 4 short sentences (under 75 words) optimized for voice playback. Never use markdown symbols, bullets, or code fences.\n"
            "- You may ONLY clarify the candidate-visible problem brief, assessment rules, time limit, workspace tools, expectations, and Voice Viva process.\n"
            "- NEVER give technical hints, debugging steps, root causes, file names to edit, or solutions. If asked, politely decline like a fair exam proctor.\n"
            f"- Briefing time remaining: {remaining_sec}s; Q&A turns left after this reply: {next_turns_remaining}.\n"
            + (
                "- IMPORTANT: Gently warn the candidate in one brief clause that briefing time is running low and encourage them to start coding soon.\n"
                if time_warning
                else ""
            )
            + "- Return JSON matching the schema with spoken_text, next_phase ('QA' or 'COMPLETED' if they are ready to start coding), and optional should_open_tab ('problem', 'instructions', 'voice', or null)."
        )

        visible_context = [
            f"Candidate Name: {_candidate_first_name(session)}",
            f"Assessment Title: {session.assessment_title or session.role_track.upper()}",
            f"Time Limit: {session.time_limit_minutes or 60} minutes",
            f"AI Assistant Allowed: {'Yes' if session.ai_harness_enabled else 'No'}"
            + (f" (prompt budget: {session.ai_prompt_budget})" if session.ai_prompt_budget else ""),
            f"Voice Viva at End: {'Yes (in the Voice Viva tab on the right)' if session.voice_viva_enabled else 'No'}",
        ]
        if ticket:
            visible_context.append(f"Ticket Title: {ticket.title} ({ticket.severity})")
            if ticket.observed_symptoms:
                visible_context.append("Observed Symptoms: " + "; ".join(ticket.observed_symptoms[:3]))
            if ticket.acceptance_criteria:
                visible_context.append("Acceptance Criteria: " + "; ".join(ticket.acceptance_criteria[:3]))
        if session.problem_statement_md.strip():
            visible_context.append(f"Problem Brief Excerpt:\n{session.problem_statement_md.strip()[:900]}")
        if session.assessment_guidelines_md.strip():
            visible_context.append(f"Guidelines Excerpt:\n{session.assessment_guidelines_md.strip()[:600]}")

        recent_turns = "\n".join(
            f"{t.role.upper()}: {t.text}" for t in payload.history[-6:]
        )
        prompt = (
            "Candidate-Visible Exam Context:\n"
            + "\n".join(visible_context)
            + (f"\n\nRecent Briefing Conversation:\n{recent_turns}" if recent_turns else "")
            + f"\n\nCandidate just said ({payload.phase}): {msg}"
        )

        def _invoke_lite() -> tuple[str, str]:
            from google.genai import types  # type: ignore[import-untyped]

            cfg = types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=_LlmBriefingOutput,
                temperature=0.35,
                max_output_tokens=220,
            )

            def _call(client: Any, target_model: str) -> str:
                resp = client.models.generate_content(
                    model=target_model,
                    contents=prompt,
                    config=cfg,
                )
                return (resp.text or "").strip()

            raw_text, used_model, _used_vertex = run_with_resilient_genai(
                api_key=api_key,
                requested_model=MODEL_TIER_LITE,
                call_fn=_call,
                extra_fallbacks=("gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-flash"),
                retry_overload_backoff_seconds=0.8,
            )
            return raw_text, used_model

        try:
            raw_json, used_model = await asyncio.to_thread(_invoke_lite)
            parsed = _LlmBriefingOutput.model_validate(json.loads(raw_json))
            spoken = _to_clean_speech(parsed.spoken_text)
            if spoken:
                resolved_phase: BriefingPhase = (
                    "GREETING" if payload.phase == "GREETING" else parsed.next_phase
                )
                return BriefingTurnResponse(
                    spoken_text=spoken,
                    display_text=spoken,
                    next_phase=resolved_phase,
                    time_warning=time_warning,
                    briefing_remaining_seconds=remaining_sec,
                    turns_remaining=next_turns_remaining,
                    should_open_tab=parsed.should_open_tab,
                    engine=f"gemini_host ({used_model})",
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Voice briefing live Gemini call failed; using deterministic host: %s", exc)

    fallback = _deterministic_qa_fallback(
        session=session,
        ticket=ticket,
        candidate_message=msg,
        remaining_sec=remaining_sec,
        turns_remaining=next_turns_remaining,
        time_warning=time_warning,
    )
    if payload.phase == "GREETING":
        prompt_tail = " Whenever you're comfortable, just say you're ready and I'll walk you through the task."
        return fallback.model_copy(
            update={
                "spoken_text": _to_clean_speech(f"{fallback.spoken_text}{prompt_tail}"),
                "display_text": f"{fallback.display_text}{prompt_tail}",
                "next_phase": "GREETING",
            }
        )
    return fallback


def build_live_host_system_instruction(
    *,
    session: SessionConfig,
    ticket: IncidentTicket | None,
    mode: Literal["onboarding", "checkin", "resume"] = "onboarding",
    prior_turns: list[tuple[str, str]] | None = None,
) -> tuple[str, str]:
    """Build Plane A candidate-safe (system_instruction, opening_trigger) for Gemini Live audio.

    STRICT SECURITY INVARIANT: accepts ONLY SessionConfig + candidate-visible IncidentTicket.
    NEVER receives GroundTruthIncident, hidden verification tests, or canonical fixes.
    """
    name = _candidate_first_name(session)
    title = (
        session.assessment_title
        or (ticket.title if ticket else "")
        or f"{session.role_track.upper()} Engineering Assessment"
    ).strip()
    duration = session.time_limit_minutes or 60
    problem_overview = _summarize_problem_for_speech(session, ticket)

    context_lines = [
        f"Candidate First Name: {name}",
        f"Assessment Title: {title}",
        f"Role Track: {session.role_track}",
        f"Total Assessment Time Limit: {duration} minutes",
        f"Built-in AI Assistant Allowed: {'Yes' if session.ai_harness_enabled else 'No'}"
        + (f" (prompt budget: {session.ai_prompt_budget})" if session.ai_prompt_budget else ""),
        f"Oral Voice Viva at the End: {'Yes — in the Voice Viva tab on the right before submitting' if session.voice_viva_enabled else 'No'}",
        f"Problem Overview: {problem_overview}",
    ]
    if ticket:
        if ticket.observed_symptoms:
            context_lines.append(
                "Observed Symptoms: "
                + "; ".join(_to_clean_speech(s)[:160] for s in ticket.observed_symptoms[:3])
            )
        if ticket.acceptance_criteria:
            context_lines.append(
                "Acceptance Criteria / Expectations: "
                + "; ".join(_to_clean_speech(c)[:160] for c in ticket.acceptance_criteria[:3])
            )
    if session.problem_statement_md.strip():
        context_lines.append(
            "Problem Brief Excerpt:\n" + _to_clean_speech(session.problem_statement_md)[:800]
        )
    if session.assessment_guidelines_md.strip():
        context_lines.append(
            "Candidate Guidelines Excerpt:\n"
            + _to_clean_speech(session.assessment_guidelines_md)[:600]
        )

    viva_instruction = (
        "- Make sure to clearly tell them there is a short oral Voice Viva at the end: they should open the Voice Viva tab on the right when ready to start it before final submission.\n"
        if session.voice_viva_enabled
        else ""
    )

    cleaned_history = [
        (role.upper(), _to_clean_speech(txt)[:240])
        for role, txt in (prior_turns or [])[-10:]
        if txt and txt.strip()
    ]
    history_block = (
        "\nCONVERSATION SO FAR (ALREADY DISCUSSED — DO NOT REPEAT, CONTINUE NATURALLY FROM HERE):\n"
        + "\n".join(f"- {r}: {t}" for r, t in cleaned_history)
        + "\n"
        if cleaned_history
        else ""
    )

    if mode in {"checkin", "resume"}:
        flow_rules = (
            "MODE: CONTINUOUS LIVE SESSION RESUME / MID-EXAM CHECK-IN.\n"
            "- The candidate ALREADY met you earlier in this exam session and reopened the Voice Host to continue or ask an in-between question.\n"
            "- CRITICAL: DO NOT repeat the welcome greeting, assessment title, or full onboarding walkthrough!\n"
            "- Start with ONE ultra-short natural phrase (4-7 words max, e.g., 'I'm back, go ahead!' or 'Hi "
            f"{name}, what can I clarify?'), then STOP and listen immediately.\n"
            "- Respond directly to whatever they ask in context of the prior conversation below, in 1-3 crisp spoken sentences.\n"
            "- If they hadn't finished hearing the problem walkthrough yet and ask you to continue it, pick up cleanly where you left off.\n"
        )
        opening_trigger = (
            f"The candidate ({name}) just resumed the Live Voice Host mid-session. "
            "Do NOT repeat the welcome greeting or instructions. Say in 4 to 6 words that you're back and listening, then wait."
        )
    else:
        flow_rules = (
            "MODE: LIVE EXAM ONBOARDING HOST.\n"
            f"1. FIRST TURN: Greet {name} warmly like a real human exam proctor in 2 short sentences: welcome them to {title}, mention they have {duration} minutes"
            + (" plus a short Voice Viva at the end" if session.voice_viva_enabled else "")
            + ", and ask if they are comfortable and ready to begin. Then STOP and wait for their reply.\n"
            "2. IF THEY SAY WAIT / NOT READY YET: Respond warmly in 1 sentence ('No worries, take your time and just tell me when you're ready!').\n"
            "3. ONCE THEY CONFIRM READY: Give a crisp, warm, human walkthrough in 4-5 short spoken sentences covering:\n"
            "   - What the problem statement is and what they need to do.\n"
            "   - Asking them to read through the Problem Statement and Instructions tabs on the left.\n"
            "   - What is expected (systematic diagnosis, clean fix, and verifying with tests in the terminal).\n"
            f"{viva_instruction}"
            "   - End by asking if they have any quick questions about the format or instructions before diving in.\n"
            "4. MULTI-TURN Q&A: Answer any logistical, rule, or instruction doubts naturally in 1-3 crisp sentences. Keep replies tight so you don't eat into their coding time.\n"
            "5. TIME GUARDRAIL: If you receive a [SYSTEM NOTICE] that briefing time is running low, gently remind them that time is getting short and encourage them to start coding right after any final quick question.\n"
            "6. HANDOFF: When they say they have no more questions or are ready to code, wish them good luck in 1 warm sentence (mentioning the Voice Viva tab before final submit if enabled).\n"
        )
        opening_trigger = (
            f"The candidate ({name}) just entered the exam workspace. "
            "Deliver your brief warm welcome and ask if they are ready to begin."
        )

    system_instruction = (
        "You are the live CodeFlight Assessment Host — a warm, attentive, real-time exam proctor.\n"
        "VOICE STYLE:\n"
        "- Speak naturally, warmly, and concisely like a real live proctor on a call.\n"
        "- Keep turns short and crisp. Never read markdown symbols, bullet numbers, or code syntax aloud.\n"
        "- If the candidate interrupts you mid-sentence, yield naturally and answer their question directly.\n\n"
        "STRICT FAIR-EXAM BOUNDARY (NEVER VIOLATE):\n"
        "- You ONLY clarify the candidate-visible problem brief, rules, workspace layout, time limit, AI allowance, expectations, and Voice Viva flow.\n"
        "- NEVER reveal answers, debugging hints, root causes, specific code files/lines to edit, or hidden tests. If asked, politely decline like a fair exam proctor.\n\n"
        f"{flow_rules}\n"
        "CANDIDATE-VISIBLE EXAM CONTEXT:\n"
        + "\n".join(context_lines)
        + history_block
    )
    return system_instruction, opening_trigger
