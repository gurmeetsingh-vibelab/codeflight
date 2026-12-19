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
from app.adk.scoring_profiles import (
    calibration_label_for,
    compute_academic_band,
    compute_hiring_recommendation,
    resolve_scoring_rubric,
    role_focus_notes_for,
)
from app.config import Settings
from app.logging_utils import get_logger
from app.multimodal.schemas import InvalidIdentifierError
from app.multimodal.voice_agent import build_voice_viva_questions, summarize_voice_viva
from app.schemas.agent_config import PlatformAgentConfig
from app.schemas.incident import GroundTruthIncident
from app.schemas.scoring import ScoringBreakdown
from app.schemas.session import SessionConfig
from app.schemas.trajectory import TrajectoryEvent
from app.schemas.verdict import HiringRecommendation, JuryVerdict, PrepDebrief
from app.telemetry.diff_tracker import capture_repo_diff

logger = get_logger("adk.jury_synthesizer", plane="PLANE_A")


def _compute_recommendation(
    overall_score: float,
    passed: bool,
    pass_threshold: float = 70.0,
) -> HiringRecommendation:
    return compute_hiring_recommendation(overall_score, passed, pass_threshold)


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

        rubric = resolve_scoring_rubric(session)

        ctx = JudgeContext(
            session_id=session.session_id,
            ground_truth=ground_truth,
            events=events,
            execution_obs=exec_obs,
            ai_obs=ai_obs,
            diff_snapshot=diff_snapshot,
            hidden_results=hidden_results,
            code_diff_review=code_diff_review,
            session=session,
            scoring_rubric=rubric,
        )

        # Stage 3: ParallelAgent 3-Judge Panel (all judges receive Stage 2 code_diff_review & rubric)
        j_root, j_ai, j_patch = await asyncio.gather(
            self.judge_root.evaluate(ctx),
            self.judge_ai.evaluate(ctx),
            self.judge_patch.evaluate(ctx),
        )

        # Stage 4: Governance audit, optional Voice Viva lookup & calibrated Jury Synthesizer -> JuryVerdict
        governance_audit = self.governance_auditor.audit(
            session=session,
            events=events,
            hidden_results=hidden_results,
            execution_obs=exec_obs,
            ai_obs=ai_obs,
            diff_snapshot=diff_snapshot,
        )

        voice_viva_score: float | None = None
        try:
            voice_questions = build_voice_viva_questions(
                session,
                custom_questions=session.voice_viva_questions,
            )
            voice_summary = summarize_voice_viva(
                self.settings,
                session.session_id,
                total_questions=len(voice_questions),
                session=session,
            )
            voice_viva_score = voice_summary.avg_overall_score
        except InvalidIdentifierError:
            voice_viva_score = None

        voice_viva_blended = bool(
            rubric.weight_voice_viva > 0.0 and voice_viva_score is not None
        )
        raw_weights: dict[str, float] = {
            "patch_and_tests": rubric.weight_patch_and_tests if self.judge_patch.enabled else 0.0,
            "root_cause": rubric.weight_root_cause if self.judge_root.enabled else 0.0,
            "ai_collab": rubric.weight_ai_collab if self.judge_ai.enabled else 0.0,
            "voice_viva": rubric.weight_voice_viva if voice_viva_blended else 0.0,
        }
        total_weight = sum(raw_weights.values())
        if total_weight <= 0.0:
            enabled_map = {
                "patch_and_tests": 1.0 if self.judge_patch.enabled else 0.0,
                "root_cause": 1.0 if self.judge_root.enabled else 0.0,
                "ai_collab": 1.0 if self.judge_ai.enabled else 0.0,
                "voice_viva": 0.0,
            }
            if sum(enabled_map.values()) <= 0.0:
                enabled_map = {
                    "patch_and_tests": 1.0,
                    "root_cause": 1.0,
                    "ai_collab": 1.0,
                    "voice_viva": 0.0,
                }
            raw_weights = enabled_map
            total_weight = sum(raw_weights.values())

        norm_exact = {k: v / total_weight for k, v in raw_weights.items()}
        applied_weights = {k: round(v, 4) for k, v in norm_exact.items()}
        residual = round(1.0 - sum(applied_weights.values()), 4)
        if residual != 0.0:
            dominant_key = max(applied_weights, key=lambda k: applied_weights[k])
            applied_weights[dominant_key] = round(applied_weights[dominant_key] + residual, 4)

        deliberations = [
            j_root.model_copy(update={"weight": applied_weights["root_cause"]}),
            j_ai.model_copy(update={"weight": applied_weights["ai_collab"]}),
            j_patch.model_copy(update={"weight": applied_weights["patch_and_tests"]}),
        ]

        raw_score = (
            j_patch.score * norm_exact["patch_and_tests"]
            + j_root.score * norm_exact["root_cause"]
            + j_ai.score * norm_exact["ai_collab"]
            + ((voice_viva_score or 0.0) * norm_exact["voice_viva"] if voice_viva_blended else 0.0)
        )
        overall_score = round(max(0.0, min(100.0, raw_score)), 1)

        must_pass_ok = all(r.passed for r in hidden_results if r.must_pass) and bool(hidden_results)
        if rubric.require_must_pass_tests:
            passed = overall_score >= rubric.pass_threshold and must_pass_ok
        else:
            passed = overall_score >= rubric.pass_threshold

        recommendation = _compute_recommendation(overall_score, passed, rubric.pass_threshold)
        academic_band = (
            compute_academic_band(overall_score, rubric.pass_threshold)
            if rubric.evaluation_context == "UNIVERSITY_EXAM"
            else None
        )
        calibration_label = calibration_label_for(
            session.difficulty,
            session.role_track,
            evaluation_context=rubric.evaluation_context,
        )
        scoring_breakdown = ScoringBreakdown(
            preset_id=rubric.preset_id,
            calibration_label=calibration_label,
            evaluation_context=rubric.evaluation_context,
            applied_weights=applied_weights,
            pass_threshold=rubric.pass_threshold,
            require_must_pass_tests=rubric.require_must_pass_tests,
            academic_band=academic_band,
            voice_viva_score=voice_viva_score,
            voice_viva_blended=voice_viva_blended,
            role_focus_notes=role_focus_notes_for(session.role_track, session.difficulty),
        )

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

        band_suffix = f" · {academic_band}" if academic_band else ""
        viva_suffix = (
            f" Voice Viva oral score: {voice_viva_score:.1f}/100 "
            f"({'blended' if voice_viva_blended else 'separate standalone'})."
            if voice_viva_score is not None
            else ""
        )
        summary = (
            f"Candidate achieved {overall_score}/100 ({recommendation}{band_suffix}) under "
            f"'{calibration_label}'. Hidden verification {'PASSED' if must_pass_ok else 'FAILED'}; "
            f"AI collaboration profile: {ai_obs.profile}.{viva_suffix}"
        )
        viva_trace_note = (
            f", voice_viva={voice_viva_score} (w={applied_weights['voice_viva']}, blended={voice_viva_blended})"
            if voice_viva_score is not None
            else ", voice_viva=not_recorded"
        )
        synth_trace = [
            (
                f"Stage 1-2: Summarized {len(events)} trajectory event(s), executed {len(hidden_results)} "
                f"hidden verification check(s), and completed Code-Diff Review ({code_diff_review.reviewed_by}: "
                f"{len(code_diff_review.strengths)} strength(s), {len(code_diff_review.risks)} risk(s)) "
                "before 3-Judge deliberation."
            ),
            (
                f"Stage 3: Calibrated under '{calibration_label}' (preset={rubric.preset_id}, "
                f"context={rubric.evaluation_context}). Aggregated weighted scores: "
                + ", ".join(f"{d.judge_id}={d.score} (w={d.weight})" for d in deliberations)
                + viva_trace_note
                + "."
            ),
            (
                f"Stage 4: Checked pass gate (overall_score={overall_score} >= {rubric.pass_threshold}, "
                f"require_must_pass_tests={rubric.require_must_pass_tests}, must_pass_ok={must_pass_ok}) "
                f"and governance audit (policy_compliant={governance_audit.policy_compliant}, "
                f"events={governance_audit.total_events_traced}, flags={len(governance_audit.flags)})."
            ),
            (
                f"Emitted final verdict passed={passed}, recommendation={recommendation}, "
                f"academic_band={academic_band or 'N/A'}, mode={session.mode}."
            ),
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
            scoring_breakdown=scoring_breakdown,
        )
        logger.info(
            "Synthesized JuryVerdict score=%.1f passed=%s rec=%s",
            verdict.overall_score,
            verdict.passed,
            verdict.recommendation,
            extra={"session_id": session.session_id},
        )
        return verdict
