"""Observer Agent 1 — Execution, Terminal & Diff Logger."""

from __future__ import annotations

from pydantic import Field

from app.schemas.common import StrictModel
from app.schemas.trajectory import TrajectoryEvent


class ExecutionObservation(StrictModel):
    """Structured telemetry & human-vs-AI authorship summary emitted by Observer Agent 1."""

    files_read_before_first_edit: list[str] = Field(default_factory=list)
    total_file_reads: int = 0
    total_file_edits: int = 0
    total_terminal_cmds: int = 0
    total_test_runs: int = 0
    manual_lines_changed: int = 0
    ai_lines_changed: int = 0
    human_authorship_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    ran_tests_before_first_edit: bool = False
    ran_tests_after_last_edit: bool = False
    submitted_hypothesis: bool = False
    used_custom_agent_script: bool = False
    observed_feedback: list[str] = Field(default_factory=list)


class ExecutionObserverAgent:
    """Analyzes chronological workspace execution, terminal commands, authorship, and test cadence."""

    name = "observer_execution_terminal_diff"

    def analyze(self, events: list[TrajectoryEvent]) -> ExecutionObservation:
        files_read_before_edit: list[str] = []
        seen_edit = False
        first_edit_seq: int | None = None
        last_edit_seq: int | None = None

        file_reads = 0
        file_edits = 0
        terminal_cmds = 0
        test_runs = 0
        manual_lines = 0
        ai_lines = 0
        test_seqs: list[int] = []
        submitted_hypothesis = False
        used_custom_agent = False

        for evt in events:
            if evt.event_type == "FILE_READ":
                file_reads += 1
                path = str(evt.payload.get("path", ""))
                if not seen_edit and path and path not in files_read_before_edit:
                    files_read_before_edit.append(path)
            elif evt.event_type in {"FILE_EDIT", "AI_DIFF_APPLIED"}:
                file_edits += 1
                churn = int(evt.payload.get("lines_added", 0)) + int(
                    evt.payload.get("lines_removed", 0)
                )
                if evt.event_type == "AI_DIFF_APPLIED" or evt.payload.get("edit_source") == "AI_APPLIED":
                    ai_lines += churn
                else:
                    manual_lines += churn
                if not seen_edit:
                    seen_edit = True
                    first_edit_seq = evt.seq
                last_edit_seq = evt.seq
            elif evt.event_type == "TERMINAL_CMD":
                terminal_cmds += 1
                if evt.payload.get("detected_custom_agent"):
                    used_custom_agent = True
            elif evt.event_type == "TEST_RUN":
                test_runs += 1
                test_seqs.append(evt.seq)
            elif evt.event_type == "HYPOTHESIS_SUBMITTED":
                submitted_hypothesis = True

        total_lines = manual_lines + ai_lines
        human_ratio = round(manual_lines / total_lines, 3) if total_lines > 0 else 1.0

        ran_before = bool(
            test_seqs and (first_edit_seq is None or min(test_seqs) < first_edit_seq)
        )
        ran_after = bool(
            test_seqs and last_edit_seq is not None and max(test_seqs) > last_edit_seq
        )

        feedback: list[str] = []
        if files_read_before_edit:
            feedback.append(
                f"Inspected {len(files_read_before_edit)} file(s) before making the first edit."
            )
        else:
            feedback.append("No files were read prior to editing; consider inspecting code first.")
        if total_lines > 0:
            feedback.append(
                f"Code authorship: {manual_lines} manual line(s) vs {ai_lines} AI-applied line(s) ({int(human_ratio * 100)}% human-authored)."
            )
        if ran_before:
            feedback.append("Good practice: ran tests to establish a baseline before editing.")
        if ran_after:
            feedback.append("Verified changes by running tests after the final edit.")
        elif file_edits > 0:
            feedback.append("Warning: no test run detected after the final code edit.")

        return ExecutionObservation(
            files_read_before_first_edit=files_read_before_edit,
            total_file_reads=file_reads,
            total_file_edits=file_edits,
            total_terminal_cmds=terminal_cmds,
            total_test_runs=test_runs,
            manual_lines_changed=manual_lines,
            ai_lines_changed=ai_lines,
            human_authorship_ratio=human_ratio,
            ran_tests_before_first_edit=ran_before,
            ran_tests_after_last_edit=ran_after,
            submitted_hypothesis=submitted_hypothesis,
            used_custom_agent_script=used_custom_agent,
            observed_feedback=feedback,
        )
