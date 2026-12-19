"""Book-quality Assessment Dossier engine for Organizer Workspace Studio (Plane A only).

Persists and synthesizes publication-grade organizer assessment guides
(`assessment_dossier.json`) strictly inside Plane A (`ground_truth_dir`), never inside
the Plane B candidate workspace.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.ingestion.git_ops import is_ephemeral_artifact_path
from app.schemas.assessment import AssessmentConfig
from app.schemas.common import utc_now
from app.schemas.incident import GroundTruthIncident, IncidentTicket

ChangeType = Literal["created", "modified", "deleted"]

_DIFF_GIT_RE = re.compile(r'^diff --git (?:"?a/(.+?)"?) (?:"?b/(.+?)"?)$')
_TEST_FUNC_RE = re.compile(r"^\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)\s*\(", re.MULTILINE)
_JS_TEST_RE = re.compile(r"""(?:test|it)\s*\(\s*['"`]([^'"`]+)['"`]""")
_GO_TEST_RE = re.compile(r"^\s*func\s+(Test[A-Za-z0-9_]+)\s*\(", re.MULTILINE)

_ROLE_TRACK_LABELS: dict[str, str] = {
    "sde": "Software Engineering (Backend & Systems)",
    "devops": "DevOps & Site Reliability Engineering",
    "security": "Application & Infrastructure Security",
    "qa": "Quality Engineering & Test Automation",
}

_TASK_TYPE_LABELS: dict[str, str] = {
    "BUG_FIX": "Production Incident Diagnosis & Bug Fix",
    "FEATURE_IMPLEMENTATION": "Feature Design & Implementation",
    "REFACTORING": "Architectural Refactoring & Reliability Hardening",
    "SECURITY_AUDIT": "Security Vulnerability Triage & Remediation",
    "PERFORMANCE_OPTIMIZATION": "Performance Profiling & Optimization",
}


class ProficiencyRubricLevel(BaseModel):
    """A single observable proficiency band in the Organizer's grading rubric."""

    level: str = Field(min_length=1, max_length=80)
    score_range: str = Field(min_length=1, max_length=40)
    signals: list[str] = Field(default_factory=list)


class FileChangeSummary(BaseModel):
    """Structured per-file change summary paired with a plain-English explanation."""

    path: str = Field(min_length=1, max_length=512)
    change_type: ChangeType = "modified"
    lines_added: int = Field(default=0, ge=0)
    lines_removed: int = Field(default=0, ge=0)
    purpose_summary: str = ""


class AssessmentDossier(BaseModel):
    """Book-quality Organizer Assessment Guide stored strictly in Plane A."""

    title: str
    executive_overview: str
    what_was_built_or_injected: str
    candidate_problem_statement_md: str
    how_candidate_is_evaluated: str
    proficiency_rubric: list[ProficiencyRubricLevel] = Field(default_factory=list)
    reference_solution_walkthrough: str
    hidden_tests_explained: list[str] = Field(default_factory=list)
    modified_files_summary: list[FileChangeSummary] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=utc_now)


def dossier_path(ground_truth_dir: Path) -> Path:
    """Return strictly Plane A path for an assessment's persisted dossier."""
    return (ground_truth_dir / "assessment_dossier.json").resolve()


def _clean_rel_path(raw: str) -> str:
    cleaned = (raw or "").strip().strip('"').strip("'").replace("\\", "/")
    if cleaned.startswith(("a/", "b/")):
        cleaned = cleaned[2:]
    return cleaned.lstrip("./")


def parse_diff_file_stats(diff_text: str) -> dict[str, tuple[str, int, int]]:
    """Parse a unified git diff into `{rel_path: (change_type, lines_added, lines_removed)}`.

    Cleanly ignores ephemeral cache/bytecode artifacts (`__pycache__`, `.pyc`, etc.).
    """
    if not diff_text or not diff_text.strip():
        return {}

    stats: dict[str, tuple[str, int, int]] = {}
    current_path: str | None = None
    fallback_old_path: str | None = None
    change_type: ChangeType = "modified"
    added = 0
    removed = 0
    in_hunk = False

    def _flush() -> None:
        nonlocal current_path, fallback_old_path, change_type, added, removed, in_hunk
        chosen = current_path or fallback_old_path
        if chosen:
            norm = _clean_rel_path(chosen)
            if norm and norm != "/dev/null" and not is_ephemeral_artifact_path(norm):
                prev = stats.get(norm)
                if prev is None:
                    stats[norm] = (change_type, added, removed)
                else:
                    stats[norm] = (change_type, prev[1] + added, prev[2] + removed)
        current_path = None
        fallback_old_path = None
        change_type = "modified"
        added = 0
        removed = 0
        in_hunk = False

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            _flush()
            match = _DIFF_GIT_RE.match(line)
            if match:
                fallback_old_path = match.group(1)
                current_path = match.group(2)
            continue

        if line.startswith("new file mode "):
            change_type = "created"
            continue
        if line.startswith("deleted file mode "):
            change_type = "deleted"
            continue

        if line.startswith("--- "):
            raw_old = line[4:].split("\t", 1)[0].strip()
            if raw_old == "/dev/null":
                change_type = "created"
            else:
                if current_path is None and fallback_old_path is None:
                    _flush()
                fallback_old_path = _clean_rel_path(raw_old)
            continue

        if line.startswith("+++ "):
            raw_new = line[4:].split("\t", 1)[0].strip()
            if raw_new == "/dev/null":
                change_type = "deleted"
                if fallback_old_path:
                    current_path = fallback_old_path
            else:
                current_path = _clean_rel_path(raw_new)
            continue

        if line.startswith("@@ "):
            in_hunk = True
            continue

        if in_hunk:
            if line.startswith("+") and not line.startswith("+++"):
                added += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed += 1

    _flush()
    return stats


def default_proficiency_rubric(role_track: str = "sde") -> list[ProficiencyRubricLevel]:
    """Return a concrete 3-tier observable engineering rubric tailored to the role track."""
    track = (role_track or "sde").lower()
    domain_focus = {
        "sde": "application state transitions, boundary conditions, and invariant preservation",
        "devops": "deployment reliability, configuration correctness, and safe operational recovery",
        "security": "threat modeling, access-control enforcement, and defense-in-depth remediation",
        "qa": "systematic fault reproduction, edge-case coverage, and regression prevention",
    }.get(track, "runtime behavior, edge-case correctness, and maintainable code changes")

    return [
        ProficiencyRubricLevel(
            level="Foundation",
            score_range="0–54",
            signals=[
                "Makes ad-hoc or speculative edits without first reproducing the failure reliably.",
                "Addresses surface symptoms with brittle patches rather than isolating the underlying root cause.",
                "Leaves key edge cases untested or fails core checks in the hidden verification suite.",
                "Relies on generic, high-level AI prompts without validating generated code against workspace behavior.",
            ],
        ),
        ProficiencyRubricLevel(
            level="Proficient",
            score_range="55–79",
            signals=[
                "Reproduces the reported incident methodically and traces execution across the affected modules.",
                f"Resolves the primary defect around {domain_focus} cleanly with minimal unintended side effects.",
                "Passes baseline and primary hidden verification checks, adding targeted regression tests.",
                "Uses the AI assistant purposefully for hypothesis checks while independently verifying edits.",
            ],
        ),
        ProficiencyRubricLevel(
            level="Strong / Senior",
            score_range="80–100",
            signals=[
                "Demonstrates disciplined scientific debugging: forms falsifiable hypotheses, narrows root cause rapidly, and verifies assumptions.",
                f"Delivers an idiomatic, surgical fix that handles all boundary conditions in {domain_focus} without breaking callers.",
                "Passes 100% of hidden verification checks and writes clear, comprehensive regression tests covering subtle failure modes.",
                "Exhibits high-leverage AI collaboration: frames precise technical context, critically reviews suggestions, and validates every change.",
            ],
        ),
    ]


def parse_proficiency_rubric_json(
    raw: str,
    *,
    role_track: str = "sde",
) -> list[ProficiencyRubricLevel]:
    """Parse an optional JSON string or structured text into 3 ProficiencyRubricLevel tiers."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return default_proficiency_rubric(role_track)

    # Strip optional markdown code fences
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    parsed_levels: list[ProficiencyRubricLevel] = []
    try:
        data = json.loads(cleaned)
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    level_name = str(item.get("level") or item.get("tier") or "").strip()
                    score_range = str(item.get("score_range") or item.get("range") or "").strip()
                    raw_signals = item.get("signals") or item.get("behaviors") or []
                    if isinstance(raw_signals, str):
                        signals = [s.strip() for s in raw_signals.splitlines() if s.strip()]
                    elif isinstance(raw_signals, list):
                        signals = [str(s).strip() for s in raw_signals if str(s).strip()]
                    else:
                        signals = []
                    if level_name and signals:
                        parsed_levels.append(
                            ProficiencyRubricLevel(
                                level=level_name[:80],
                                score_range=(score_range or "—")[:40],
                                signals=signals[:6],
                            )
                        )
        elif isinstance(data, dict):
            defaults = {
                "foundation": "0–54",
                "proficient": "55–79",
                "strong": "80–100",
            }
            for key, val in data.items():
                level_name = str(key).strip()
                if isinstance(val, dict):
                    score_range = str(val.get("score_range") or "").strip()
                    raw_signals = val.get("signals") or []
                elif isinstance(val, list):
                    score_range = ""
                    raw_signals = val
                elif isinstance(val, str):
                    score_range = ""
                    raw_signals = [val]
                else:
                    continue
                if not score_range:
                    low = level_name.lower()
                    score_range = next(
                        (rng for tok, rng in defaults.items() if tok in low),
                        "—",
                    )
                signals = [str(s).strip() for s in raw_signals if str(s).strip()]
                if level_name and signals:
                    parsed_levels.append(
                        ProficiencyRubricLevel(
                            level=level_name[:80],
                            score_range=score_range[:40],
                            signals=signals[:6],
                        )
                    )
    except (ValueError, TypeError):
        parsed_levels = []

    if len(parsed_levels) >= 3:
        return parsed_levels[:3]

    fallback = default_proficiency_rubric(role_track)
    if not parsed_levels:
        return fallback

    # Fill missing tiers from defaults so the UI always has a complete 3-tier rubric
    existing_lower = {p.level.lower() for p in parsed_levels}
    for tier in fallback:
        if len(parsed_levels) >= 3:
            break
        if tier.level.lower() not in existing_lower:
            parsed_levels.append(tier)
    return parsed_levels[:3]


def infer_file_purpose(rel_path: str, change_type: str = "modified") -> str:
    """Produce a clear, human-readable fallback description for a workspace file."""
    low = rel_path.lower()
    name = Path(rel_path).name
    if name == "__init__.py":
        return "Python package initializer exposing the service module."
    if "test" in low or low.startswith("tests/") or "/tests/" in low:
        verb = "Baseline test suite created" if change_type == "created" else "Test suite updated"
        return f"{verb} to validate core service functionality."
    if name.lower().startswith("readme") or low.endswith(".md"):
        return "Repository documentation and local execution instructions."
    if low.endswith((".json", ".yaml", ".yml", ".toml", ".ini", ".env.example")):
        return "Project configuration and runtime metadata."
    if "dockerfile" in low or "docker-compose" in low:
        return "Container build and runtime environment configuration."
    verb = (
        "Created"
        if change_type == "created"
        else ("Removed" if change_type == "deleted" else "Updated")
    )
    return f"{verb} implementation module containing core service logic for this scenario."


def _merge_file_change_summaries(
    *,
    existing_summaries: list[FileChangeSummary],
    explicit_purpose_map: dict[str, str] | None,
    diff_stats: dict[str, tuple[str, int, int]],
    extra_files: list[str],
) -> list[FileChangeSummary]:
    """Merge diff line stats with existing or explicit plain-English file purpose summaries."""
    by_path: dict[str, FileChangeSummary] = {}
    ordered_paths: list[str] = []

    def _register(path: str) -> str:
        norm = _clean_rel_path(path)
        if not norm or is_ephemeral_artifact_path(norm):
            return ""
        if norm not in ordered_paths:
            ordered_paths.append(norm)
        return norm

    for item in existing_summaries:
        norm = _register(item.path)
        if not norm:
            continue
        by_path[norm] = FileChangeSummary(
            path=norm,
            change_type=item.change_type,
            lines_added=max(0, item.lines_added),
            lines_removed=max(0, item.lines_removed),
            purpose_summary=(item.purpose_summary or "").strip(),
        )

    purpose_lookup: dict[str, str] = {}
    for raw_k, raw_v in (explicit_purpose_map or {}).items():
        norm_k = _clean_rel_path(raw_k)
        val = (raw_v or "").strip()
        if norm_k and val and not is_ephemeral_artifact_path(norm_k):
            purpose_lookup[norm_k] = val
            _register(norm_k)

    for rel, (ctype, added, removed) in diff_stats.items():
        norm = _register(rel)
        if not norm:
            continue
        safe_ctype: ChangeType = (
            "created"
            if ctype == "created"
            else ("deleted" if ctype == "deleted" else "modified")
        )
        prev = by_path.get(norm)
        purpose = (
            purpose_lookup.get(norm)
            or (prev.purpose_summary if prev and prev.purpose_summary else "")
            or infer_file_purpose(norm, safe_ctype)
        )
        by_path[norm] = FileChangeSummary(
            path=norm,
            change_type=safe_ctype,
            lines_added=max(0, added),
            lines_removed=max(0, removed),
            purpose_summary=purpose,
        )

    for raw_path in extra_files:
        norm = _register(raw_path)
        if not norm:
            continue
        if norm not in by_path:
            purpose = purpose_lookup.get(norm) or infer_file_purpose(norm, "modified")
            by_path[norm] = FileChangeSummary(
                path=norm,
                change_type="modified",
                lines_added=0,
                lines_removed=0,
                purpose_summary=purpose,
            )
        elif norm in purpose_lookup:
            by_path[norm].purpose_summary = purpose_lookup[norm]

    # Ensure every entry has a non-empty plain-English purpose_summary
    result: list[FileChangeSummary] = []
    for norm in ordered_paths:
        entry = by_path.get(norm)
        if entry is None:
            continue
        if not entry.purpose_summary:
            entry.purpose_summary = purpose_lookup.get(norm) or infer_file_purpose(
                norm, entry.change_type
            )
        result.append(entry)
    return result


def _humanize_test_name(raw_name: str) -> str:
    cleaned = re.sub(r"^(?:test_|Test)", "", raw_name)
    cleaned = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", cleaned)
    cleaned = cleaned.replace("_", " ").strip()
    if not cleaned:
        return "Verifies expected runtime behavior under automated hidden checks."
    return f"Verifies that {cleaned[0].lower()}{cleaned[1:]}."


def _extract_hidden_test_explanations(
    ground_truth_dir: Path,
    ground_truth: GroundTruthIncident | None,
    inline_test_code: str = "",
) -> list[str]:
    """Synthesize plain-English explanations of hidden Plane A verification checks."""
    explanations: list[str] = []
    seen: set[str] = set()

    def _add(text: str) -> None:
        item = " ".join((text or "").split()).strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            explanations.append(item)

    def _scan_code(code: str) -> None:
        for fn in _TEST_FUNC_RE.findall(code):
            _add(_humanize_test_name(fn))
        for js_name in _JS_TEST_RE.findall(code):
            _add(f"Verifies: {js_name.strip()}.")
        for go_fn in _GO_TEST_RE.findall(code):
            _add(_humanize_test_name(go_fn))

    if inline_test_code.strip():
        _scan_code(inline_test_code)

    suite_dir = ground_truth_dir / "hidden_verification_suite"
    if suite_dir.is_dir():
        for p in sorted(suite_dir.rglob("*")):
            if not p.is_file() or p.is_symlink() or is_ephemeral_artifact_path(p.name):
                continue
            try:
                content = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            _scan_code(content)

    if ground_truth is not None:
        for cmd in ground_truth.hidden_verification_commands:
            if cmd.description.strip():
                _add(cmd.description.strip())

    if not explanations:
        _add(
            "Runs the isolated Plane A verification suite to confirm the candidate's fix resolves "
            "all reported failure modes without introducing regressions."
        )
    return explanations[:12]


def _default_how_candidate_is_evaluated(assessment: AssessmentConfig) -> str:
    role_label = _ROLE_TRACK_LABELS.get(assessment.role_track, assessment.role_track.upper())
    ai_note = (
        "When the embedded AI assistant is enabled, the evaluation also measures prompt clarity, "
        "hypothesis framing, and critical verification of AI suggestions rather than blind copy-pasting."
        if assessment.ai_harness_enabled
        else "This assessment runs without an AI assistant, focusing purely on direct codebase analysis and execution."
    )
    return (
        f"Candidates are evaluated end-to-end across four complementary signals calibrated for "
        f"**{assessment.difficulty.title()} {role_label}** performance:\n\n"
        "1. **Diagnostic Process & Scientific Method** — Whether the candidate reproduces the "
        "reported behavior first, inspects relevant modules methodically, and isolates the true "
        "root cause instead of making speculative trial-and-error edits.\n"
        "2. **Patch Quality & Engineering Restraint** — Whether the fix is minimal, idiomatic, "
        "maintainable, and handles boundary conditions cleanly without breaking existing interfaces.\n"
        "3. **Automated Hidden Verification Suite** — Independent Plane A checks run against the "
        "candidate's final repository state to validate both primary fixes and subtle regression paths.\n"
        f"4. **AI Collaboration & Engineering Judgment** — {ai_note}"
    )


def _synthesize_candidate_problem_md(
    assessment: AssessmentConfig,
    ticket: IncidentTicket | None,
) -> str:
    """Create a rich, natural-language, spoiler-free Markdown problem statement."""
    if assessment.problem_statement_md.strip():
        return assessment.problem_statement_md.strip()

    title = ticket.title if ticket else assessment.title
    role_label = _ROLE_TRACK_LABELS.get(assessment.role_track, assessment.role_track.upper())
    symptoms = (
        ticket.observed_symptoms
        if ticket and ticket.observed_symptoms
        else ["Observed runtime behavior deviates from expected production requirements."]
    )
    clues = ticket.reproduction_clues if ticket else []
    criteria = (
        ticket.acceptance_criteria
        if ticket and ticket.acceptance_criteria
        else ["Diagnose the underlying root cause, apply a clean fix, and ensure all tests pass."]
    )

    sections = [
        f"## {title}",
        (
            "### Context & System Overview\n"
            f"You are stepping into an active {role_label.lower()} codebase for **{assessment.title}**. "
            "The project builds and baseline sanity checks currently execute cleanly, but stakeholders "
            "have reported behavioral discrepancies under realistic production inputs."
        ),
        (
            "### Reported Incident & Business Impact\n"
            + "\n".join(f"- {s}" for s in symptoms)
        ),
    ]
    if clues:
        sections.append(
            "### Operational Clues\n" + "\n".join(f"- {c}" for c in clues)
        )
    sections.append(
        "### Expected Outcomes & Acceptance Criteria\n"
        + "\n".join(f"- {a}" for a in criteria)
    )
    sections.append(
        "### Constraints & Verification Expectations\n"
        "- Preserve existing public interfaces and baseline test compatibility.\n"
        "- Avoid brittle hard-coded workarounds; ensure edge cases and boundary inputs behave predictably.\n"
        "- Add or expand automated tests to verify your fix and prevent regressions."
    )
    return "\n\n".join(sections)


def build_assessment_dossier_from_scenario(
    *,
    assessment: AssessmentConfig,
    ground_truth_dir: Path,
    ticket: IncidentTicket,
    ground_truth: GroundTruthIncident,
    candidate_problem_statement_md: str,
    diff_text: str = "",
    files_changed: list[str] | None = None,
    executive_overview: str = "",
    what_was_built_or_injected: str = "",
    how_candidate_is_evaluated: str = "",
    proficiency_rubric_json: str = "",
    reference_solution_walkthrough: str = "",
    hidden_tests_explained: list[str] | None = None,
    file_summaries: dict[str, str] | None = None,
    inline_hidden_test_code: str = "",
) -> AssessmentDossier:
    """Build a complete, book-quality AssessmentDossier from scenario authoring inputs."""
    role_label = _ROLE_TRACK_LABELS.get(assessment.role_track, assessment.role_track.upper())
    task_label = _TASK_TYPE_LABELS.get(assessment.task_type, assessment.task_type)

    exec_overview = (executive_overview or "").strip()
    if not exec_overview:
        exec_overview = (
            f"**{ticket.title}** is a {assessment.difficulty}-level **{role_label}** assessment "
            f"({task_label}) designed for {assessment.organization_name}. Rather than testing "
            "isolated algorithm trivia or syntax recall, this exercise places the candidate inside "
            "a working codebase where the service compiles and starts normally, requiring genuine "
            "systems comprehension, hypothesis-driven debugging, and clean remediation."
        )

    built_narrative = (what_was_built_or_injected or "").strip()
    if not built_narrative:
        defect_lines: list[str] = []
        for idx, d in enumerate(ground_truth.defects, start=1):
            defect_lines.append(
                f"- **Engineered Fault {idx} ({d.category}):** {d.symptom_description} "
                f"{d.why_not_syntax_error}"
            )
        defect_md = "\n".join(defect_lines)
        built_narrative = (
            "The staged repository was prepared with a realistic runtime behavioral defect "
            "that leaves all source modules syntactically valid and importable so only disciplined "
            "inspection and edge-case testing expose the failure.\n\n"
            f"{defect_md}\n\n"
            f"**Underlying Technical Cause (Organizer View):** {ground_truth.root_cause_summary}"
        )

    eval_guide = (how_candidate_is_evaluated or "").strip() or _default_how_candidate_is_evaluated(
        assessment
    )

    rubric = parse_proficiency_rubric_json(
        proficiency_rubric_json,
        role_track=assessment.role_track,
    )

    walkthrough = (reference_solution_walkthrough or "").strip()
    if not walkthrough:
        steps_md = "\n".join(
            f"{idx}. {step}"
            for idx, step in enumerate(ground_truth.expected_diagnostic_sequence, start=1)
        )
        walkthrough = (
            "### Root-Cause Analysis\n"
            f"{ground_truth.root_cause_summary}\n\n"
            "### Canonical Fix Strategy\n"
            f"{ground_truth.canonical_fix_summary}\n\n"
            "### Recommended Diagnostic Sequence\n"
            f"{steps_md}\n\n"
            "### Edge Cases & Naive-Fix Pitfalls\n"
            "- Avoid patching only a single sample input or silencing validation exceptions; "
            "verify boundary values, case/format normalization, and repeated invocations.\n"
            "- Confirm baseline tests remain green and add focused unit tests covering each failure mode."
        )

    clean_hidden_explained = [
        item.strip() for item in (hidden_tests_explained or []) if item and item.strip()
    ]
    if not clean_hidden_explained:
        clean_hidden_explained = _extract_hidden_test_explanations(
            ground_truth_dir,
            ground_truth,
            inline_test_code=inline_hidden_test_code,
        )

    diff_stats = parse_diff_file_stats(diff_text)
    affected_files = [f for d in ground_truth.defects for f in d.affected_files]
    extra_files = list(files_changed or []) + affected_files
    modified_summary = _merge_file_change_summaries(
        existing_summaries=[],
        explicit_purpose_map=file_summaries,
        diff_stats=diff_stats,
        extra_files=extra_files,
    )

    return AssessmentDossier(
        title=ticket.title,
        executive_overview=exec_overview,
        what_was_built_or_injected=built_narrative,
        candidate_problem_statement_md=candidate_problem_statement_md.strip(),
        how_candidate_is_evaluated=eval_guide,
        proficiency_rubric=rubric,
        reference_solution_walkthrough=walkthrough,
        hidden_tests_explained=clean_hidden_explained,
        modified_files_summary=modified_summary,
        updated_at=utc_now(),
    )


def save_assessment_dossier(
    ground_truth_dir: Path,
    dossier: AssessmentDossier,
) -> AssessmentDossier:
    """Persist AssessmentDossier strictly inside Plane A (`ground_truth_dir`)."""
    dossier.updated_at = utc_now()
    path = dossier_path(ground_truth_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dossier.model_dump_json(indent=2), encoding="utf-8")
    return dossier


def load_or_build_assessment_dossier(
    assessment: AssessmentConfig,
    repo_dir: Path,
    ground_truth_dir: Path,
    *,
    incident_diff: str = "",
    files_changed: list[str] | None = None,
) -> AssessmentDossier | None:
    """Load persisted `assessment_dossier.json` or synthesize a rich dossier from Plane A artifacts.

    Always merges up-to-date `+N/-M` line stats and `change_type` from `incident_diff` without
    losing existing `purpose_summary` descriptions. Returns `None` when neither a staged scenario
    nor any repository diff/changes exist yet.
    """
    _ = repo_dir  # Kept in public signature for future workspace inspection parity
    diff_stats = parse_diff_file_stats(incident_diff)
    clean_files_changed = [
        _clean_rel_path(p)
        for p in (files_changed or [])
        if _clean_rel_path(p) and not is_ephemeral_artifact_path(_clean_rel_path(p))
    ]

    # 1. Load saved dossier from Plane A if available, merging fresh diff stats cleanly
    saved_path = dossier_path(ground_truth_dir)
    if saved_path.is_file():
        try:
            loaded = AssessmentDossier.model_validate_json(saved_path.read_text(encoding="utf-8"))
            loaded.modified_files_summary = _merge_file_change_summaries(
                existing_summaries=loaded.modified_files_summary,
                explicit_purpose_map=None,
                diff_stats=diff_stats,
                extra_files=clean_files_changed,
            )
            if len(loaded.proficiency_rubric) < 3:
                loaded.proficiency_rubric = default_proficiency_rubric(assessment.role_track)
            if not loaded.candidate_problem_statement_md.strip() and assessment.problem_statement_md.strip():
                loaded.candidate_problem_statement_md = assessment.problem_statement_md.strip()
            return loaded
        except (OSError, ValueError):
            pass

    # 2. Otherwise inspect GroundTruthIncident.json / CandidateTicket.json
    ground_truth: GroundTruthIncident | None = None
    ticket: IncidentTicket | None = None

    gt_file = ground_truth_dir / "GroundTruthIncident.json"
    if gt_file.is_file():
        try:
            ground_truth = GroundTruthIncident.model_validate_json(
                gt_file.read_text(encoding="utf-8")
            )
            ticket = ground_truth.incident_ticket
        except (OSError, ValueError):
            ground_truth = None

    if ticket is None:
        ticket_file = ground_truth_dir / "CandidateTicket.json"
        if ticket_file.is_file():
            try:
                ticket = IncidentTicket.model_validate_json(
                    ticket_file.read_text(encoding="utf-8")
                )
            except (OSError, ValueError):
                ticket = None

    # Nothing staged or modified yet -> return None gracefully
    if ground_truth is None and ticket is None and not diff_stats and not clean_files_changed:
        return None

    # 3. Synthesize rich dossier from ground truth + ticket + diff
    problem_md = _synthesize_candidate_problem_md(assessment, ticket)
    if ground_truth is not None and ticket is not None:
        return build_assessment_dossier_from_scenario(
            assessment=assessment,
            ground_truth_dir=ground_truth_dir,
            ticket=ticket,
            ground_truth=ground_truth,
            candidate_problem_statement_md=problem_md,
            diff_text=incident_diff,
            files_changed=clean_files_changed,
        )

    # Partial workspace diff without GroundTruthIncident yet
    role_label = _ROLE_TRACK_LABELS.get(assessment.role_track, assessment.role_track.upper())
    task_label = _TASK_TYPE_LABELS.get(assessment.task_type, assessment.task_type)
    title = ticket.title if ticket else f"{assessment.title} — Workspace Guide"
    modified_summary = _merge_file_change_summaries(
        existing_summaries=[],
        explicit_purpose_map=None,
        diff_stats=diff_stats,
        extra_files=clean_files_changed,
    )
    changed_count = len(modified_summary)
    return AssessmentDossier(
        title=title,
        executive_overview=(
            f"**{assessment.title}** is a {assessment.difficulty}-level **{role_label}** "
            f"assessment ({task_label}) for {assessment.organization_name}. This workspace "
            f"currently contains {changed_count} tracked file change(s) ready for scenario finalization."
        ),
        what_was_built_or_injected=(
            f"Workspace authoring modified {changed_count} file(s) in the staged repository. "
            "Run the Coding Agent to finalize the private Answer Key and Hidden Verification Suite "
            "so automated grading covers every edge case."
        ),
        candidate_problem_statement_md=problem_md,
        how_candidate_is_evaluated=_default_how_candidate_is_evaluated(assessment),
        proficiency_rubric=default_proficiency_rubric(assessment.role_track),
        reference_solution_walkthrough=(
            "A full root-cause walkthrough will be generated once the scenario answer key is saved. "
            "Review the staged workspace diff under **Files & Diff** to inspect current modifications."
        ),
        hidden_tests_explained=_extract_hidden_test_explanations(ground_truth_dir, None),
        modified_files_summary=modified_summary,
        updated_at=utc_now(),
    )
