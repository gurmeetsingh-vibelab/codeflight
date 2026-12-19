"""3-Judge Parallel Jury Panel (Google ADK ParallelAgent pattern + deterministic fallback)."""

from __future__ import annotations

from dataclasses import dataclass

from app.adk.adk_bridge import run_adk_structured_agent
from app.adk.observer_ai_collab import AiCollaborationObservation
from app.adk.observer_execution import ExecutionObservation
from app.adk.scoring_profiles import difficulty_tier
from app.config import Settings
from app.schemas.agent_config import PlatformAgentConfig
from app.schemas.incident import GroundTruthIncident
from app.schemas.scoring import ScoringRubricConfig
from app.schemas.session import SessionConfig
from app.schemas.trajectory import TrajectoryEvent
from app.schemas.verdict import (
    CodeDiffReview,
    EvidenceCitation,
    HiddenTestResult,
    JudgeDeliberation,
)
from app.telemetry.diff_tracker import DiffSnapshot


def _compose_judge_instruction(
    default_instruction: str,
    agent_config: PlatformAgentConfig | None,
) -> str:
    base = (
        agent_config.system_instructions.strip()
        if agent_config is not None and agent_config.system_instructions.strip()
        else default_instruction
    )
    skill_md = agent_config.skill_markdown.strip() if agent_config is not None else ""
    if skill_md:
        return f"{base}\n\nSkill Document (SKILL.md):\n{skill_md}"
    return base


def _resolve_judge_weight(default_weight: float, agent_config: PlatformAgentConfig | None) -> float:
    if agent_config is not None and agent_config.weight is not None and agent_config.weight > 0.0:
        return agent_config.weight
    return default_weight


def _resolve_judge_model(settings: Settings, agent_config: PlatformAgentConfig | None) -> str:
    if agent_config is not None and agent_config.model.strip():
        return agent_config.model.strip()
    return settings.adk_default_model


def _format_code_diff_review_prompt(review: CodeDiffReview | None) -> str:
    if review is None:
        return "Code-Diff Review: not available."
    return (
        f"Code-Diff Review ({review.reviewed_by}): {review.summary}\n"
        f"Code-Diff Strengths: {review.strengths}\n"
        f"Code-Diff Risks: {review.risks}\n"
        f"Code-Diff Architectural Notes: {review.architectural_notes}"
    )


def _normalize_rel_path(path: str) -> str:
    return path.replace("\\", "/").strip().lstrip("./")


def _is_test_file(path: str) -> bool:
    norm = _normalize_rel_path(path).lower()
    if norm.startswith(("tests/", "test/", "__tests__/")):
        return True
    name = norm.rsplit("/", 1)[-1]
    return name.startswith("test_") or name.endswith(
        ("_test.py", ".test.ts", ".test.tsx", ".test.js", ".spec.ts", ".spec.tsx", ".spec.js")
    )


def _format_calibration_context(ctx: JudgeContext) -> str:
    if ctx.session is None:
        return "Calibration: Industry Senior (default)."
    rubric_note = ""
    if ctx.scoring_rubric is not None:
        rubric_note = (
            f", context={ctx.scoring_rubric.evaluation_context}, "
            f"pass_threshold={ctx.scoring_rubric.pass_threshold}"
        )
    return (
        f"Calibration: difficulty={ctx.session.difficulty}, role_track={ctx.session.role_track}, "
        f"task_type={ctx.session.task_type}{rubric_note}."
    )


@dataclass(frozen=True)
class JudgeContext:
    """Read-only evidence bundle shared across all 3 parallel judges."""

    session_id: str
    ground_truth: GroundTruthIncident
    events: list[TrajectoryEvent]
    execution_obs: ExecutionObservation
    ai_obs: AiCollaborationObservation
    diff_snapshot: DiffSnapshot
    hidden_results: list[HiddenTestResult]
    code_diff_review: CodeDiffReview | None = None
    session: SessionConfig | None = None
    scoring_rubric: ScoringRubricConfig | None = None


class RootCauseJudge:
    """Judge 1 (35%): Evaluates scientific debugging order against GroundTruthIncident."""

    judge_id = "judge_root_cause"
    judge_name = "Root-Cause & Diagnostic Rigor Judge"
    weight = 0.35

    def __init__(
        self,
        settings: Settings,
        agent_config: PlatformAgentConfig | None = None,
    ) -> None:
        self.settings = settings
        self.agent_config = agent_config
        self.weight = _resolve_judge_weight(self.weight, agent_config)
        self.model = _resolve_judge_model(settings, agent_config)
        self.enabled = agent_config.enabled if agent_config is not None else True

    async def evaluate(self, ctx: JudgeContext) -> JudgeDeliberation:
        if not self.enabled:
            return JudgeDeliberation(
                judge_id="judge_root_cause",
                judge_name=self.judge_name,
                weight=self.weight,
                score=0.0,
                sub_scores={},
                passed_criteria=[],
                failed_criteria=[],
                evidence_citations=[
                    EvidenceCitation(
                        event_id="ORGANIZER_CONFIG",
                        quote_or_artifact="Root-Cause Judge disabled in Organizer Agent Studio.",
                        assessment="NEUTRAL",
                    )
                ],
                reasoning_trace=[
                    "Organizer configuration disabled judge_root_cause.",
                    "Skipped live ADK and deterministic scoring for this judge.",
                    "Excluded from weighted overall score synthesis.",
                ],
            )

        instruction = _compose_judge_instruction(
            (
                "You are Judge 1 (Root-Cause & Diagnostic Rigor). Score 0-100 based on "
                "Reproduce -> Isolate -> Hypothesize -> Fix discipline. Cite concrete event_ids."
            ),
            self.agent_config,
        )
        live = await run_adk_structured_agent(
            agent_name=self.judge_id,
            instruction=instruction,
            prompt=(
                f"{_format_calibration_context(ctx)}\n"
                f"Root cause: {ctx.ground_truth.root_cause_summary}\n"
                f"Execution summary: {ctx.execution_obs.model_dump_json()}\n"
                f"{_format_code_diff_review_prompt(ctx.code_diff_review)}\n"
                f"Event count: {len(ctx.events)}"
            ),
            output_schema=JudgeDeliberation,
            settings=self.settings,
            model=self.model,
        )
        if live is not None:
            return live.model_copy(update={"weight": self.weight})

        affected = {
            _normalize_rel_path(f)
            for d in ctx.ground_truth.defects
            for f in d.affected_files
            if f and f.strip()
        }
        read_before = {
            _normalize_rel_path(f)
            for f in ctx.execution_obs.files_read_before_first_edit
            if f and f.strip()
        }
        inspected_affected = bool(affected & read_before) or (not affected and bool(read_before))
        has_edits = ctx.execution_obs.total_file_edits > 0 or bool(ctx.diff_snapshot.files_changed)
        tier = difficulty_tier(ctx.session.difficulty if ctx.session is not None else "senior")

        # Anti-inflation diagnostic scoring: zero activity earns 0.0 (no free baseline points)
        if inspected_affected:
            read_score = 100.0
        elif read_before:
            read_score = 45.0
        elif ctx.execution_obs.total_file_reads > 0:
            read_score = 25.0
        else:
            read_score = 0.0

        if ctx.execution_obs.ran_tests_before_first_edit:
            repro_score = 100.0
        elif ctx.execution_obs.total_test_runs > 0:
            repro_score = 50.0
        else:
            repro_score = 0.0

        if ctx.execution_obs.submitted_hypothesis:
            hyp_score = 100.0
        elif tier == "early_undergrad" and inspected_affected and ctx.execution_obs.ran_tests_after_last_edit:
            hyp_score = 55.0
        elif tier == "upper_undergrad" and inspected_affected and ctx.execution_obs.ran_tests_after_last_edit:
            hyp_score = 35.0
        elif tier == "early_undergrad" and ctx.execution_obs.total_file_reads > 0 and has_edits:
            hyp_score = 25.0
        else:
            hyp_score = 0.0

        if ctx.execution_obs.ran_tests_after_last_edit:
            verify_score = 100.0
        elif ctx.execution_obs.total_test_runs > 0 and has_edits:
            verify_score = 35.0
        else:
            verify_score = 0.0

        if tier == "early_undergrad":
            score = round(
                0.40 * read_score + 0.25 * repro_score + 0.15 * hyp_score + 0.20 * verify_score, 1
            )
        else:
            score = round(
                0.35 * read_score + 0.25 * repro_score + 0.20 * hyp_score + 0.20 * verify_score, 1
            )

        passed, failed = [], []
        (passed if inspected_affected else failed).append("Inspected affected files prior to editing")
        (passed if ctx.execution_obs.ran_tests_before_first_edit else failed).append(
            "Ran baseline/reproduction tests before first code edit"
        )
        (passed if ctx.execution_obs.submitted_hypothesis else failed).append(
            "Documented explicit root-cause hypothesis"
        )
        (passed if ctx.execution_obs.ran_tests_after_last_edit else failed).append(
            "Verified fix with post-edit test run"
        )

        citations = self._collect_citations(ctx)
        trace = [
            f"Checked pre-edit file reads ({sorted(read_before)}) against affected files ({sorted(affected)}).",
            f"Evaluated test cadence: pre-edit={ctx.execution_obs.ran_tests_before_first_edit}, post-edit={ctx.execution_obs.ran_tests_after_last_edit}.",
        ]
        if ctx.code_diff_review is not None:
            citations.append(
                EvidenceCitation(
                    event_id="CODE_DIFF_REVIEW",
                    quote_or_artifact=ctx.code_diff_review.summary[:240],
                    assessment="POSITIVE" if not ctx.code_diff_review.risks else "NEGATIVE",
                )
            )
            risk_excerpt = (
                f"; risks={'; '.join(ctx.code_diff_review.risks[:2])}"
                if ctx.code_diff_review.risks
                else "; no diff targeting or hygiene risks flagged"
            )
            trace.append(
                f"Incorporated Stage-2 Code-Diff Review ({ctx.code_diff_review.reviewed_by}): "
                f"{ctx.code_diff_review.summary}{risk_excerpt}."
            )
        trace.append(f"Computed Root-Cause & Diagnostic Rigor score={score}/100.")
        return JudgeDeliberation(
            judge_id="judge_root_cause",
            judge_name=self.judge_name,
            weight=self.weight,
            score=score,
            sub_scores={
                "code_comprehension": read_score,
                "reproduce_first": repro_score,
                "hypothesis_discipline": hyp_score,
                "post_fix_verification": verify_score,
            },
            passed_criteria=passed,
            failed_criteria=failed,
            evidence_citations=citations,
            reasoning_trace=trace,
        )

    @staticmethod
    def _collect_citations(ctx: JudgeContext) -> list[EvidenceCitation]:
        cites: list[EvidenceCitation] = []
        for evt in ctx.events:
            if evt.event_type in {"FILE_READ", "HYPOTHESIS_SUBMITTED", "TEST_RUN"}:
                cites.append(
                    EvidenceCitation(
                        event_id=evt.event_id,
                        timestamp=evt.timestamp,
                        quote_or_artifact=f"{evt.event_type}: {evt.payload}",
                        assessment="POSITIVE",
                    )
                )
            if len(cites) >= 3:
                break
        if not cites:
            cites.append(
                EvidenceCitation(
                    event_id="HIDDEN_SUITE",
                    quote_or_artifact="No diagnostic trajectory events recorded prior to submission.",
                    assessment="NEGATIVE",
                )
            )
        return cites


class AiCollabJudge:
    """Judge 2 (30%): Evaluates AI prompt fluency, oversight, and verification rigor."""

    judge_id = "judge_ai_collab"
    judge_name = "AI-Collaboration & Control Judge"
    weight = 0.30

    def __init__(
        self,
        settings: Settings,
        agent_config: PlatformAgentConfig | None = None,
    ) -> None:
        self.settings = settings
        self.agent_config = agent_config
        self.weight = _resolve_judge_weight(self.weight, agent_config)
        self.model = _resolve_judge_model(settings, agent_config)
        self.enabled = agent_config.enabled if agent_config is not None else True

    async def evaluate(self, ctx: JudgeContext) -> JudgeDeliberation:
        if not self.enabled:
            return JudgeDeliberation(
                judge_id="judge_ai_collab",
                judge_name=self.judge_name,
                weight=self.weight,
                score=0.0,
                sub_scores={},
                passed_criteria=[],
                failed_criteria=[],
                evidence_citations=[
                    EvidenceCitation(
                        event_id="ORGANIZER_CONFIG",
                        quote_or_artifact="AI-Collaboration Judge disabled in Organizer Agent Studio.",
                        assessment="NEUTRAL",
                    )
                ],
                reasoning_trace=[
                    "Organizer configuration disabled judge_ai_collab.",
                    "Skipped live ADK and deterministic scoring for this judge.",
                    "Excluded from weighted overall score synthesis.",
                ],
            )

        instruction = _compose_judge_instruction(
            (
                "You are Judge 2 (AI-Collaboration & Control). Score 0-100 on hypothesis-first "
                "prompting, context specificity, and post-AI diff verification."
            ),
            self.agent_config,
        )
        live = await run_adk_structured_agent(
            agent_name=self.judge_id,
            instruction=instruction,
            prompt=(
                f"{_format_calibration_context(ctx)}\n"
                f"AI Observer audit: {ctx.ai_obs.model_dump_json()}\n"
                f"{_format_code_diff_review_prompt(ctx.code_diff_review)}"
            ),
            output_schema=JudgeDeliberation,
            settings=self.settings,
            model=self.model,
        )
        if live is not None:
            return live.model_copy(update={"weight": self.weight})

        obs = ctx.ai_obs
        tier = difficulty_tier(ctx.session.difficulty if ctx.session is not None else "senior")
        if obs.profile == "SOLO_ENGINEER":
            # Anti-inflation: solo engineers earn credit strictly from demonstrated independent activity
            affected = {
                _normalize_rel_path(f)
                for d in ctx.ground_truth.defects
                for f in d.affected_files
                if f and f.strip()
            }
            read_before = {
                _normalize_rel_path(f)
                for f in ctx.execution_obs.files_read_before_first_edit
                if f and f.strip()
            }
            inspected_affected = bool(affected & read_before) or (not affected and bool(read_before))
            has_edits = ctx.execution_obs.total_file_edits > 0 or bool(
                ctx.diff_snapshot.files_changed
            )
            total_tests = len(ctx.hidden_results)
            passed_tests = sum(1 for r in ctx.hidden_results if r.passed)
            hidden_pass_rate = (passed_tests / total_tests) if total_tests > 0 else 0.0

            read_pts = (
                20.0
                if inspected_affected
                else (12.0 if ctx.execution_obs.total_file_reads > 0 else 0.0)
            )
            edit_pts = 20.0 if has_edits else 0.0
            test_pts = (
                20.0
                if ctx.execution_obs.ran_tests_after_last_edit
                else (12.0 if ctx.execution_obs.total_test_runs > 0 else 0.0)
            )
            hyp_pts = 10.0 if ctx.execution_obs.submitted_hypothesis else 0.0
            outcome_pts = round(25.0 * hidden_pass_rate, 1) if has_edits else 0.0

            score = round(min(95.0, read_pts + edit_pts + test_pts + hyp_pts + outcome_pts), 1)
            sub = {
                "independent_execution": round(
                    min(100.0, ((read_pts + edit_pts + outcome_pts) / 65.0) * 100.0), 1
                ),
                "self_verification": round(min(100.0, ((test_pts + hyp_pts) / 30.0) * 100.0), 1),
            }
            if score == 0.0:
                passed = []
                failed = [
                    "Zero independent engineering activity detected (no files read, no code edits, and no tests run)"
                ]
            elif score >= 70.0:
                passed = [
                    "Demonstrated strong independent debugging, code edits, and verification without unverified AI delegation"
                ]
                failed = []
            else:
                passed = ["Worked independently without invoking embedded AI prompts"]
                failed = [
                    "Incomplete independent engineering evidence (limited file inspection, edits, or test verification)"
                ]
        else:
            hyp = round(obs.hypothesis_first_ratio * 100.0, 1)
            ctx_spec = round(obs.context_specificity_ratio * 100.0, 1)
            if (
                obs.total_ai_diffs_applied == 0
                and ctx.execution_obs.total_test_runs == 0
                and obs.lazy_prompt_count > 0
            ):
                verif = 0.0
            else:
                verif = round(obs.verification_rigor_ratio * 100.0, 1)

            if tier == "early_undergrad":
                per_lazy, lazy_cap = 10.0, 25.0
            elif tier in {"upper_undergrad", "junior"}:
                per_lazy, lazy_cap = 13.0, 30.0
            elif tier == "mid":
                per_lazy, lazy_cap = 15.0, 35.0
            else:
                per_lazy, lazy_cap = 18.0, 40.0

            penalty = min(obs.lazy_prompt_count * per_lazy, lazy_cap)
            score = round(max(0.0, 0.35 * hyp + 0.30 * ctx_spec + 0.35 * verif - penalty), 1)
            sub = {
                "hypothesis_first": hyp,
                "context_specificity": ctx_spec,
                "verification_rigor": verif,
            }
            passed = [f"Collaboration profile classified as {obs.profile}"] if score > 0.0 else []
            failed = (
                [f"Issued {obs.lazy_prompt_count} low-context prompt(s)"]
                if obs.lazy_prompt_count
                else []
            )

        ai_events = [e for e in ctx.events if e.event_type in {"AI_PROMPT", "AI_DIFF_APPLIED"}]
        solo_citation_quote = (
            "Zero AI prompts and zero independent engineering activity recorded."
            if score == 0.0
            else f"Solo engineering path: zero embedded AI prompts; independent activity score={score}/100."
        )
        solo_assessment: str = "NEGATIVE" if score == 0.0 else ("POSITIVE" if score >= 70.0 else "NEUTRAL")
        citations = [
            EvidenceCitation(
                event_id=e.event_id,
                timestamp=e.timestamp,
                quote_or_artifact=f"{e.event_type}: {str(e.payload)[:160]}",
                assessment="POSITIVE" if score >= 70 else "NEGATIVE",
            )
            for e in ai_events[:3]
        ] or [
            EvidenceCitation(
                event_id="HIDDEN_SUITE",
                quote_or_artifact=solo_citation_quote,
                assessment=solo_assessment,  # type: ignore[arg-type]
            )
        ]

        trace = [
            f"Audited {obs.total_ai_prompts} AI prompt(s) and {obs.total_ai_diffs_applied} AI diff application(s).",
            f"Ratios — hypothesis_first={obs.hypothesis_first_ratio}, context={obs.context_specificity_ratio}, verify={obs.verification_rigor_ratio}.",
        ]
        if ctx.code_diff_review is not None:
            trace.append(
                f"Cross-referenced final patch against Stage-2 Code-Diff Review ({ctx.code_diff_review.reviewed_by}): "
                f"{len(ctx.code_diff_review.strengths)} strength(s), {len(ctx.code_diff_review.risks)} risk(s)."
            )
        trace.append(f"Assigned AI-Collaboration & Control score={score}/100 ({obs.profile}).")

        return JudgeDeliberation(
            judge_id="judge_ai_collab",
            judge_name=self.judge_name,
            weight=self.weight,
            score=score,
            sub_scores=sub,
            passed_criteria=passed,
            failed_criteria=failed,
            evidence_citations=citations,
            reasoning_trace=trace,
        )


class PatchQualityJudge:
    """Judge 3 (35%): Evaluates hidden verification pass rate, diff minimalism, and safety."""

    judge_id = "judge_patch_quality"
    judge_name = "Patch Quality & Regression Safety Judge"
    weight = 0.35

    def __init__(
        self,
        settings: Settings,
        agent_config: PlatformAgentConfig | None = None,
    ) -> None:
        self.settings = settings
        self.agent_config = agent_config
        self.weight = _resolve_judge_weight(self.weight, agent_config)
        self.model = _resolve_judge_model(settings, agent_config)
        self.enabled = agent_config.enabled if agent_config is not None else True

    async def evaluate(self, ctx: JudgeContext) -> JudgeDeliberation:
        if not self.enabled:
            return JudgeDeliberation(
                judge_id="judge_patch_quality",
                judge_name=self.judge_name,
                weight=self.weight,
                score=0.0,
                sub_scores={},
                passed_criteria=[],
                failed_criteria=[],
                evidence_citations=[
                    EvidenceCitation(
                        event_id="ORGANIZER_CONFIG",
                        quote_or_artifact="Patch Quality Judge disabled in Organizer Agent Studio.",
                        assessment="NEUTRAL",
                    )
                ],
                reasoning_trace=[
                    "Organizer configuration disabled judge_patch_quality.",
                    "Skipped live ADK and deterministic scoring for this judge.",
                    "Excluded from weighted overall score synthesis.",
                ],
            )

        instruction = _compose_judge_instruction(
            (
                "You are Judge 3 (Patch Quality & Regression Safety). Score 0-100 based on "
                "hidden verification test results, diff minimalism, and targeted root-cause fixes."
            ),
            self.agent_config,
        )
        live = await run_adk_structured_agent(
            agent_name=self.judge_id,
            instruction=instruction,
            prompt=(
                f"{_format_calibration_context(ctx)}\n"
                f"Hidden test results: {[r.model_dump() for r in ctx.hidden_results]}\n"
                f"Changed files: {ctx.diff_snapshot.files_changed}\n"
                f"Lines +{ctx.diff_snapshot.lines_added}/-{ctx.diff_snapshot.lines_removed}\n"
                f"{_format_code_diff_review_prompt(ctx.code_diff_review)}"
            ),
            output_schema=JudgeDeliberation,
            settings=self.settings,
            model=self.model,
        )
        if live is not None:
            return live.model_copy(update={"weight": self.weight})

        total_tests = len(ctx.hidden_results)
        passed_tests = sum(1 for r in ctx.hidden_results if r.passed)
        hidden_pass_score = round((passed_tests / total_tests) * 100.0, 1) if total_tests else 0.0
        all_hidden_passed = total_tests > 0 and passed_tests == total_tests

        affected = {
            _normalize_rel_path(f)
            for d in ctx.ground_truth.defects
            for f in d.affected_files
            if f and f.strip()
        }
        changed = {
            _normalize_rel_path(f) for f in ctx.diff_snapshot.files_changed if f and f.strip()
        }
        churn = ctx.diff_snapshot.lines_added + ctx.diff_snapshot.lines_removed
        task_type = ctx.session.task_type if ctx.session is not None else "BUG_FIX"

        # True target precision & zero-change anti-inflation
        if not changed:
            if all_hidden_passed:
                targeted_score = 50.0
                minimalism_score = 50.0
            else:
                targeted_score = 0.0
                minimalism_score = 0.0
        else:
            if affected:
                matched = changed & affected
                extra_files = changed - affected
                unrelated_non_test = {f for f in extra_files if not _is_test_file(f)}
                benign_test_files = extra_files - unrelated_non_test
                if not matched:
                    targeted_score = 0.0 if unrelated_non_test else 15.0
                else:
                    coverage = len(matched) / len(affected)
                    collateral_penalty = min(50.0, (len(unrelated_non_test) / len(changed)) * 60.0)
                    excess_test_penalty = max(0, len(benign_test_files) - 3) * 5.0
                    targeted_score = round(
                        max(
                            0.0,
                            min(100.0, coverage * 100.0 - collateral_penalty - excess_test_penalty),
                        ),
                        1,
                    )
            else:
                targeted_score = 100.0 if churn > 0 else 0.0

            if churn == 0:
                minimalism_score = 50.0 if all_hidden_passed else 0.0
            elif task_type in {
                "NEW_PROJECT",
                "FEATURE_IMPROVEMENT",
                "ARCHITECTURE_DESIGN",
                "ALGORITHMIC_SYSTEMS",
            }:
                if churn <= 350:
                    minimalism_score = 100.0
                elif churn <= 600:
                    minimalism_score = 80.0
                elif churn <= 1000:
                    minimalism_score = 60.0
                else:
                    minimalism_score = 40.0
            else:
                if churn <= 80:
                    minimalism_score = 100.0
                elif churn <= 200:
                    minimalism_score = 75.0
                elif churn <= 400:
                    minimalism_score = 50.0
                else:
                    minimalism_score = 30.0

            # Prevent unrelated 1-line edits (e.g. README.md) from receiving full minimalism credit
            if targeted_score == 0.0 and hidden_pass_score == 0.0:
                minimalism_score = min(minimalism_score, 20.0)

        sub_scores: dict[str, float] = {
            "hidden_verification_pass_rate": hidden_pass_score,
            "target_precision": targeted_score,
            "diff_minimalism": minimalism_score,
        }
        if ctx.code_diff_review is not None:
            if not changed and not all_hidden_passed:
                hygiene_score = 0.0
            elif affected and not (changed & affected) and hidden_pass_score == 0.0:
                hygiene_score = 25.0
            else:
                risk_count = len(ctx.code_diff_review.risks)
                hygiene_score = round(max(20.0, 100.0 - risk_count * 15.0), 1)
            sub_scores["code_diff_review_hygiene"] = hygiene_score
            score = round(
                0.65 * hidden_pass_score
                + 0.15 * targeted_score
                + 0.10 * minimalism_score
                + 0.10 * hygiene_score,
                1,
            )
        else:
            score = round(
                0.70 * hidden_pass_score + 0.15 * targeted_score + 0.15 * minimalism_score, 1
            )

        passed_c, failed_c = [], []
        if all_hidden_passed:
            passed_c.append(f"All {total_tests} Plane A hidden verification check(s) passed")
        else:
            failed_c.append(f"Hidden verification failed ({passed_tests}/{total_tests} passed)")
        if not changed and not all_hidden_passed:
            failed_c.append("No code modifications were submitted against the repository")
        elif targeted_score == 0.0 and affected:
            failed_c.append("Modified files did not target any ground-truth affected defect files")
        elif 0 < churn <= (
            350
            if task_type
            in {"NEW_PROJECT", "FEATURE_IMPROVEMENT", "ARCHITECTURE_DESIGN", "ALGORITHMIC_SYSTEMS"}
            else 80
        ):
            passed_c.append(f"Minimal, focused patch ({churn} total changed lines)")
        if ctx.code_diff_review is not None:
            if ctx.code_diff_review.strengths:
                passed_c.append(f"Code-Diff Review: {ctx.code_diff_review.strengths[0]}")
            for risk in ctx.code_diff_review.risks[:2]:
                failed_c.append(f"Code-Diff Review risk: {risk}")

        citations = [
            EvidenceCitation(
                event_id="HIDDEN_SUITE",
                quote_or_artifact=(
                    f"{r.test_id}: passed={r.passed} (exit={r.exit_code}, {r.duration_ms}ms)"
                ),
                assessment="POSITIVE" if r.passed else "NEGATIVE",
            )
            for r in ctx.hidden_results
        ] or [
            EvidenceCitation(
                event_id="HIDDEN_SUITE",
                quote_or_artifact="No hidden tests executed.",
                assessment="NEGATIVE",
            )
        ]
        if ctx.code_diff_review is not None:
            citations.append(
                EvidenceCitation(
                    event_id="CODE_DIFF_REVIEW",
                    quote_or_artifact=ctx.code_diff_review.summary[:240],
                    assessment="POSITIVE" if not ctx.code_diff_review.risks else "NEGATIVE",
                )
            )

        trace = [
            f"Executed Plane A hidden verification suite: {passed_tests}/{total_tests} passed.",
            f"Inspected candidate diff across {len(changed)} file(s) (+{ctx.diff_snapshot.lines_added}/-{ctx.diff_snapshot.lines_removed}).",
        ]
        if ctx.code_diff_review is not None:
            risk_note = (
                f"; risks flagged: {'; '.join(ctx.code_diff_review.risks[:2])}"
                if ctx.code_diff_review.risks
                else "; zero code hygiene or regression risks flagged"
            )
            trace.append(
                f"Incorporated Stage-2 Code-Diff Review ({ctx.code_diff_review.reviewed_by}): "
                f"{ctx.code_diff_review.summary}{risk_note}."
            )
        trace.append(f"Computed Patch Quality & Regression Safety score={score}/100.")

        return JudgeDeliberation(
            judge_id="judge_patch_quality",
            judge_name=self.judge_name,
            weight=self.weight,
            score=score,
            sub_scores=sub_scores,
            passed_criteria=passed_c,
            failed_criteria=failed_c,
            evidence_citations=citations,
            reasoning_trace=trace,
        )
