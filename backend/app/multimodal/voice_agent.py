"""Plane A Voice Viva & Code-Explanation Interviewer Agent (`voice_interviewer`)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import threading
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError

from app.adk.adk_bridge import sync_google_api_key_env
from app.adk.scoring_profiles import calibration_label_for, difficulty_tier
from app.config import Settings
from app.logging_utils import get_logger
from app.multimodal.schemas import (
    FollowUpLimitReachedError,
    InvalidIdentifierError,
    InvalidMediaError,
    PayloadTooLargeError,
    VoiceQuestionItem,
    VoiceResponseRecord,
    VoiceRubricScores,
    VoiceVivaSummary,
    validate_safe_id,
)
from app.schemas.agent_config import (
    MODEL_TIER_BALANCED,
    MODEL_TIER_LITE,
    PlatformAgentConfig,
)
from app.schemas.common import utc_now
from app.schemas.incident import GroundTruthIncident
from app.schemas.session import SessionConfig
from app.telemetry import capture_repo_diff

logger = get_logger("multimodal.voice_agent", plane="PLANE_A")

MAX_VOICE_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB

ALLOWED_AUDIO_MIME_TO_EXT: dict[str, str] = {
    "audio/webm": ".webm",
    "audio/mp4": ".mp4",
    "audio/ogg": ".ogg",
    "audio/wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
}

EXT_TO_AUDIO_MIME: dict[str, str] = {
    ".webm": "audio/webm",
    ".mp4": "audio/mp4",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/x-m4a",
    ".aac": "audio/aac",
}

_IGNORED_REPO_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"})

_WRITE_LOCK = threading.Lock()

_CODE_TERMS = frozenset(
    {
        "function",
        "method",
        "class",
        "module",
        "file",
        "line",
        "variable",
        "parameter",
        "return",
        "loop",
        "state",
        "payload",
        "endpoint",
        "handler",
        "router",
        "query",
        "schema",
        "data flow",
        "pipeline",
        "call",
        "parse",
        "validate",
    }
)

_ROOT_CAUSE_TERMS = frozenset(
    {
        "root cause",
        "bug",
        "defect",
        "because",
        "fails",
        "failure",
        "exception",
        "error",
        "race",
        "null",
        "none",
        "boundary",
        "off-by-one",
        "regression",
        "reproduce",
        "fix",
        "patch",
        "edge case",
        "timeout",
        "validation",
        "mismatch",
        "invariant",
        "test",
    }
)

_ARCHITECTURE_TERMS = frozenset(
    {
        "architecture",
        "design",
        "pattern",
        "trade-off",
        "tradeoff",
        "abstraction",
        "separation",
        "isolation",
        "service",
        "layer",
        "scale",
        "scaling",
        "cache",
        "queue",
        "database",
        "index",
        "latency",
        "throughput",
        "monitoring",
        "metrics",
        "logging",
        "idempotent",
        "retry",
        "circuit breaker",
        "security",
        "production",
        "safeguard",
        "observability",
    }
)

_CONNECTOR_TERMS = frozenset(
    {
        "first",
        "second",
        "then",
        "because",
        "therefore",
        "however",
        "specifically",
        "finally",
        "next",
        "for example",
        "which means",
        "as a result",
    }
)


_FILLER_TOKENS = frozenset(
    {
        "um",
        "uh",
        "hmm",
        "idk",
        "ok",
        "okay",
        "yes",
        "no",
        "nah",
        "yep",
        "nope",
        "test",
        "testing",
        "hello",
        "hi",
        "hey",
        "nothing",
        "none",
        "pass",
        "skip",
        "done",
        "blah",
        "lorem",
        "ipsum",
        "foo",
        "bar",
        "baz",
        "asdf",
        "qwerty",
    }
)


class _GeminiVoiceEvaluation(BaseModel):
    """Structured JSON evaluation returned by Gemini Multimodal Audio."""

    transcript: str = ""
    code_comprehension_score: float = Field(ge=0.0, le=100.0)
    root_cause_clarity_score: float = Field(ge=0.0, le=100.0)
    architecture_depth_score: float = Field(ge=0.0, le=100.0)
    communication_clarity_score: float = Field(ge=0.0, le=100.0)
    strengths: list[str] = Field(default_factory=list)
    gaps_and_followups: list[str] = Field(default_factory=list)
    ai_follow_up_question: str = Field(default="", max_length=600)


def _has_genai_sdk() -> bool:
    try:
        return importlib.util.find_spec("google.genai") is not None
    except ModuleNotFoundError:
        return False


def _normalize_mime_type(raw_mime: str | None) -> str:
    if not raw_mime:
        return ""
    return raw_mime.split(";", 1)[0].strip().lower()


def _voice_responses_dir(settings: Settings, session_id: str) -> Path:
    safe_session_id = validate_safe_id(session_id, label="session_id")
    plane_a_root = settings.plane_a_root.resolve()
    session_dir = settings.control_session_dir(safe_session_id)
    if not session_dir.is_relative_to(plane_a_root):
        raise InvalidIdentifierError("session_id escapes Plane A boundary")
    target = (session_dir / "voice_responses").resolve()
    if not target.is_relative_to(plane_a_root):
        raise InvalidIdentifierError("voice_responses path escapes Plane A boundary")
    return target


def _responses_json_path(settings: Settings, session_id: str) -> Path:
    return _voice_responses_dir(settings, session_id) / "responses.json"


def _audio_dir(settings: Settings, session_id: str) -> Path:
    return _voice_responses_dir(settings, session_id) / "audio"


def _infer_question_category(question: str) -> str:
    lower = question.lower()
    if any(k in lower for k in ("root cause", "bug", "fail", "regression", "incident", "fix")):
        return "Root Cause"
    if any(k in lower for k in ("architect", "design", "pattern", "trade-off", "tradeoff", "system")):
        return "Architecture"
    if any(k in lower for k in ("scale", "improv", "production", "safeguard", "edge case", "security")):
        return "Improvements"
    if any(k in lower for k in ("read", "walk", "module", "data flow", "line", "code")):
        return "Code Walkthrough"
    return "Technical Viva"


def build_voice_viva_questions(
    session: SessionConfig,
    custom_questions: list[str] | None = None,
    answered_indices: set[int] | None = None,
    existing_responses: list[VoiceResponseRecord] | None = None,
) -> list[VoiceQuestionItem]:
    """Build candidate-safe Voice Viva oral questions (custom organizer list or 4 defaults)."""
    responses = existing_responses or []
    answered = set(answered_indices or set()) | {r.question_index for r in responses}
    max_followups = max(0, min(3, int(getattr(session, "voice_viva_max_followups", 1))))

    def _followup_counts(idx: int) -> tuple[int, int]:
        used = sum(1 for r in responses if r.question_index == idx and r.is_follow_up)
        return used, max(0, max_followups - used)

    raw_custom = custom_questions if custom_questions is not None else session.voice_viva_questions
    cleaned_custom = [q.strip() for q in raw_custom if q and q.strip()]

    if cleaned_custom:
        items: list[VoiceQuestionItem] = []
        for idx, question in enumerate(cleaned_custom):
            used, remaining = _followup_counts(idx)
            items.append(
                VoiceQuestionItem(
                    index=idx,
                    category=_infer_question_category(question),
                    question=question,
                    answered=(idx in answered),
                    followups_used=used,
                    followups_remaining=remaining,
                )
            )
        return items

    if session.task_type in {"NEW_PROJECT", "FEATURE_IMPROVEMENT", "ARCHITECTURE_DESIGN"}:
        q2_text = (
            "Explain the most critical logic or edge-case failure mode you solved in your implementation — "
            "how did you verify correctness and prevent regressions?"
        )
    else:
        q2_text = (
            "Explain the root cause of the issue in your own words — why did it fail at runtime "
            "and how does your fix prevent regressions?"
        )

    defaults: list[tuple[str, str]] = [
        (
            "Code Walkthrough",
            "Read through the main module you worked on and explain step-by-step how data flows through it.",
        ),
        ("Root Cause", q2_text),
        (
            "Architecture",
            "Walk through the overall architecture of this codebase. What design patterns, abstractions, or trade-offs do you notice?",
        ),
        (
            "Improvements",
            "If this system had to scale 10x in production, what improvements, tests, or operational safeguards would you prioritize next?",
        ),
    ]
    default_items: list[VoiceQuestionItem] = []
    for idx, (category, question) in enumerate(defaults):
        used, remaining = _followup_counts(idx)
        default_items.append(
            VoiceQuestionItem(
                index=idx,
                category=category,
                question=question,
                answered=(idx in answered),
                followups_used=used,
                followups_remaining=remaining,
            )
        )
    return default_items


def _list_repo_files_readonly(repo_dir: Path, limit: int = 40) -> list[str]:
    if not repo_dir.is_dir():
        return []
    files: list[str] = []
    root = repo_dir.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORED_REPO_DIRS)
        for filename in sorted(filenames):
            rel = (Path(dirpath) / filename).relative_to(root).as_posix()
            files.append(rel)
            if len(files) >= limit:
                return files
    return files


def _parse_json_payload(raw_text: str) -> dict[str, Any] | None:
    cleaned = raw_text.strip()
    if not cleaned:
        return None
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    candidate = fence_match.group(1) if fence_match else cleaned
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _clamp_score(value: float) -> float:
    return round(max(0.0, min(100.0, float(value))), 1)


def _compute_overall(
    *,
    code_comprehension: float,
    root_cause_clarity: float,
    architecture_depth: float,
    communication_clarity: float,
) -> float:
    weighted = (
        0.25 * code_comprehension
        + 0.30 * root_cause_clarity
        + 0.25 * architecture_depth
        + 0.20 * communication_clarity
    )
    return _clamp_score(weighted)


def _build_system_instruction(agent_config: PlatformAgentConfig | None) -> str:
    default_instructions = (
        "You are the Plane A Voice Viva & Code-Explanation Interviewer Agent for CodeFlight. "
        "Listen carefully to the candidate's spoken audio response (or transcript) and grade their "
        "engineering explanation across code comprehension, root-cause clarity, architecture depth, "
        "and communication clarity (0-100 each). Provide a faithful verbatim transcript, concrete "
        "strengths, gaps/follow-ups, and one concise probing follow-up question that NEVER reveals "
        "Plane A ground truth or hidden test cases. Respond ONLY with a valid JSON object."
    )
    base = (
        agent_config.system_instructions.strip()
        if agent_config is not None and agent_config.system_instructions.strip()
        else default_instructions
    )
    if agent_config is not None and agent_config.skill_markdown.strip():
        return f"{base}\n\nSkill Document (SKILL.md):\n{agent_config.skill_markdown.strip()}"
    return base


def _depth_guidance(voice_viva_depth: str) -> str:
    depth = (voice_viva_depth or "STANDARD").upper()
    if depth == "CONCISE":
        return (
            "CONCISE depth: focus on verifying clear core conceptual understanding and genuine authorship "
            "without over-penalizing brevity."
        )
    if depth == "DEEP_DIVE":
        return (
            "DEEP_DIVE depth: probe rigorously on failure modes, edge-case invariants, concurrency/scaling "
            "trade-offs, and production safeguards."
        )
    return (
        "STANDARD depth: evaluate balanced code walkthrough, causal root-cause reasoning, trade-offs, "
        "and regression verification."
    )


def _level_guidance(difficulty: str) -> str:
    tier = difficulty_tier(difficulty)
    if tier == "early_undergrad":
        return (
            "University Year 1-2 calibration: evaluate foundational code comprehension, step-by-step control "
            "flow, and basic debugging logic; do NOT penalize missing staff-level distributed systems jargon."
        )
    if tier in {"upper_undergrad", "junior"}:
        return (
            "Upper-undergrad / Junior calibration: expect clear module walkthrough, solid bug/fix explanation, "
            "and test verification reasoning."
        )
    if tier == "staff":
        return (
            "Staff / Principal calibration: hold to the highest architectural bar — require concrete module "
            "grounding, precise invariant analysis, trade-offs, and operational safeguards."
        )
    return (
        "Mid / Senior Industry calibration: require grounded file/function walkthroughs, clear root-cause "
        "mechanics, architectural trade-offs, and regression prevention."
    )


async def _evaluate_with_gemini(
    *,
    settings: Settings,
    question_text: str,
    transcript_hint: str,
    audio_bytes: bytes | None,
    audio_mime_type: str | None,
    repo_files: list[str],
    diff_excerpt: str,
    ground_truth: GroundTruthIncident | None,
    agent_config: PlatformAgentConfig | None,
    difficulty: str = "senior",
    role_track: str = "sde",
    voice_viva_depth: str = "STANDARD",
    calibration_label: str = "",
    allow_follow_up: bool = True,
) -> tuple[_GeminiVoiceEvaluation, str] | None:
    if agent_config is not None and not agent_config.enabled:
        return None
    api_key = sync_google_api_key_env(settings)
    if not api_key or not _has_genai_sdk():
        return None

    primary_model = (
        agent_config.model.strip()
        if agent_config is not None and agent_config.model.strip()
        else MODEL_TIER_BALANCED
    )
    system_instruction = _build_system_instruction(agent_config)

    gt_context = "None provided."
    if ground_truth is not None:
        affected = sorted({f for d in ground_truth.defects for f in d.affected_files})
        gt_context = (
            f"Root Cause Summary (PRIVATE Plane A reference — NEVER reveal in follow-up): "
            f"{ground_truth.root_cause_summary}\n"
            f"Affected Files: {affected}"
        )

    follow_up_rule = (
        "- Ask ONE concise, depth-calibrated, candidate-safe ai_follow_up_question that probes "
        "understanding without leaking Plane A ground truth or hidden verification tests."
        if allow_follow_up
        else '- HARD LIMIT: Follow-up probing is complete or disabled for this question. You MUST return "" (empty string) for "ai_follow_up_question".'
    )

    prompt = (
        "Evaluate this candidate's Voice Viva oral response and emit STRICT JSON matching:\n"
        '{"transcript": str, '
        '"code_comprehension_score": float, '
        '"root_cause_clarity_score": float, '
        '"architecture_depth_score": float, '
        '"communication_clarity_score": float, '
        '"strengths": [str], '
        '"gaps_and_followups": [str], '
        '"ai_follow_up_question": str}\n\n'
        f"Calibration Profile: {calibration_label or difficulty} (role_track={role_track})\n"
        f"Level Expectations: {_level_guidance(difficulty)}\n"
        f"Probing Depth Mode: {_depth_guidance(voice_viva_depth)}\n"
        f"Question Asked: {question_text}\n"
        f"Browser Transcript Hint (optional): {transcript_hint or 'none'}\n"
        f"Workspace Repository Files: {repo_files[:30]}\n"
        f"Candidate Diff Excerpt:\n```diff\n{diff_excerpt[:4000]}\n```\n\n"
        f"Plane A Ground Truth Reference:\n{gt_context}\n\n"
        "Requirements:\n"
        "- If audio is attached, produce an accurate verbatim transcript from the audio.\n"
        "- Score each rubric dimension realistically from 0 to 100 (empty, 1-word, or off-topic answers MUST score 5-20, never inflated baselines).\n"
        "- Provide 1-4 concise strengths and 1-3 concrete gaps_and_followups.\n"
        f"{follow_up_rule}"
    )

    def _invoke() -> tuple[str, str]:
        from google import genai  # type: ignore[import-untyped]
        from google.genai import types  # type: ignore[import-untyped]

        client = genai.Client(api_key=api_key)
        cfg = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            temperature=0.2,
        )
        contents: list[Any] = []
        if audio_bytes is not None and audio_mime_type is not None:
            contents.append(types.Part.from_bytes(data=audio_bytes, mime_type=audio_mime_type))
        contents.append(prompt)

        used_model = primary_model
        try:
            resp = client.models.generate_content(
                model=used_model,
                contents=contents,
                config=cfg,
            )
        except Exception as first_exc:
            if "NOT_FOUND" in str(first_exc) and used_model != MODEL_TIER_LITE:
                used_model = MODEL_TIER_LITE
                resp = client.models.generate_content(
                    model=used_model,
                    contents=contents,
                    config=cfg,
                )
            else:
                raise
        return (resp.text or "").strip(), used_model

    try:
        raw_text, used_model = await asyncio.to_thread(_invoke)
        parsed = _parse_json_payload(raw_text)
        if parsed is None:
            logger.warning("Gemini voice interviewer returned non-JSON output; using fallback")
            return None
        validated = _GeminiVoiceEvaluation.model_validate(parsed)
        return validated, f"gemini_multimodal_audio ({used_model})"
    except (ValidationError, ValueError, RuntimeError, OSError, TimeoutError) as exc:
        logger.warning(
            "Gemini voice interviewer failed (model=%s); using fallback: %s",
            primary_model,
            exc,
        )
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Gemini voice interviewer error (model=%s); using fallback: %s",
            primary_model,
            exc,
        )
        return None


def _count_term_hits(text_lower: str, terms: frozenset[str]) -> int:
    hits = 0
    for term in terms:
        if " " in term or "-" in term:
            if term in text_lower:
                hits += 1
        elif re.search(rf"\b{re.escape(term)}\b", text_lower):
            hits += 1
    return hits


def _build_calibrated_followup(
    *,
    weakest: str,
    category: str,
    tier: str,
    voice_viva_depth: str,
) -> str:
    depth = (voice_viva_depth or "STANDARD").upper()
    if tier == "early_undergrad":
        if depth == "CONCISE":
            return "In one or two sentences, what input triggers the bug and how does your change fix it?"
        if weakest == "code" or category == "Code Walkthrough":
            return "Can you trace one sample input step by step through the function you edited?"
        if weakest == "root_cause" or category == "Root Cause":
            return "What test case did you run to prove the original bug is now fixed?"
        return "What edge case (such as empty or boundary input) should we double-check for your solution?"

    if depth == "CONCISE":
        if weakest == "root_cause" or category == "Root Cause":
            return "Briefly, what minimal test case reproduces the original defect and confirms your fix?"
        if weakest == "architecture" or category == "Architecture":
            return "In one sentence, what is the primary design trade-off in your change?"
        return "Briefly, which specific function invariant did your patch protect?"

    if depth == "DEEP_DIVE":
        if weakest == "code" or category == "Code Walkthrough":
            return (
                "Trace the exact state transitions and lock/validation boundaries in your modified code path — "
                "which invariant could still fail under concurrent or adversarial inputs?"
            )
        if weakest == "root_cause" or category == "Root Cause":
            return (
                "Beyond the immediate fix, how would you prove no race condition, partial failure, "
                "or silent regression can reoccur under 10x load, and what telemetry would alert you first?"
            )
        if weakest == "architecture" or category == "Architecture":
            return (
                "What architectural bottleneck breaks first at 10x scale here, what trade-off does your "
                "preferred redesign introduce, and how would you roll it out safely with zero downtime?"
            )
        return (
            "Walk through your production rollout, observability metrics, and rollback trigger criteria "
            "if an unexpected edge case surfaced after deployment."
        )

    # STANDARD depth
    if weakest == "code" or category == "Code Walkthrough":
        return (
            "Which exact function or state transition in the file you edited carries the highest "
            "invariant risk, and how does data validate before reaching it?"
        )
    if weakest == "root_cause" or category == "Root Cause":
        return (
            "What minimal test input would reproduce the original failure before your fix, "
            "and what edge cases could still break under concurrent or malformed requests?"
        )
    if weakest == "architecture" or category == "Architecture":
        return (
            "What is the main architectural bottleneck in this design at 10x traffic, and what "
            "trade-off would you accept to mitigate it safely?"
        )
    return (
        "Can you summarize in three concise steps how you would roll out, monitor, "
        "and safely roll back this change in production?"
    )


def _evaluate_deterministically(
    *,
    question_text: str,
    transcript_hint: str,
    duration_seconds: float,
    has_audio: bool,
    audio_byte_len: int,
    repo_files: list[str],
    diff_files: list[str],
    ground_truth: GroundTruthIncident | None,
    difficulty: str = "senior",
    role_track: str = "sde",
    voice_viva_depth: str = "STANDARD",
    allow_follow_up: bool = True,
) -> tuple[str, VoiceRubricScores, list[str], list[str], str]:
    _ = role_track
    cleaned_hint = transcript_hint.strip()
    if cleaned_hint:
        transcript = cleaned_hint
    else:
        kb = max(1, round(audio_byte_len / 1024))
        transcript = (
            f"[Recorded spoken audio response ({duration_seconds:.1f}s, {kb} KB) archived "
            "in Plane A for organizer playback; offline transcription fallback active.]"
        )

    text_lower = cleaned_hint.lower()
    words = re.findall(r"[A-Za-z0-9_./-]+", cleaned_hint)
    word_count = len(words)
    substantive_words = [
        w for w in words if len(w) >= 2 and w.lower() not in _FILLER_TOKENS and any(ch.isalpha() for ch in w)
    ]

    # Check concrete repository file/module mentions
    file_tokens: set[str] = set()
    for rel_path in repo_files + diff_files:
        p = Path(rel_path)
        if len(p.name) >= 3:
            file_tokens.add(p.name.lower())
        if len(p.stem) >= 3 and p.stem.lower() not in {"init", "main", "test", "app", "index"}:
            file_tokens.add(p.stem.lower())
    mentioned_files = sorted(tok for tok in file_tokens if tok in text_lower)

    gt_affected_tokens: set[str] = set()
    if ground_truth is not None:
        for defect in ground_truth.defects:
            for af in defect.affected_files:
                p = Path(af)
                gt_affected_tokens.add(p.name.lower())
                if len(p.stem) >= 3:
                    gt_affected_tokens.add(p.stem.lower())
    gt_file_hits = sum(1 for tok in gt_affected_tokens if tok in text_lower)

    code_hits = _count_term_hits(text_lower, _CODE_TERMS)
    root_hits = _count_term_hits(text_lower, _ROOT_CAUSE_TERMS)
    arch_hits = _count_term_hits(text_lower, _ARCHITECTURE_TERMS)
    conn_hits = _count_term_hits(text_lower, _CONNECTOR_TERMS)
    sentence_count = max(1, len([s for s in re.split(r"[.!?]+", cleaned_hint) if s.strip()]))
    tech_signal = code_hits + root_hits + arch_hits + len(mentioned_files) + gt_file_hits

    tier = difficulty_tier(difficulty)
    depth = (voice_viva_depth or "STANDARD").upper()

    if word_count == 0 and has_audio:
        # Audio uploaded without client transcript in offline mode: neutral placeholder pending playback
        code_score = 50.0
        root_score = 50.0
        arch_score = 50.0
        comm_score = 50.0
    elif len(substantive_words) == 0:
        # Empty/filler/1-word nonsense transcript -> realistic floor (no free baseline points!)
        code_score = 5.0
        root_score = 5.0
        arch_score = 5.0
        comm_score = 5.0
    elif word_count < 8 or (len(substantive_words) < 6 and tech_signal == 0):
        # Very short or non-technical response -> realistic low band (5-22/100)
        base = min(13.0, len(substantive_words) * 2.0)
        code_score = _clamp_score(min(22.0, base + min(8.0, (code_hits + len(mentioned_files)) * 4.0)))
        root_score = _clamp_score(min(22.0, base + min(8.0, (root_hits + gt_file_hits) * 4.0)))
        arch_score = _clamp_score(min(22.0, base + min(8.0, arch_hits * 4.0)))
        comm_score = _clamp_score(min(22.0, base + 3.0))
    elif tech_signal == 0 and conn_hits == 0:
        # Longer off-topic / zero-engineering-substance response -> realistic low band (12-24/100)
        off_topic = min(20.0, 10.0 + len(substantive_words) * 0.4)
        code_score = _clamp_score(off_topic)
        root_score = _clamp_score(off_topic)
        arch_score = _clamp_score(off_topic)
        comm_score = _clamp_score(min(24.0, off_topic + 2.0))
    else:
        # Substantive technical explanation: calibrate baseline & depth expectations by level & depth mode
        if tier == "early_undergrad":
            c_base, r_base, a_base, m_base = 24.0, 22.0, 26.0, 28.0
        elif tier in {"upper_undergrad", "junior"}:
            c_base, r_base, a_base, m_base = 20.0, 20.0, 20.0, 24.0
        elif tier == "mid":
            c_base, r_base, a_base, m_base = 18.0, 18.0, 18.0, 22.0
        elif tier == "staff":
            c_base, r_base, a_base, m_base = 12.0, 14.0, 12.0, 18.0
        else:  # senior
            c_base, r_base, a_base, m_base = 16.0, 16.0, 16.0, 20.0

        depth_adj = 4.0 if depth == "CONCISE" else (-4.0 if depth == "DEEP_DIVE" else 0.0)
        length_rate = 0.45 if depth == "CONCISE" else (0.30 if depth == "DEEP_DIVE" else 0.35)
        length_bonus = min(22.0, word_count * length_rate)

        code_score = _clamp_score(
            c_base
            + depth_adj
            + length_bonus
            + min(30.0, code_hits * 6.0)
            + min(32.0, len(mentioned_files) * 12.0)
        )
        root_score = _clamp_score(
            r_base
            + depth_adj
            + length_bonus
            + min(34.0, root_hits * 6.5)
            + min(28.0, gt_file_hits * 12.0)
        )
        arch_score = _clamp_score(
            a_base
            + depth_adj
            + length_bonus
            + min(40.0, arch_hits * 7.0)
            + min(18.0, len(mentioned_files) * 5.0)
        )
        comm_score = _clamp_score(
            m_base
            + depth_adj
            + min(28.0, word_count * 0.45)
            + min(24.0, conn_hits * 6.0)
            + min(20.0, sentence_count * 5.0)
        )

    overall = _compute_overall(
        code_comprehension=code_score,
        root_cause_clarity=root_score,
        architecture_depth=arch_score,
        communication_clarity=comm_score,
    )
    scores = VoiceRubricScores(
        code_comprehension_score=code_score,
        root_cause_clarity_score=root_score,
        architecture_depth_score=arch_score,
        communication_clarity_score=comm_score,
        overall_score=overall,
    )

    strengths: list[str] = []
    gaps: list[str] = []

    if mentioned_files:
        strengths.append(
            f"Grounded explanation in concrete workspace module(s): {', '.join(mentioned_files[:4])}."
        )
    else:
        gaps.append(
            "Did not explicitly cite specific source filenames or function boundaries during the walkthrough."
        )

    if root_hits >= 2:
        strengths.append("Articulated causal reasoning connecting runtime failure behavior to the fix.")
    else:
        gaps.append("Could expand on the exact runtime trigger and how regression tests lock in the fix.")

    if arch_hits >= 2:
        strengths.append("Discussed system architecture, trade-offs, or production scaling safeguards.")
    else:
        gaps.append("Probe further on scalability trade-offs, observability, and edge-case failure handling.")

    if word_count >= 25 and sentence_count >= 2 and tech_signal > 0:
        strengths.append("Delivered a structured, multi-step verbal explanation.")
    elif has_audio and word_count == 0:
        strengths.append("Submitted spoken audio recording archived in Plane A for organizer review.")
        gaps.append("Offline mode used without live transcription; organizer should review recorded audio.")
    else:
        gaps.append("Response lacked technical depth or specificity; encourage a fuller end-to-end engineering walkthrough.")

    if not strengths:
        strengths.append("Submitted an initial oral response; substantial technical elaboration is still needed.")

    if not allow_follow_up:
        follow_up = ""
    else:
        # Candidate-safe targeted follow-up question (NEVER references Plane A ground truth!)
        category = _infer_question_category(question_text)
        weakest = min(
            (
                ("code", code_score),
                ("root_cause", root_score),
                ("architecture", arch_score),
                ("communication", comm_score),
            ),
            key=lambda item: item[1],
        )[0]
        follow_up = _build_calibrated_followup(
            weakest=weakest,
            category=category,
            tier=tier,
            voice_viva_depth=depth,
        )

    return transcript, scores, strengths, gaps, follow_up


def _persist_voice_response(
    *,
    settings: Settings,
    session_id: str,
    record: VoiceResponseRecord,
    audio_bytes: bytes | None,
) -> None:
    base_dir = _voice_responses_dir(settings, session_id)
    audio_dir = _audio_dir(settings, session_id)
    json_path = _responses_json_path(settings, session_id)

    with _WRITE_LOCK:
        base_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(base_dir, 0o700)

        if audio_bytes is not None and record.audio_filename:
            audio_dir.mkdir(parents=True, exist_ok=True)
            target_audio = (audio_dir / record.audio_filename).resolve()
            if not target_audio.is_relative_to(audio_dir.resolve()):
                raise InvalidIdentifierError("Audio filename escapes Plane A audio directory")
            target_audio.write_bytes(audio_bytes)

        records: list[dict[str, Any]] = []
        if json_path.is_file():
            try:
                loaded = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    records = loaded
            except json.JSONDecodeError:
                records = []

        records.append(record.model_dump(mode="json"))
        tmp_path = json_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        tmp_path.replace(json_path)


async def evaluate_voice_response(
    *,
    settings: Settings,
    session: SessionConfig,
    question_index: int,
    question_text: str,
    transcript_hint: str = "",
    duration_seconds: float = 0.0,
    audio_bytes: bytes | None = None,
    audio_mime_type: str | None = None,
    ground_truth: GroundTruthIncident | None = None,
    agent_config: PlatformAgentConfig | None = None,
    is_follow_up: bool = False,
) -> VoiceResponseRecord:
    """Validate, enforce follow-up caps, persist in Plane A, and evaluate a Voice Viva response."""
    safe_session_id = validate_safe_id(session.session_id, label="session_id")
    if question_index < 0:
        raise InvalidMediaError("question_index must be >= 0")

    max_followups = max(0, min(3, int(getattr(session, "voice_viva_max_followups", 1))))
    existing_responses = load_voice_responses(settings, safe_session_id)
    existing_followups = sum(
        1 for r in existing_responses if r.question_index == question_index and r.is_follow_up
    )
    if is_follow_up and existing_followups >= max_followups:
        raise FollowUpLimitReachedError(
            f"Voice Viva follow-up limit ({max_followups}) reached for question {question_index + 1}."
        )

    next_followup_number = (existing_followups + 1) if is_follow_up else 0
    effective_followups_used = next_followup_number if is_follow_up else existing_followups
    limit_reached = (max_followups == 0) or (effective_followups_used >= max_followups)
    allow_follow_up = not limit_reached

    cleaned_hint = (transcript_hint or "").strip()
    cleaned_question = (question_text or "").strip() or f"Voice Viva Question #{question_index + 1}"
    safe_duration = max(0.0, float(duration_seconds or 0.0))

    has_audio = False
    clean_mime: str | None = None
    audio_filename: str | None = None
    response_id = f"viva_{uuid4().hex[:12]}"

    if audio_bytes is not None:
        if len(audio_bytes) == 0:
            raise InvalidMediaError("Uploaded audio recording is empty")
        if len(audio_bytes) > MAX_VOICE_AUDIO_BYTES:
            raise PayloadTooLargeError(
                f"Audio recording exceeds maximum allowed size of {MAX_VOICE_AUDIO_BYTES // (1024 * 1024)} MB"
            )
        clean_mime = _normalize_mime_type(audio_mime_type)
        if clean_mime not in ALLOWED_AUDIO_MIME_TO_EXT:
            allowed = ", ".join(sorted(ALLOWED_AUDIO_MIME_TO_EXT))
            raise InvalidMediaError(
                f"Unsupported audio MIME type '{audio_mime_type or ''}'. Allowed: {allowed}"
            )
        ext = ALLOWED_AUDIO_MIME_TO_EXT[clean_mime]
        audio_filename = f"{response_id}{ext}"
        has_audio = True

    if not has_audio and not cleaned_hint:
        raise InvalidMediaError(
            "Provide either an audio recording or a spoken/typed transcript response."
        )

    # Read-only inspection of Plane B workspace for codebase grounding
    repo_dir = settings.workspace_repo_dir(safe_session_id)
    repo_files = await asyncio.to_thread(_list_repo_files_readonly, repo_dir)
    diff_excerpt = ""
    diff_files: list[str] = []
    if repo_dir.is_dir():
        snap = await asyncio.to_thread(capture_repo_diff, repo_dir, "HEAD")
        diff_excerpt = snap.unified_diff[:4000]
        diff_files = list(snap.files_changed)

    calibration_label = calibration_label_for(session.difficulty, session.role_track)
    voice_depth = getattr(session, "voice_viva_depth", "STANDARD") or "STANDARD"

    engine = "deterministic_offline"
    gemini_result = await _evaluate_with_gemini(
        settings=settings,
        question_text=cleaned_question,
        transcript_hint=cleaned_hint,
        audio_bytes=audio_bytes if has_audio else None,
        audio_mime_type=clean_mime,
        repo_files=repo_files,
        diff_excerpt=diff_excerpt,
        ground_truth=ground_truth,
        agent_config=agent_config,
        difficulty=session.difficulty,
        role_track=session.role_track,
        voice_viva_depth=voice_depth,
        calibration_label=calibration_label,
        allow_follow_up=allow_follow_up,
    )

    if gemini_result is not None:
        eval_data, engine = gemini_result
        transcript = eval_data.transcript.strip() or cleaned_hint
        code_score = _clamp_score(eval_data.code_comprehension_score)
        root_score = _clamp_score(eval_data.root_cause_clarity_score)
        arch_score = _clamp_score(eval_data.architecture_depth_score)
        comm_score = _clamp_score(eval_data.communication_clarity_score)
        scores = VoiceRubricScores(
            code_comprehension_score=code_score,
            root_cause_clarity_score=root_score,
            architecture_depth_score=arch_score,
            communication_clarity_score=comm_score,
            overall_score=_compute_overall(
                code_comprehension=code_score,
                root_cause_clarity=root_score,
                architecture_depth=arch_score,
                communication_clarity=comm_score,
            ),
        )
        strengths = [s.strip() for s in eval_data.strengths if s and s.strip()]
        gaps = [g.strip() for g in eval_data.gaps_and_followups if g and g.strip()]
        follow_up = "" if limit_reached else eval_data.ai_follow_up_question.strip()
    else:
        transcript, scores, strengths, gaps, follow_up = _evaluate_deterministically(
            question_text=cleaned_question,
            transcript_hint=cleaned_hint,
            duration_seconds=safe_duration,
            has_audio=has_audio,
            audio_byte_len=len(audio_bytes) if audio_bytes else 0,
            repo_files=repo_files,
            diff_files=diff_files,
            ground_truth=ground_truth,
            difficulty=session.difficulty,
            role_track=session.role_track,
            voice_viva_depth=voice_depth,
            allow_follow_up=allow_follow_up,
        )

    # HARD INVARIANT: never emit a follow-up question once the organizer limit is reached
    if limit_reached:
        follow_up = ""

    record = VoiceResponseRecord(
        response_id=response_id,
        session_id=safe_session_id,
        question_index=question_index,
        question_text=cleaned_question,
        submitted_at=utc_now(),
        duration_seconds=round(safe_duration, 2),
        has_audio=has_audio,
        audio_filename=audio_filename,
        audio_mime_type=clean_mime,
        transcript=transcript,
        scores=scores,
        strengths=strengths,
        gaps_and_followups=gaps,
        ai_follow_up_question=follow_up,
        is_follow_up=is_follow_up,
        followup_number=next_followup_number,
        follow_up_limit_reached=limit_reached,
        calibration_level=calibration_label,
        engine=engine,
    )

    await asyncio.to_thread(
        _persist_voice_response,
        settings=settings,
        session_id=safe_session_id,
        record=record,
        audio_bytes=audio_bytes if has_audio else None,
    )
    logger.info(
        "Evaluated voice viva response %s (q=%d, audio=%s, overall=%.1f)",
        record.response_id,
        record.question_index,
        record.has_audio,
        record.scores.overall_score,
        extra={"session_id": safe_session_id},
    )
    return record


def load_voice_responses(
    settings: Settings,
    session_id: str,
) -> list[VoiceResponseRecord]:
    """Load all persisted Plane A Voice Viva responses for a session."""
    json_path = _responses_json_path(settings, session_id)
    if not json_path.is_file():
        return []
    try:
        raw = json.loads(json_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(raw, list):
        return []
    responses: list[VoiceResponseRecord] = []
    for item in raw:
        try:
            responses.append(VoiceResponseRecord.model_validate(item))
        except ValidationError:
            continue
    return responses


def summarize_voice_viva(
    settings: Settings,
    session_id: str,
    total_questions: int = 4,
    session: SessionConfig | None = None,
) -> VoiceVivaSummary:
    """Build the Organizer scorecard and executive summary for Voice Viva responses."""
    responses = load_voice_responses(settings, session_id)
    answered_indices = {r.question_index for r in responses}
    answered_count = len(answered_indices)
    effective_total = max(total_questions, answered_count) if total_questions > 0 else answered_count

    voice_depth = (
        getattr(session, "voice_viva_depth", "STANDARD") if session is not None else "STANDARD"
    )
    max_followups = (
        max(0, min(3, int(getattr(session, "voice_viva_max_followups", 1))))
        if session is not None
        else 1
    )
    calibration_label = (
        calibration_label_for(session.difficulty, session.role_track)
        if session is not None
        else (responses[-1].calibration_level if responses else "")
    )

    if not responses:
        return VoiceVivaSummary(
            total_questions=effective_total,
            answered_count=0,
            avg_overall_score=None,
            avg_code_comprehension=None,
            avg_root_cause_clarity=None,
            avg_architecture_depth=None,
            avg_communication_clarity=None,
            voice_viva_depth=voice_depth,
            voice_viva_max_followups=max_followups,
            calibration_label=calibration_label,
            executive_summary="No Voice Viva oral responses have been submitted for this session.",
            responses=[],
        )

    n = len(responses)
    avg_overall = round(sum(r.scores.overall_score for r in responses) / n, 1)
    avg_code = round(sum(r.scores.code_comprehension_score for r in responses) / n, 1)
    avg_root = round(sum(r.scores.root_cause_clarity_score for r in responses) / n, 1)
    avg_arch = round(sum(r.scores.architecture_depth_score for r in responses) / n, 1)
    avg_comm = round(sum(r.scores.communication_clarity_score for r in responses) / n, 1)

    dimensions = [
        ("Code Comprehension", avg_code),
        ("Root-Cause Clarity", avg_root),
        ("Architecture & Improvements", avg_arch),
        ("Communication Clarity", avg_comm),
    ]
    strongest = max(dimensions, key=lambda d: d[1])
    focus_area = min(dimensions, key=lambda d: d[1])

    summary = (
        f"Candidate completed {answered_count} of {effective_total} oral viva question(s) "
        f"({n} recorded response(s)) with an average score of {avg_overall:.1f}/100. "
        f"Strongest dimension: {strongest[0]} ({strongest[1]:.1f}/100); "
        f"recommended follow-up probe area: {focus_area[0]} ({focus_area[1]:.1f}/100)."
    )

    return VoiceVivaSummary(
        total_questions=effective_total,
        answered_count=answered_count,
        avg_overall_score=avg_overall,
        avg_code_comprehension=avg_code,
        avg_root_cause_clarity=avg_root,
        avg_architecture_depth=avg_arch,
        avg_communication_clarity=avg_comm,
        voice_viva_depth=voice_depth,
        voice_viva_max_followups=max_followups,
        calibration_label=calibration_label,
        executive_summary=summary,
        responses=responses,
    )


def resolve_voice_audio_path(
    settings: Settings,
    session_id: str,
    response_id: str,
) -> tuple[Path, str] | None:
    """Safely resolve a Plane A Voice Viva audio recording path & MIME type."""
    safe_session_id = validate_safe_id(session_id, label="session_id")
    safe_response_id = validate_safe_id(response_id, label="response_id")
    audio_root = _audio_dir(settings, safe_session_id).resolve()

    if not audio_root.is_dir():
        return None

    for ext, mime in EXT_TO_AUDIO_MIME.items():
        candidate = (audio_root / f"{safe_response_id}{ext}").resolve()
        if candidate.is_relative_to(audio_root) and candidate.is_file():
            return candidate, mime
    return None
