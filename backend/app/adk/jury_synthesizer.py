"""Jury Synthesizer (4-Stage SequentialAgent: Observers -> Code-Diff Review -> Parallel 3-Judge Panel -> JuryVerdict)."""

from __future__ import annotations

import asyncio

from app.adk.code_diff_agent import CodeDiffReviewAgent
from app.adk.governance_auditor import GovernanceAuditor
from app.adk.hidden_verifier import run_hidden_verification_suite
from app.adk.jury_judges import (
    AiCollabJudge,
    JudgeContext,
    PatchQualityJudge,
    RootCauseJudge,
)
from app.adk.observer_ai_collab import AiCollaborationObserverAgent
from app.adk.observer_execution import ExecutionObserverAgent
from app.config import Settings
from app.logging_utils import get_logger
from app.schemas.agent_config import PlatformAgentConfig
from app.schemas.incident import GroundTruthIncident
from app.schemas.session import SessionConfig
from app.schemas.trajectory import TrajectoryEvent
from app.schemas.verdict import HiringRecommendation, JuryVerdict, PrepDebrief
from app.telemetry.diff_tracker import capture_repo_diff

logger = get_logger("adk.jury_synthesizer", plane="PLANE_A")


def _compute_recommendation(overall_score: float, passed: bool) -> HiringRecommendation:
    if not passed or overall_score < 60.0:
        return "NO_HIRE"
    if overall_score >= 88.0:
        return "STRONG_HIRE"
    if overall_score >= 76.0:
        return "HIRE"
    return "LEAN_HIRE"


class JuryPipeline:
    """End-to-end 4-stage Plane A evaluation pipeline.

    Stage 1: Execution & AI-Collaboration Observers + Diff Snapshot + Hidden Verification Suite.
    Stage 2: Code-Diff Review Agent (runs BEFORE the 3-Judge Panel).
    Stage 3: Parallel 3-Judge Panel (all judges receive Stage 2 CodeDiffReview via JudgeContext).
    Stage 4: Governance Audit + Jury Synthesizer -> JuryVerdict.
    """

    def __init__(
        self,
        settings: Settings,
        agent_configs: dict[str, PlatformAgentConfig] | None = None,
    ) -> None:
        self.settings = settings
        self.agent_configs = dict(agent_configs or {})
        self.obs_exec = ExecutionObserverAgent()
        self.obs_ai = AiCollaborationObserverAgent()
        self.judge_root = RootCauseJudge(
            settings, agent_config=self.agent_configs.get("judge_root_cause")
        )
        self.judge_ai = AiCollabJudge(
            settings, agent_config=self.agent_configs.get("judge_ai_collab")
        )
        self.judge_patch = PatchQualityJudge(
            settings, agent_config=self.agent_configs.get("judge_patch_quality")
        )
        self.code_diff_agent = CodeDiffReviewAgent(
            settings, agent_config=self.agent_configs.get("code_diff_agent")
        )
        self.synthesizer_config = self.agent_configs.get("jury_synthesizer")
        self.governance_auditor = GovernanceAuditor()

    async def evaluate_session(
        self,
        *,
        session: SessionConfig,
        ground_truth: GroundTruthIncident,
        events: list[TrajectoryEvent],
    ) -> JuryVerdict:
        """Execute Observers + Hidden Tests -> Code-Diff Review -> 3 Parallel Judges -> JuryVerdict."""
        # Stage 1: Observer Agents + final workspace diff + Plane A hidden verification suite
        exec_obs = self.obs_exec.analyze(events)
        ai_obs = self.obs_ai.analyze(events)

        workspace_repo = self.settings.workspace_repo_dir(session.session_id)
        diff_snapshot = capture_repo_diff(workspace_repo, base_ref="HEAD")
        hidden_results = run_hidden_verification_suite(
            session_id=session.session_id,
            ground_truth=ground_truth,
            settings=self.settings,
        )

        # Stage 2: CodeDiffReviewAgent runs BEFORE the 3-Judge Panel
        code_diff_review = await self.code_diff_agent.review(
            ground_truth=ground_truth,
            diff_snapshot=diff_snapshot,
            hidden_results=hidden_results,
        )

        ctx = JudgeContext(
            session_id=session.session_id,
            ground_truth=ground_truth,
            events=events,
            execution_obs=exec_obs,
            ai_obs=ai_obs,
            diff_snapshot=diff_snapshot,
            hidden_results=hidden_results,
            code_diff_review=code_diff_review,
        )

        # Stage 3: ParallelAgent 3-Judge Panel (all judges receive Stage 2 code_diff_review)
        j_root, j_ai, j_patch = await asyncio.gather(
            self.judge_root.evaluate(ctx),
            self.judge_ai.evaluate(ctx),
            self.judge_patch.evaluate(ctx),
        )
        deliberations = [j_root, j_ai, j_patch]

        # Stage 4: Governance audit + Jury Synthesizer aggregation -> JuryVerdict
        governance_audit = self.governance_auditor.audit(
            session=session,
            events=events,
            hidden_results=hidden_results,
            execution_obs=exec_obs,
            ai_obs=ai_obs,
            diff_snapshot=diff_snapshot,
        )

        enabled_flags = [
            self.judge_root.enabled,
            self.judge_ai.enabled,
            self.judge_patch.enabled,
        ]
        active_deliberations = [
            d
            for d, is_enabled in zip(deliberations, enabled_flags, strict=True)
            if is_enabled
        ]
        if not active_deliberations:
            active_deliberations = deliberations
        total_weight = sum(d.weight for d in active_deliberations)
        if total_weight > 0:
            raw_score = sum(d.score * d.weight for d in active_deliberations) / total_weight
            overall_score = round(max(0.0, min(100.0, raw_score)), 1)
        else:
            overall_score = 0.0
        must_pass_ok = all(r.passed for r in hidden_results if r.must_pass) and bool(hidden_results)
        passed = overall_score >= 70.0 and must_pass_ok
        recommendation = _compute_recommendation(overall_score, passed)

        # PREP_MODE unlocks full GroundTruthIncident debrief; EVAL_MODE strictly redacts it
        prep_debrief: PrepDebrief | None = None
        if session.mode == "PREP_MODE":
            prep_debrief = PrepDebrief(
                ground_truth=ground_truth,
                optimal_path_comparison=list(ground_truth.expected_diagnostic_sequence),
                coaching_recommendations=(
                    exec_obs.observed_feedback + ai_obs.observed_feedback
                ),
            )

        summary = (
            f"Candidate achieved {overall_score}/100 ({recommendation}) on track '{session.role_track}'. "
            f"Hidden verification {'PASSED' if must_pass_ok else 'FAILED'}; "
            f"AI collaboration profile: {ai_obs.profile}."
        )
        synth_trace = [
            (
                f"Stage 1-2: Summarized {len(events)} trajectory event(s), executed {len(hidden_results)} "
                f"hidden verification check(s), and completed Code-Diff Review ({code_diff_review.reviewed_by}: "
                f"{len(code_diff_review.strengths)} strength(s), {len(code_diff_review.risks)} risk(s)) "
                "before 3-Judge deliberation."
            ),
            "Stage 3: Aggregated weighted scores from 3-Judge Panel: "
            + ", ".join(f"{d.judge_id}={d.score} (w={d.weight})" for d in deliberations),
            (
                f"Stage 4: Checked hard gate (overall_score={overall_score} >= 70.0 and "
                f"must_pass_hidden_tests={must_pass_ok}) and governance audit "
                f"(policy_compliant={governance_audit.policy_compliant}, "
                f"events={governance_audit.total_events_traced}, flags={len(governance_audit.flags)})."
            ),
            f"Emitted final verdict passed={passed}, recommendation={recommendation}, mode={session.mode}.",
        ]

        verdict = JuryVerdict(
            session_id=session.session_id,
            mode=session.mode,
            overall_score=overall_score,
            passed=passed,
            recommendation=recommendation,
            hidden_suite_results=hidden_results,
            deliberations=deliberations,
            synthesizer_summary=summary,
            synthesizer_reasoning_trace=synth_trace,
            ai_collaboration_profile=ai_obs.profile,
            prep_debrief=prep_debrief,
            code_diff_review=code_diff_review,
            governance_audit=governance_audit,
        )
        logger.info(
            "Synthesized JuryVerdict score=%.1f passed=%s rec=%s",
            verdict.overall_score,
            verdict.passed,
            verdict.recommendation,
            extra={"session_id": session.session_id},
        )
        return verdict
