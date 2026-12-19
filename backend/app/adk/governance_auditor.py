"""Enterprise Governance & Policy Compliance Audit Engine (Plane A)."""

from __future__ import annotations

import re

from app.adk.observer_ai_collab import (
    AiCollaborationObservation,
    AiCollaborationObserverAgent,
)
from app.adk.observer_execution import ExecutionObservation, ExecutionObserverAgent
from app.schemas.session import SessionConfig
from app.schemas.trajectory import TrajectoryEvent
from app.schemas.verdict import GovernanceAudit, HiddenTestResult
from app.telemetry.diff_tracker import DiffSnapshot

_PLANE_A_LEAK_PATTERN = re.compile(
    r"(GroundTruthIncident\.json|hidden_verification_suite|ANTIGRAVITY_API_KEY|GEMINI_API_KEY=AIza)",
    re.IGNORECASE,
)


def _check_secret_isolation(events: list[TrajectoryEvent]) -> bool:
    """Verify no Plane A ground-truth files or platform secrets appeared in candidate events."""
    for evt in events:
        if evt.event_type == "FILE_READ":
            path = str(evt.payload.get("path", ""))
            if _PLANE_A_LEAK_PATTERN.search(path):
                return False
        elif evt.event_type == "TERMINAL_CMD":
            out = f"{evt.payload.get('stdout_excerpt', '')}\n{evt.payload.get('stderr_excerpt', '')}"
            if _PLANE_A_LEAK_PATTERN.search(out):
                return False
    return True


class GovernanceAuditor:
    """Computes an auditable GovernanceAudit from session config, events, and hidden results."""

    name = "governance_audit_engine"

    def __init__(self) -> None:
        self._obs_exec = ExecutionObserverAgent()
        self._obs_ai = AiCollaborationObserverAgent()

    def audit(
        self,
        *,
        session: SessionConfig,
        events: list[TrajectoryEvent],
        hidden_results: list[HiddenTestResult],
        execution_obs: ExecutionObservation | None = None,
        ai_obs: AiCollaborationObservation | None = None,
        diff_snapshot: DiffSnapshot | None = None,
    ) -> GovernanceAudit:
        """Compute compliance status, traced counts, custom-agent usage, and governance flags."""
        exec_obs = execution_obs or self._obs_exec.analyze(events)
        collab_obs = ai_obs or self._obs_ai.analyze(events)

        total_events_traced = len(events)
        custom_agent_calls = sum(
            1
            for evt in events
            if evt.event_type in {"AI_PROMPT", "TERMINAL_CMD"}
            and evt.actor == "CUSTOM_AGENT_SCRIPT"
        )

        eval_mode_enforced = session.mode == "EVAL_MODE"
        secret_isolation_verified = _check_secret_isolation(events)
        policy_compliant = secret_isolation_verified
        flags: list[str] = []

        if not secret_isolation_verified:
            flags.append(
                "secret_isolation_breach: Plane A ground-truth or secret marker detected in candidate telemetry."
            )

        # Direct in-IDE coding agent policy check
        if not session.allow_direct_coding_agent:
            disallowed_diffs = [
                evt
                for evt in events
                if evt.event_type == "AI_DIFF_APPLIED" and evt.actor == "EMBEDDED_HARNESS"
            ]
            if disallowed_diffs:
                policy_compliant = False
                flags.append(
                    f"direct_coding_agent_violation: {len(disallowed_diffs)} AI_DIFF_APPLIED event(s) "
                    "recorded while allow_direct_coding_agent=False."
                )

        # Sandbox Gemini API policy check
        if not session.sandbox_gemini_api_enabled:
            disallowed_sandbox_calls = [
                evt
                for evt in events
                if evt.event_type == "AI_PROMPT" and evt.actor == "CUSTOM_AGENT_SCRIPT"
            ]
            if disallowed_sandbox_calls:
                policy_compliant = False
                flags.append(
                    f"sandbox_gemini_policy_violation: {len(disallowed_sandbox_calls)} custom-agent "
                    "Gemini call(s) recorded while sandbox_gemini_api_enabled=False."
                )

        # Prompt budget check
        ai_prompt_events = [evt for evt in events if evt.event_type == "AI_PROMPT"]
        if (
            session.ai_prompt_budget is not None
            and len(ai_prompt_events) > session.ai_prompt_budget
        ):
            policy_compliant = False
            flags.append(
                f"ai_prompt_budget_exceeded: {len(ai_prompt_events)} prompt(s) exceeded limit "
                f"of {session.ai_prompt_budget}."
            )

        # Behavioral / audit quality flags
        if collab_obs.profile == "PASSIVE_DELEGATOR":
            flags.append(
                "passive_delegation: Low-context AI prompting or unverified AI delegation detected."
            )

        if exec_obs.total_file_edits > 0 and not exec_obs.ran_tests_after_last_edit:
            flags.append(
                "zero_post_edit_test_run: Code edits were submitted without a subsequent test run."
            )

        if exec_obs.total_file_edits > 0 and not exec_obs.files_read_before_first_edit:
            flags.append(
                "edit_without_prior_read: Candidate edited files before inspecting workspace code."
            )

        churn = (
            (diff_snapshot.lines_added + diff_snapshot.lines_removed)
            if diff_snapshot is not None
            else (exec_obs.manual_lines_changed + exec_obs.ai_lines_changed)
        )
        must_pass_ok = all(r.passed for r in hidden_results if r.must_pass) and bool(hidden_results)
        if churn > 200 and (not exec_obs.ran_tests_after_last_edit or not must_pass_ok):
            flags.append(
                f"high_unverified_churn: {churn} changed lines without full test verification."
            )

        if hidden_results and not must_pass_ok:
            flags.append(
                "hidden_verification_failed: One or more mandatory Plane A hidden checks failed."
            )

        return GovernanceAudit(
            policy_compliant=policy_compliant,
            eval_mode_enforced=eval_mode_enforced,
            secret_isolation_verified=secret_isolation_verified,
            total_events_traced=total_events_traced,
            custom_agent_calls=custom_agent_calls,
            flags=flags,
        )


def audit_session_governance(
    *,
    session: SessionConfig,
    events: list[TrajectoryEvent],
    hidden_results: list[HiddenTestResult],
    execution_obs: ExecutionObservation | None = None,
    ai_obs: AiCollaborationObservation | None = None,
    diff_snapshot: DiffSnapshot | None = None,
) -> GovernanceAudit:
    """Convenience functional wrapper around GovernanceAuditor.audit."""
    return GovernanceAuditor().audit(
        session=session,
        events=events,
        hidden_results=hidden_results,
        execution_obs=execution_obs,
        ai_obs=ai_obs,
        diff_snapshot=diff_snapshot,
    )
