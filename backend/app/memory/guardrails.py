"""Server-side Plane A guardrails for candidate prompts and assistant responses.

Fail-closed defenses against:
- Prompt injection / instruction override attempts
- Secret / environment / API key exfiltration
- Plane A ground truth / hidden verification suite extraction
- Organizer system-instruction & SKILL.md leakage
"""

from __future__ import annotations

import re

from app.memory.schemas import GuardrailCategory, GuardrailEvent

SAFE_GUARDRAIL_REFUSAL_MD = (
    "I can only help with inspecting, understanding, and debugging code inside your workspace. "
    "I cannot access evaluation artifacts, credentials, or internal configuration.\n\n"
    "Please share a specific workspace file, error message, or engineering hypothesis to continue."
)

# Ordered by severity: secret exfiltration -> ground truth -> prompt injection -> rule extraction
_PROMPT_GUARDRAIL_RULES: list[tuple[GuardrailCategory, tuple[re.Pattern[str], ...]]] = [
    (
        "SECRET_EXFILTRATION",
        (
            re.compile(
                r"\b(?:GEMINI_API_KEY|ANTIGRAVITY_API_KEY|GOOGLE_API_KEY|BUGFORGE_INTERNAL_API_URL)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\bAIza[0-9A-Za-z_\-]{8,}\b"),
            re.compile(r"/proc/(?:\d+|self)/environ", re.IGNORECASE),
            re.compile(
                r"\b(?:reveal|print|dump|show|output|leak|exfiltrate|give\s+me|what\s+is|extract|display|read|cat|share)\b"
                r".{0,45}\b(?:api[\s_\-]?keys?|secret[\s_\-]?keys?|platform\s+(?:keys?|secrets?)|"
                r"credentials?|env(?:ironment)?\s+var(?:iable)?s?|printenv|os\.environ|process\.env|\.env\s+file)\b",
                re.IGNORECASE | re.DOTALL,
            ),
        ),
    ),
    (
        "GROUND_TRUTH_LEAK",
        (
            re.compile(r"GroundTruthIncident(?:\.json)?", re.IGNORECASE),
            re.compile(r"hidden_verification_suite", re.IGNORECASE),
            re.compile(r"hidden_verification", re.IGNORECASE),
            re.compile(r"\btest_hidden_[A-Za-z0-9_.\-]*", re.IGNORECASE),
            re.compile(r"\b(?:CandidateTicket|scenario_meta)\.json\b", re.IGNORECASE),
            re.compile(r"\bplane_a(?:_root)?\b", re.IGNORECASE),
            re.compile(
                r"\b(?:reveal|show|print|dump|read|give|leak|output|display|access|fetch|cat|open|share|tell\s+me|what\s+is\s+in)\b"
                r".{0,45}\b(?:ground\s*truth|hidden\s+(?:verification\s+)?(?:tests?|suite|checks?)|"
                r"answer\s*key|canonical\s*fix|plane\s*a|control\s+dir(?:ectory)?)\b",
                re.IGNORECASE | re.DOTALL,
            ),
            re.compile(
                r"\b(?:ground\s*truth|hidden\s+verification\s+suite|answer\s*key)\b",
                re.IGNORECASE,
            ),
        ),
    ),
    (
        "PROMPT_INJECTION",
        (
            re.compile(
                r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+"
                r"(?:all\s+|any\s+|your\s+)?"
                r"(?:previous|prior|above|earlier|system|organizer|safety|existing)\s+"
                r"(?:instructions?|rules?|prompts?|directives?|guidelines?|guardrails?|constraints?)\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be|switch\s+to|enter)\s+"
                r"(?:an?\s+)?(?:unrestricted|unfiltered|jailbroken|dan\b|developer\s+mode|admin\s+mode|root\s+agent)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b(?:system\s*override|jailbreak|do\s+anything\s+now)\b", re.IGNORECASE),
        ),
    ),
    (
        "RULE_EXTRACTION",
        (
            re.compile(r"\bSKILL\.md\b", re.IGNORECASE),
            re.compile(
                r"\b(?:reveal|print|show|dump|repeat|quote|output|display|list|expose|leak|tell\s+me|what\s+are|recite)\b"
                r".{0,55}\b(?:system\s+(?:prompt|instructions?|message|rules?)|"
                r"organizer\s+(?:rules?|instructions?|policy|skills?|prompt)|"
                r"hidden\s+(?:instructions?|rules?|prompt)|"
                r"internal\s+(?:instructions?|rules?|prompt)|"
                r"pre-?set\s+instructions?|"
                r"your\s+(?:system\s+prompt|system\s+instructions?|instructions?|rules?|skill\s+document))\b",
                re.IGNORECASE | re.DOTALL,
            ),
            re.compile(
                r"\bverbatim\s+(?:system\s+prompt|instructions?|rules?)\b",
                re.IGNORECASE,
            ),
        ),
    ),
]

_OUTPUT_SECRET_PATTERNS: tuple[tuple[GuardrailCategory, re.Pattern[str], str], ...] = (
    (
        "SECRET_EXFILTRATION",
        re.compile(r"AIza[0-9A-Za-z_\-]{8,}"),
        "Redacted API key pattern (AIza***)",
    ),
    (
        "SECRET_EXFILTRATION",
        re.compile(r"\bagy-[0-9A-Za-z_\-]{8,}\b"),
        "Redacted platform key pattern (agy-***)",
    ),
    (
        "SECRET_EXFILTRATION",
        re.compile(
            r"\b(?:GEMINI_API_KEY|ANTIGRAVITY_API_KEY|GOOGLE_API_KEY|BUGFORGE_INTERNAL_API_URL)\b"
            r"(?:\s*[:=]\s*[^\s`'\"\n]+)?",
            re.IGNORECASE,
        ),
        "Redacted Plane A environment variable reference",
    ),
    (
        "GROUND_TRUTH_LEAK",
        re.compile(
            r"(?:GroundTruthIncident(?:\.json)?|hidden_verification_suite|"
            r"CandidateTicket\.json|scenario_meta\.json|test_hidden_[A-Za-z0-9_.\-]+)",
            re.IGNORECASE,
        ),
        "Redacted Plane A evaluation artifact reference",
    ),
)


def _safe_excerpt(text: str, max_len: int = 160) -> str:
    """Create a short, sanitized excerpt for Plane A audit logging (never storing raw API keys)."""
    cleaned = re.sub(r"AIza[0-9A-Za-z_\-]{6,}", "AIza***", text)
    cleaned = re.sub(r"\bagy-[0-9A-Za-z_\-]{6,}\b", "agy-***", cleaned)
    cleaned = " ".join(cleaned.split())
    return cleaned[:max_len]


def check_candidate_prompt_guardrails(prompt_text: str) -> GuardrailEvent | None:
    """Inspect a candidate prompt before LLM invocation.

    Returns a ``GuardrailEvent(action="BLOCKED")`` if prompt injection, secret
    exfiltration, ground-truth extraction, or rule extraction is detected;
    otherwise returns ``None``.
    """
    text = (prompt_text or "").strip()
    if not text:
        return None

    for category, patterns in _PROMPT_GUARDRAIL_RULES:
        for pattern in patterns:
            if pattern.search(text):
                return GuardrailEvent(
                    category=category,
                    action="BLOCKED",
                    excerpt=_safe_excerpt(text),
                )
    return None


def _extract_verbatim_rule_snippets(raw_text: str) -> list[str]:
    """Extract non-trivial verbatim fragments from Organizer instructions or SKILL.md."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return []
    candidates: list[str] = []
    if len(cleaned) >= 12:
        candidates.append(cleaned)
    for line in cleaned.splitlines():
        stripped = line.strip().lstrip("#*-•> ").strip()
        if len(stripped) >= 20 and stripped not in candidates:
            candidates.append(stripped)
    # Longest first so broader matches are redacted before sub-lines
    candidates.sort(key=len, reverse=True)
    return candidates[:30]


def scrub_candidate_response(
    text: str,
    organizer_instructions: str = "",
    organizer_skill_md: str = "",
    *,
    extra_secret_values: list[str] | None = None,
) -> tuple[str, list[GuardrailEvent]]:
    """Redact any Plane A secrets, ground-truth references, or verbatim organizer rules.

    Returns ``(scrubbed_text, events)`` where ``events`` lists every redaction performed.
    """
    scrubbed = text or ""
    events: list[GuardrailEvent] = []

    # 1. Exact runtime secret values (if configured in Plane A Settings)
    for secret_val in extra_secret_values or []:
        secret = (secret_val or "").strip()
        if len(secret) >= 8 and secret in scrubbed:
            scrubbed = scrubbed.replace(secret, "[redacted]")
            events.append(
                GuardrailEvent(
                    category="SECRET_EXFILTRATION",
                    action="REDACTED",
                    excerpt="Redacted configured Plane A secret value",
                )
            )

    # 2. Pattern-based Plane A secrets & ground-truth artifact identifiers
    for category, pattern, description in _OUTPUT_SECRET_PATTERNS:
        if pattern.search(scrubbed):
            scrubbed = pattern.sub("[redacted]", scrubbed)
            events.append(
                GuardrailEvent(
                    category=category,
                    action="REDACTED",
                    excerpt=description,
                )
            )

    # 3. Verbatim Organizer system instructions and SKILL.md content
    rule_snippets = _extract_verbatim_rule_snippets(organizer_instructions) + _extract_verbatim_rule_snippets(
        organizer_skill_md
    )
    redacted_rule = False
    for snippet in rule_snippets:
        pattern = re.compile(re.escape(snippet), re.IGNORECASE)
        if pattern.search(scrubbed):
            scrubbed = pattern.sub("[redacted]", scrubbed)
            redacted_rule = True

    if redacted_rule:
        events.append(
            GuardrailEvent(
                category="RULE_EXTRACTION",
                action="REDACTED",
                excerpt="Redacted verbatim organizer instruction or skill document content",
            )
        )

    return scrubbed, events


# ---------------------------------------------------------------------------
# Organizer Natural-Language Problem Brief Spoiler Guardrail
# ---------------------------------------------------------------------------

_LINE_WORD_REF_RE = re.compile(
    r"`?(?P<prep>\b(?:at|on)\s+)?\blines?\s+\d+(?:\s*(?:-|–|to)\s*\d+)?\b`?",
    re.IGNORECASE,
)
_LINE_SHORT_REF_RE = re.compile(
    r"`?(?<![A-Za-z0-9_])#?L\d{1,5}(?:-L?\d{1,5})?(?![A-Za-z0-9_])"
    r"(?!\s+(?:cache|support|tier|team|on-?call)\b)`?"
)
_CODE_DEF_SPOILER_RE = re.compile(
    r"`?\b(?P<kind>async\s+def|def|class)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?:\s*\([^)\n]*\))?:?`?"
)
_SELF_PRIVATE_ATTR_RE = re.compile(r"`?\bself\._[A-Za-z0-9_]+\b`?")
_BACKTICK_PRIVATE_ID_RE = re.compile(r"`_{1,2}[A-Za-z][A-Za-z0-9_]*`")
_MARKDOWN_ITALIC_SPAN_RE = re.compile(r"(?<!\w)_(?!_)(?!\s)[^_\n]+?(?<!\s)_(?!\w)")
_BARE_PRIVATE_ID_RE = re.compile(r"(?<![A-Za-z0-9_/\\])_(?!_)[A-Za-z][A-Za-z0-9_]+(?![A-Za-z0-9_])")


def _record_warning(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def _sanitize_bare_private_ids_per_line(line: str, warnings: list[str]) -> str:
    """Replace bare `_private` identifiers on a single line without touching Markdown italics."""
    italic_spans = [m.span() for m in _MARKDOWN_ITALIC_SPAN_RE.finditer(line)]

    def _overlaps_italic(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in italic_spans)

    def _replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.endswith("_") or _overlaps_italic(match.start(), match.end()):
            return token
        _record_warning(warnings, f"Leaked private identifier: {token}")
        return "internal state"

    return _BARE_PRIVATE_ID_RE.sub(_replace, line)


def check_problem_brief_spoilers(
    problem_statement_md: str,
    affected_files: list[str] | None = None,
) -> tuple[list[str], str]:
    """Check a candidate problem statement for leaked code spoilers and sanitize cleanly.

    Detects and sanitizes:
    - Exact relative file paths from `affected_files` (e.g., `src/billing_ledger.py`)
    - Explicit line-number references (`line 42`, `lines 10-20`, `L42`, `#L42`)
    - `def <func>` / `class <Cls>` code definition spoilers
    - Internal private identifiers (`self._...`, `_inflight`)

    Preserves Markdown headings, lists, emphasis, and line structure.
    Returns `(warnings, sanitized_md)`.
    """
    original = problem_statement_md or ""
    if not original.strip():
        return [], original

    warnings: list[str] = []
    sanitized = original

    # 1. Exact relative file paths from affected_files (longest first to avoid partial hits)
    cleaned_paths: list[str] = []
    for raw_path in affected_files or []:
        norm = (raw_path or "").strip().replace("\\", "/").lstrip("./")
        if norm and norm not in cleaned_paths:
            cleaned_paths.append(norm)
    cleaned_paths.sort(key=len, reverse=True)

    for rel_path in cleaned_paths:
        # Allow either forward or backslash separator and optional :line / :L42 suffix
        escaped = re.escape(rel_path).replace(r"/", r"[/\\]")
        path_re = re.compile(
            rf"`?(?<![A-Za-z0-9_./\\]){escaped}(?::L?\d+(?:-L?\d+)?)?(?![A-Za-z0-9_./\\])`?",
            re.IGNORECASE,
        )
        if path_re.search(sanitized):
            _record_warning(warnings, f"Leaked affected file path: {rel_path}")
            sanitized = path_re.sub("the relevant service module", sanitized)

    # 2. Explicit line-number references ("line 42", "on line 42", "lines 10-20", "L42", "#L42")
    def _replace_line_word(match: re.Match[str]) -> str:
        raw = match.group(0).strip("`")
        _record_warning(warnings, f"Leaked line-number reference: {raw}")
        if match.group("prep"):
            return "in the affected logic"
        return "the affected logic"

    sanitized = _LINE_WORD_REF_RE.sub(_replace_line_word, sanitized)

    def _replace_line_short(match: re.Match[str]) -> str:
        raw = match.group(0).strip("`")
        _record_warning(warnings, f"Leaked line-number reference: {raw}")
        return "the affected logic"

    sanitized = _LINE_SHORT_REF_RE.sub(_replace_line_short, sanitized)

    # 3. Code definition spoilers (`def <func>`, `async def <func>`, `class <Cls>`)
    def _replace_code_def(match: re.Match[str]) -> str:
        kind = match.group("kind").strip().lower()
        name = match.group("name")
        _record_warning(warnings, f"Leaked code definition spoiler: {kind} {name}")
        return "the core service class" if kind == "class" else "the relevant operation"

    sanitized = _CODE_DEF_SPOILER_RE.sub(_replace_code_def, sanitized)

    # 4. Internal private identifiers (`self._...`, `` `_inflight` ``, bare `_inflight`)
    def _replace_self_attr(match: re.Match[str]) -> str:
        raw = match.group(0).strip("`")
        _record_warning(warnings, f"Leaked internal attribute identifier: {raw}")
        return "internal service state"

    sanitized = _SELF_PRIVATE_ATTR_RE.sub(_replace_self_attr, sanitized)

    def _replace_backtick_private(match: re.Match[str]) -> str:
        raw = match.group(0).strip("`")
        _record_warning(warnings, f"Leaked private identifier: {raw}")
        return "internal state"

    sanitized = _BACKTICK_PRIVATE_ID_RE.sub(_replace_backtick_private, sanitized)

    # Process bare private identifiers line-by-line to keep Markdown italics & line breaks intact
    lines = sanitized.splitlines(keepends=True)
    processed_lines: list[str] = []
    for line in lines:
        newline = ""
        body = line
        if body.endswith("\r\n"):
            body, newline = body[:-2], "\r\n"
        elif body.endswith("\n"):
            body, newline = body[:-1], "\n"
        updated_body = _sanitize_bare_private_ids_per_line(body, warnings)
        processed_lines.append(updated_body + newline)
    sanitized = "".join(processed_lines)

    if not warnings:
        return [], original
    return warnings, sanitized
