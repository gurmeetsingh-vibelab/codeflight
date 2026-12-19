"""3-Judge Parallel Jury Panel (Google ADK ParallelAgent pattern + deterministic fallback)."""

from __future__ import annotations

from dataclasses import dataclass

from app.adk.adk_bridge import run_adk_structured_agent
from app.adk.observer_ai_collab import AiCollaborationObservation
from app.adk.observer_execution import ExecutionObservation
from app.config import Settings
from app.schemas.agent_config import PlatformAgentConfig
from app.schemas.incident import GroundTruthIncident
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

        affected = {f for d in ctx.ground_truth.defects for f in d.affected_files}
        read_before = set(ctx.execution_obs.files_read_before_first_edit)
        inspected_affected = bool(affected & read_before)

        read_score = 100.0 if inspected_affected else (60.0 if read_before else 20.0)
        repro_score = 100.0 if ctx.execution_obs.ran_tests_before_first_edit else 45.0
        hyp_score = 100.0 if ctx.execution_obs.submitted_hypothesis else 55.0
        verify_score = 100.0 if ctx.execution_obs.ran_tests_after_last_edit else 35.0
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
        if obs.profile == "SOLO_ENGINEER":
            score = 85.0
            sub = {"independent_execution": 85.0, "oversight": 85.0}
            passed = ["Completed investigation independently without unverified AI delegation"]
            failed: list[str] = []
        else:
            hyp = round(obs.hypothesis_first_ratio * 100.0, 1)
            ctx_spec = round(obs.context_specificity_ratio * 100.0, 1)
            verif = round(obs.verification_rigor_ratio * 100.0, 1)
            penalty = min(obs.lazy_prompt_count * 15.0, 30.0)
            score = round(max(0.0, 0.35 * hyp + 0.30 * ctx_spec + 0.35 * verif - penalty), 1)
            sub = {
                "hypothesis_first": hyp,
                "context_specificity": ctx_spec,
                "verification_rigor": verif,
            }
            passed = [f"Collaboration profile classified as {obs.profile}"]
            failed = (
                [f"Issued {obs.lazy_prompt_count} low-context prompt(s)"]
                if obs.lazy_prompt_count
                else []
            )

        ai_events = [e for e in ctx.events if e.event_type in {"AI_PROMPT", "AI_DIFF_APPLIED"}]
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
                quote_or_artifact="Solo engineering path: zero embedded AI harness prompts.",
                assessment="NEUTRAL",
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

        affected = {f for d in ctx.ground_truth.defects for f in d.affected_files}
        changed = set(ctx.diff_snapshot.files_changed)
        targeted_score = 100.0 if (changed and changed.issubset(affected | set(changed))) else 50.0
        churn = ctx.diff_snapshot.lines_added + ctx.diff_snapshot.lines_removed
        minimalism_score = 100.0 if 0 < churn <= 80 else (70.0 if churn <= 200 else 40.0)

        sub_scores: dict[str, float] = {
            "hidden_verification_pass_rate": hidden_pass_score,
            "target_precision": targeted_score,
            "diff_minimalism": minimalism_score,
        }
        if ctx.code_diff_review is not None:
            risk_count = len(ctx.code_diff_review.risks)
            hygiene_score = round(max(30.0, 100.0 - risk_count * 15.0), 1)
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
        if passed_tests == total_tests and total_tests > 0:
            passed_c.append(f"All {total_tests} Plane A hidden verification check(s) passed")
        else:
            failed_c.append(f"Hidden verification failed ({passed_tests}/{total_tests} passed)")
        if 0 < churn <= 80:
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
