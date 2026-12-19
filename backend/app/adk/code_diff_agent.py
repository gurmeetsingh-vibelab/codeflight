"""Antigravity-backed Code-Diff & Answer Review Agent (Plane A)."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re

from pydantic import ValidationError

from app.adk.adk_bridge import sync_google_api_key_env
from app.chaos.antigravity_sdk import run_antigravity_agent
from app.config import Settings
from app.logging_utils import get_logger
from app.schemas.agent_config import PlatformAgentConfig
from app.schemas.incident import GroundTruthIncident
from app.schemas.verdict import CodeDiffReview, HiddenTestResult
from app.telemetry.diff_tracker import DiffSnapshot

logger = get_logger("adk.code_diff_agent", plane="PLANE_A")

_DEBUG_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(breakpoint\s*\(|pdb\.set_trace|ipdb\.set_trace)"), "Leftover Python debugger call"),
    (re.compile(r"\bconsole\.log\s*\("), "Leftover console.log debug statement"),
]

_SECURITY_OR_HYGIENE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^\s*except\s*:\s*$"), "Bare except clause swallows unexpected exceptions"),
    (re.compile(r"shell\s*=\s*True"), "Subprocess invocation with shell=True introduces command-injection risk"),
    (re.compile(r"verify_exp['\"]?\s*:\s*False"), "Disabled JWT expiration verification"),
    (re.compile(r"verify\s*=\s*False"), "Disabled TLS certificate verification"),
    (re.compile(r"\b(eval|exec)\s*\("), "Dynamic eval()/exec() call in patched code"),
    (re.compile(r"@pytest\.mark\.skip|unittest\.skip"), "Skipped test added in candidate diff"),
]

_TEST_FILE_PATTERN = re.compile(
    r"(^|/)tests?/|(^|/)test_[^/]+\.py$|_test\.(py|go|cpp|cc|c|rs)$|"
    r"Test\.(java|kt|cs)$|\.(spec|test)\.(ts|tsx|js|jsx)$|_spec\.rb$",
    re.IGNORECASE,
)


def _is_test_file(path: str) -> bool:
    return bool(_TEST_FILE_PATTERN.search(path.replace("\\", "/")))


def _extract_added_lines(unified_diff: str) -> list[str]:
    return [
        line[1:]
        for line in unified_diff.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]


def _parse_live_code_diff_review(
    raw_text: str,
    *,
    reviewer_label: str = "antigravity_sdk_live",
) -> CodeDiffReview | None:
    """Parse JSON CodeDiffReview from an Antigravity SDK or Gemini live text response."""
    cleaned = raw_text.strip()
    if not cleaned:
        return None
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    candidate_json = fence_match.group(1) if fence_match else cleaned
    try:
        data = json.loads(candidate_json)
        if not isinstance(data, dict):
            return None
        data["reviewed_by"] = reviewer_label
        return CodeDiffReview.model_validate(data)
    except (json.JSONDecodeError, ValidationError, ValueError, TypeError):
        return None


def _analyze_diff_deterministically(
    *,
    ground_truth: GroundTruthIncident,
    diff_snapshot: DiffSnapshot,
    hidden_results: list[HiddenTestResult],
) -> CodeDiffReview:
    """High-signal offline code-diff analyzer checking targeting, coverage, hygiene, and risks."""
    changed = list(dict.fromkeys(diff_snapshot.files_changed))
    changed_set = set(changed)
    affected = {f for d in ground_truth.defects for f in d.affected_files}
    churn = diff_snapshot.lines_added + diff_snapshot.lines_removed
    added_lines = _extract_added_lines(diff_snapshot.unified_diff)

    strengths: list[str] = []
    risks: list[str] = []
    architectural_notes: list[str] = []

    passed_hidden = sum(1 for r in hidden_results if r.passed)
    total_hidden = len(hidden_results)
    failed_must_pass = [r.test_id for r in hidden_results if r.must_pass and not r.passed]

    if not changed and churn == 0:
        risks.append("No code modifications detected relative to the incident baseline commit.")
        if failed_must_pass:
            risks.append(
                f"Mandatory hidden verification failed: {', '.join(failed_must_pass)}."
            )
        architectural_notes.append(
            f"Track '{ground_truth.role_track}' expected targeted remediation across "
            f"{', '.join(sorted(affected)) or 'new project modules'}."
        )
        return CodeDiffReview(
            summary=(
                f"No workspace diff was submitted for track '{ground_truth.role_track}'. "
                f"Hidden verification: {passed_hidden}/{total_hidden} passed."
            ),
            strengths=strengths,
            risks=risks,
            architectural_notes=architectural_notes,
            reviewed_by="antigravity_code_diff_agent",
        )

    # 1. Diff targeting vs ground-truth affected files
    targeted = sorted(affected & changed_set)
    extra_non_test = sorted(f for f in changed_set - affected if not _is_test_file(f))
    if targeted:
        strengths.append(f"Targeted expected affected file(s): {', '.join(targeted)}.")
    elif affected:
        risks.append(
            f"Modified file(s) ({', '.join(changed[:5])}) did not touch expected defect location(s) "
            f"({', '.join(sorted(affected))})."
        )
    else:
        strengths.append(f"Delivered {len(changed)} implementation file(s) for greenfield/custom task.")

    if affected and len(extra_non_test) >= 3:
        risks.append(
            f"Broad modification footprint outside defect scope ({len(extra_non_test)} unrelated source files)."
        )
    elif affected and extra_non_test:
        architectural_notes.append(
            f"Also modified supporting source file(s): {', '.join(extra_non_test[:4])}."
        )

    # 2. Test coverage added (multi-language)
    test_files_touched = [f for f in changed if _is_test_file(f)]
    added_test_defs = any(
        re.search(
            r"\bdef\s+test_|\bfunc\s+Test|\b@Test\b|\[Fact\]|#\[test\]|\bTEST\s*\(|\b(it|test)\s*\(|\bassert",
            ln,
        )
        for ln in added_lines
    )
    if test_files_touched or added_test_defs:
        detail = ", ".join(test_files_touched[:3]) if test_files_touched else "inline assertions"
        strengths.append(f"Added or updated automated test coverage ({detail}).")
    else:
        architectural_notes.append(
            "No new or updated automated test assertions detected in the final diff."
        )

    # 3. Hidden verification alignment
    if total_hidden > 0 and passed_hidden == total_hidden:
        strengths.append(f"Passed all {total_hidden} Plane A hidden verification check(s).")
    elif failed_must_pass:
        risks.append(
            f"Failed {len(failed_must_pass)} mandatory hidden verification check(s): "
            f"{', '.join(failed_must_pass[:4])}."
        )

    # 4. Code hygiene & security / regression scanning
    hygiene_hits: list[str] = []
    for ln in added_lines:
        for pattern, label in _DEBUG_PATTERNS + _SECURITY_OR_HYGIENE_PATTERNS:
            if pattern.search(ln) and label not in hygiene_hits:
                hygiene_hits.append(label)

    if hygiene_hits:
        risks.extend(hygiene_hits)
    elif diff_snapshot.lines_added > 0:
        strengths.append(
            "Clean added code with no leftover debuggers, bare excepts, skipped tests, or unsafe security patterns."
        )

    # 5. Architectural quality & diff minimalism
    if 0 < churn <= 80:
        strengths.append(
            f"Minimal, surgical diff (+{diff_snapshot.lines_added}/-{diff_snapshot.lines_removed} across {len(changed)} file(s))."
        )
    elif churn > 200:
        risks.append(
            f"High diff churn ({churn} changed lines across {len(changed)} file(s)) increases regression surface."
        )
    else:
        architectural_notes.append(
            f"Moderate patch footprint (+{diff_snapshot.lines_added}/-{diff_snapshot.lines_removed} across {len(changed)} file(s))."
        )

    categories = ", ".join(dict.fromkeys(d.category for d in ground_truth.defects))
    architectural_notes.append(
        f"Evaluated against track '{ground_truth.role_track}' defect category: {categories or 'general'}."
    )

    summary = (
        f"Reviewed {len(changed)} modified file(s) (+{diff_snapshot.lines_added}/-{diff_snapshot.lines_removed} lines) "
        f"for track '{ground_truth.role_track}'. "
        f"Hidden verification: {passed_hidden}/{total_hidden} passed; "
        f"{len(strengths)} strength(s) and {len(risks)} risk(s) identified."
    )
    return CodeDiffReview(
        summary=summary,
        strengths=strengths,
        risks=risks,
        architectural_notes=architectural_notes,
        reviewed_by="antigravity_code_diff_agent",
    )


class CodeDiffReviewAgent:
    """Plane A Antigravity-backed Code-Diff & Answer Review Agent."""

    name = "antigravity_code_diff_agent"

    def __init__(
        self,
        settings: Settings,
        agent_config: PlatformAgentConfig | None = None,
    ) -> None:
        self.settings = settings
        self.agent_config = agent_config
        self.enabled = agent_config.enabled if agent_config is not None else True
        self.model = (
            agent_config.model.strip()
            if agent_config is not None and agent_config.model.strip()
            else settings.adk_default_model
        )

    async def review(
        self,
        *,
        ground_truth: GroundTruthIncident,
        diff_snapshot: DiffSnapshot,
        hidden_results: list[HiddenTestResult],
    ) -> CodeDiffReview:
        """Inspect candidate git diff against GroundTruthIncident and hidden test results."""
        if not self.enabled:
            return CodeDiffReview(
                summary="Code-diff review skipped because code_diff_agent is disabled by organizer configuration.",
                strengths=[],
                risks=[],
                architectural_notes=[
                    "Enable code_diff_agent in Organizer Agents settings to run automated diff analysis."
                ],
                reviewed_by="antigravity_code_diff_agent",
            )

        affected = sorted({f for d in ground_truth.defects for f in d.affected_files})
        hidden_summary = [
            {"test_id": r.test_id, "passed": r.passed, "must_pass": r.must_pass, "exit_code": r.exit_code}
            for r in hidden_results
        ]
        prompt = (
            "Review the candidate's final git diff and emit STRICT JSON matching this schema:\n"
            '{"summary": str, "strengths": [str], "risks": [str], "architectural_notes": [str]}\n\n'
            f"Role Track: {ground_truth.role_track}\n"
            f"Root Cause: {ground_truth.root_cause_summary}\n"
            f"Canonical Fix: {ground_truth.canonical_fix_summary}\n"
            f"Expected Affected Files: {affected}\n"
            f"Modified Files: {diff_snapshot.files_changed}\n"
            f"Line Churn: +{diff_snapshot.lines_added}/-{diff_snapshot.lines_removed}\n"
            f"Hidden Verification Results: {json.dumps(hidden_summary)}\n\n"
            f"Unified Git Diff:\n```diff\n{diff_snapshot.unified_diff[:12000]}\n```"
        )
        default_instructions = (
            "You are the Plane A Antigravity Code-Diff Review Agent for BugForge Enterprise. "
            "Evaluate patch targeting, test coverage, code hygiene, security/regression risks, "
            "and architectural quality. Respond ONLY with a valid JSON object."
        )
        system_instructions = (
            self.agent_config.system_instructions.strip()
            if self.agent_config is not None and self.agent_config.system_instructions.strip()
            else default_instructions
        )
        if self.agent_config is not None and self.agent_config.skill_markdown.strip():
            system_instructions = (
                f"{system_instructions}\n\n"
                f"Skill Document (SKILL.md):\n{self.agent_config.skill_markdown.strip()}"
            )

        try:
            sdk_result = await run_antigravity_agent(
                system_instructions=system_instructions,
                prompt=prompt,
                enable_write_tools=False,
                settings=self.settings,
            )
            if sdk_result is not None:
                parsed = _parse_live_code_diff_review(
                    sdk_result.response_text, reviewer_label="antigravity_sdk_live"
                )
                if parsed is not None:
                    return parsed
                logger.warning(
                    "Antigravity SDK code-diff review returned non-JSON output; checking live Gemini"
                )
        except (RuntimeError, ValueError, OSError, TimeoutError, ImportError) as exc:
            logger.warning("Antigravity SDK code-diff review failed (%s); checking live Gemini", exc)

        # Live Gemini Code-Diff Review using the agent's configured heavy coding model tier
        api_key = sync_google_api_key_env(self.settings)
        has_genai = False
        try:
            has_genai = importlib.util.find_spec("google.genai") is not None
        except ModuleNotFoundError:
            has_genai = False

        if api_key and has_genai and diff_snapshot.unified_diff.strip():
            def _run_live_gemini_review() -> tuple[str, str]:
                from google import genai  # type: ignore[import-untyped]
                from google.genai import types  # type: ignore[import-untyped]

                client = genai.Client(api_key=api_key)
                cfg = types.GenerateContentConfig(
                    system_instruction=system_instructions,
                    response_mime_type="application/json",
                    temperature=0.2,
                )
                used_model = self.model
                try:
                    resp = client.models.generate_content(
                        model=used_model,
                        contents=prompt,
                        config=cfg,
                    )
                except Exception as first_exc:
                    if "NOT_FOUND" in str(first_exc) and used_model != "gemini-3.8-flash":
                        used_model = "gemini-3.8-flash"
                        resp = client.models.generate_content(
                            model=used_model,
                            contents=prompt,
                            config=cfg,
                        )
                    else:
                        raise
                return (resp.text or "").strip(), used_model

            try:
                raw_json, used_model = await asyncio.to_thread(_run_live_gemini_review)
                parsed_gemini = _parse_live_code_diff_review(
                    raw_json, reviewer_label=f"gemini_code_diff_agent ({used_model})"
                )
                if parsed_gemini is not None:
                    return parsed_gemini
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Live Gemini code-diff review failed (model=%s); falling back: %s",
                    self.model,
                    exc,
                )

        return _analyze_diff_deterministically(
            ground_truth=ground_truth,
            diff_snapshot=diff_snapshot,
            hidden_results=hidden_results,
        )
