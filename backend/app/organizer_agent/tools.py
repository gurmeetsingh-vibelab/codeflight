"""Jailed Plane A workspace tools with automatic step citation logging."""

from __future__ import annotations

import difflib
import json
import os
import py_compile
import shlex
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from app.ingestion.git_ops import (
    cleanup_ephemeral_build_artifacts,
    commit_checkpoint,
    get_commit_diff,
    initialize_clean_baseline,
    is_ephemeral_artifact_path,
)
from app.middleware.path_jail import resolve_jailed_path
from app.organizer_agent.schemas import AgentStepCitation
from app.schemas.assessment import AssessmentConfig
from app.schemas.incident import (
    GroundTruthIncident,
    HiddenTestCommand,
    IncidentTicket,
    InjectedDefect,
    SocraticHintTier,
)

IGNORED_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"})
ALLOWED_TEST_RUNNERS = frozenset({"pytest", "python", "python3"})
FORBIDDEN_WORKSPACE_PATTERNS = (
    "hidden_verification",
    "test_hidden",
    "ground_truth",
    "groundtruth",
    "answer_key",
)


def _is_forbidden_hidden_path(rel_path: str) -> bool:
    low = (rel_path or "").replace("\\", "/").lower()
    return any(tok in low for tok in FORBIDDEN_WORKSPACE_PATTERNS)


class StagedWorkspaceToolbox:
    """Executes safe, jailed workspace operations and records cited steps for the Organizer."""

    def __init__(
        self,
        *,
        repo_dir: Path,
        ground_truth_dir: Path,
        assessment: AssessmentConfig,
        allow_writes: bool,
    ) -> None:
        self.repo_dir = repo_dir.resolve()
        self.ground_truth_dir = ground_truth_dir.resolve()
        self.assessment = assessment
        self.allow_writes = allow_writes
        self.steps: list[AgentStepCitation] = []
        self.files_changed: list[str] = []
        self.scenario_updated: bool = False
        self.latest_ticket: IncidentTicket | None = None
        self.latest_ground_truth: GroundTruthIncident | None = None
        self.updated_problem_statement_md: str | None = None

    def _record_step(
        self,
        *,
        action: str,
        tool_name: str,
        summary: str,
        target_path: str | None = None,
        status: str = "done",
        lines_added: int = 0,
        lines_removed: int = 0,
        detail: str | None = None,
    ) -> AgentStepCitation:
        step = AgentStepCitation(
            step_index=len(self.steps) + 1,
            action=action,
            tool_name=tool_name,
            summary=summary[:300],
            target_path=target_path,
            status="error" if status == "error" else ("info" if status == "info" else "done"),
            lines_added=max(0, lines_added),
            lines_removed=max(0, lines_removed),
            detail=(detail[:3800] if detail else None),
        )
        self.steps.append(step)
        return step

    def record_thought(self, summary: str, detail: str | None = None) -> None:
        """Record a cited reasoning/planning step."""
        self._record_step(
            action="PLAN",
            tool_name="reasoning",
            summary=summary,
            status="info",
            detail=detail,
        )

    def _jail(self, raw_path: str) -> tuple[Path, str]:
        cleaned = (raw_path or "").strip().replace("\\", "/").lstrip("./")
        if not cleaned or "\x00" in cleaned:
            raise ValueError("Path must be a non-empty relative path.")
        parts = PurePosixPath(cleaned).parts
        if any(p == ".." for p in parts) or cleaned.startswith("/") or (parts and ":" in parts[0]):
            raise ValueError(f"Unsafe path rejected: {raw_path!r}")
        if ".git" in parts:
            raise ValueError("Direct access to .git metadata is forbidden.")
        resolved = resolve_jailed_path(self.repo_dir, cleaned)
        rel = resolved.relative_to(self.repo_dir).as_posix()
        return resolved, rel

    def _track_changed(self, rel_path: str) -> None:
        if not is_ephemeral_artifact_path(rel_path) and rel_path not in self.files_changed:
            self.files_changed.append(rel_path)

    # ------------------------------------------------------------------
    # Read-only tools (available in both Chat/Plan and Coding Agent mode)
    # ------------------------------------------------------------------

    def list_files(self, subdir: str = "") -> dict[str, Any]:
        """List relative file paths inside the staged repository."""
        if not self.repo_dir.is_dir():
            self._record_step(
                action="LIST_FILES",
                tool_name="list_files",
                summary="Workspace is currently empty (no files staged yet)",
                status="info",
            )
            return {"files": [], "count": 0}

        base = self.repo_dir
        if subdir.strip():
            base, _ = self._jail(subdir)
        files: list[str] = []
        if base.is_dir():
            for p in sorted(base.rglob("*")):
                if p.is_file():
                    rel_parts = p.relative_to(self.repo_dir).parts
                    if any(part in IGNORED_DIRS for part in rel_parts):
                        continue
                    files.append(p.relative_to(self.repo_dir).as_posix())
        self._record_step(
            action="LIST_FILES",
            tool_name="list_files",
            summary=f"Listed workspace ({len(files)} file{'s' if len(files) != 1 else ''})",
            target_path=subdir.strip() or None,
            detail="\n".join(files[:80]) if files else "(empty)",
        )
        return {"files": files[:150], "count": len(files)}

    def read_file(self, path: str, max_chars: int = 12000) -> dict[str, Any]:
        """Read a UTF-8 text file inside the staged repository."""
        try:
            target, rel = self._jail(path)
            if not target.is_file():
                self._record_step(
                    action="READ_FILE",
                    tool_name="read_file",
                    summary=f"File not found: {rel}",
                    target_path=rel,
                    status="error",
                )
                return {"error": f"File not found: {rel}"}
            text = target.read_text(encoding="utf-8", errors="replace")
            line_count = len(text.splitlines())
            truncated = len(text) > max_chars
            self._record_step(
                action="READ_FILE",
                tool_name="read_file",
                summary=f"Read {rel} ({line_count} lines)",
                target_path=rel,
            )
            return {
                "path": rel,
                "lines": line_count,
                "truncated": truncated,
                "content": text[:max_chars],
            }
        except ValueError as exc:
            self._record_step(
                action="READ_FILE",
                tool_name="read_file",
                summary=f"Rejected read: {exc}",
                target_path=path,
                status="error",
            )
            return {"error": str(exc)}

    def search_code(self, query: str) -> dict[str, Any]:
        """Case-insensitive substring search across staged workspace files."""
        needle = (query or "").strip()
        if not needle:
            return {"matches": [], "error": "Empty search query"}
        matches: list[dict[str, Any]] = []
        if self.repo_dir.is_dir():
            low = needle.lower()
            for p in sorted(self.repo_dir.rglob("*")):
                if not p.is_file():
                    continue
                rel_parts = p.relative_to(self.repo_dir).parts
                if any(part in IGNORED_DIRS for part in rel_parts):
                    continue
                try:
                    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:
                    continue
                rel = p.relative_to(self.repo_dir).as_posix()
                for idx, line in enumerate(lines, start=1):
                    if low in line.lower():
                        matches.append({"path": rel, "line": idx, "text": line.strip()[:160]})
                        if len(matches) >= 40:
                            break
                if len(matches) >= 40:
                    break
        self._record_step(
            action="SEARCH_CODE",
            tool_name="search_code",
            summary=f"Searched '{needle}' ({len(matches)} match{'es' if len(matches) != 1 else ''})",
            detail="\n".join(f"{m['path']}:{m['line']}: {m['text']}" for m in matches[:15]),
        )
        return {"query": needle, "matches": matches}

    # ------------------------------------------------------------------
    # Write & Execution tools (available ONLY in Coding Agent mode)
    # ------------------------------------------------------------------

    def _require_write_access(self, tool_name: str) -> dict[str, Any] | None:
        if not self.allow_writes:
            self._record_step(
                action="BLOCKED",
                tool_name=tool_name,
                summary="Write blocked in Chat & Plan mode (switch to Coding Agent mode to edit files)",
                status="error",
            )
            return {
                "error": (
                    "Workspace is read-only in Chat & Plan mode. "
                    "Switch to Coding Agent mode to create or modify files."
                )
            }
        return None

    def write_file(self, path: str, content: str) -> dict[str, Any]:
        """Create or overwrite a file in the staged workspace and check Python syntax."""
        blocked = self._require_write_access("write_file")
        if blocked:
            return blocked
        try:
            target, rel = self._jail(path)
        except ValueError as exc:
            self._record_step(
                action="WRITE_FILE",
                tool_name="write_file",
                summary=str(exc),
                target_path=path,
                status="error",
            )
            return {"error": str(exc)}

        if _is_forbidden_hidden_path(rel):
            msg = (
                f"Blocked writing '{rel}' into the candidate workspace. "
                "Hidden verification tests and answer keys must NEVER be placed inside the "
                "candidate repo — pass hidden_test_code and hidden_test_filename to "
                "save_assessment_scenario() instead so they stay isolated in Plane A."
            )
            self._record_step(
                action="BLOCKED",
                tool_name="write_file",
                summary=f"Kept {rel} out of candidate workspace (use save_assessment_scenario)",
                target_path=rel,
                status="info",
                detail=msg,
            )
            return {"error": msg}

        if is_ephemeral_artifact_path(rel):
            return {"error": f"Refused to write cache/bytecode artifact: {rel}"}

        existed = target.is_file()
        old_lines = target.read_text(encoding="utf-8", errors="replace").splitlines() if existed else []
        new_lines = content.splitlines()
        diff_lines = list(difflib.unified_diff(old_lines, new_lines, lineterm=""))
        added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
        removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
        if not existed:
            added = len(new_lines)
            removed = 0

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

        # Validate Python syntax so we never leave trivial syntax errors
        if target.suffix.lower() == ".py":
            try:
                py_compile.compile(str(target), doraise=True)
            except py_compile.PyCompileError as exc:
                # Revert broken syntax automatically
                if existed:
                    target.write_text("\n".join(old_lines) + "\n", encoding="utf-8")
                else:
                    target.unlink(missing_ok=True)
                self._record_step(
                    action="SYNTAX_ERROR",
                    tool_name="write_file",
                    summary=f"Rejected Python syntax error in {rel} (reverted)",
                    target_path=rel,
                    status="error",
                    detail=str(exc),
                )
                return {"error": f"Python syntax error in {rel}: {exc}"}

        self._track_changed(rel)
        verb = "Updated" if existed else "Created"
        self._record_step(
            action="EDIT_FILE" if existed else "CREATE_FILE",
            tool_name="write_file",
            summary=f"{verb} {rel} (+{added}/-{removed} lines)",
            target_path=rel,
            lines_added=added,
            lines_removed=removed,
        )
        return {"path": rel, "created": not existed, "lines_added": added, "lines_removed": removed}

    def edit_file(self, path: str, old_text: str, new_text: str) -> dict[str, Any]:
        """Replace an exact snippet inside an existing staged file."""
        blocked = self._require_write_access("edit_file")
        if blocked:
            return blocked
        try:
            target, rel = self._jail(path)
        except ValueError as exc:
            return {"error": str(exc)}
        if not target.is_file():
            self._record_step(
                action="EDIT_FILE",
                tool_name="edit_file",
                summary=f"Cannot edit missing file: {rel}",
                target_path=rel,
                status="error",
            )
            return {"error": f"File not found: {rel}"}

        current = target.read_text(encoding="utf-8", errors="replace")
        if old_text not in current:
            self._record_step(
                action="EDIT_FILE",
                tool_name="edit_file",
                summary=f"Target snippet not found in {rel}",
                target_path=rel,
                status="error",
            )
            return {"error": f"Target text was not found verbatim in {rel}"}

        updated = current.replace(old_text, new_text, 1)
        return self.write_file(rel, updated)

    def delete_file(self, path: str) -> dict[str, Any]:
        """Delete a file from the staged workspace."""
        blocked = self._require_write_access("delete_file")
        if blocked:
            return blocked
        try:
            target, rel = self._jail(path)
        except ValueError as exc:
            return {"error": str(exc)}
        if not target.is_file():
            return {"error": f"File not found: {rel}"}
        removed_lines = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
        target.unlink()
        self._track_changed(rel)
        self._record_step(
            action="DELETE_FILE",
            tool_name="delete_file",
            summary=f"Deleted {rel} (-{removed_lines} lines)",
            target_path=rel,
            lines_removed=removed_lines,
        )
        return {"path": rel, "deleted": True}

    def run_tests(self, command: str = "pytest -q") -> dict[str, Any]:
        """Run a safe test/verification command inside the staged workspace."""
        blocked = self._require_write_access("run_tests")
        if blocked:
            return blocked
        try:
            parts = shlex.split(command.strip() or "pytest -q")
        except ValueError as exc:
            return {"error": f"Invalid command syntax: {exc}"}
        if not parts:
            parts = ["pytest", "-q"]

        executable = parts[0].lower()
        if executable not in ALLOWED_TEST_RUNNERS:
            self._record_step(
                action="RUN_TESTS",
                tool_name="run_tests",
                summary=f"Blocked unsupported command '{parts[0]}' (use pytest or python)",
                status="error",
            )
            return {"error": "Only pytest or python verification commands are permitted."}

        if executable == "pytest":
            cmd = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", *parts[1:]]
        else:
            cmd = [sys.executable, "-B", *parts[1:]]

        run_env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(self.repo_dir),
                env=run_env,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._record_step(
                action="RUN_TESTS",
                tool_name="run_tests",
                summary=f"Test command timed out: {command}",
                status="error",
            )
            return {"error": "Test execution timed out after 30s."}
        finally:
            cleanup_ephemeral_build_artifacts(self.repo_dir)

        output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        tail = output[-2000:] if output else "(no output)"
        status_label = "passed" if proc.returncode == 0 else f"exited {proc.returncode}"
        self._record_step(
            action="RUN_TESTS",
            tool_name="run_tests",
            summary=f"Ran `{command}` ({status_label})",
            status="done" if proc.returncode == 0 else "info",
            detail=tail,
        )
        return {
            "command": command,
            "exit_code": proc.returncode,
            "output": tail,
        }

    def save_assessment_scenario(
        self,
        *,
        ticket_title: str,
        symptoms: list[str],
        acceptance_criteria: list[str],
        root_cause_summary: str,
        affected_files: list[str],
        problem_statement_md: str = "",
        expected_diagnostic_steps: list[str] | None = None,
        hidden_test_filename: str = "test_hidden_verification.py",
        hidden_test_code: str = "",
        clues: list[str] | None = None,
        severity: str = "SEV2",
    ) -> dict[str, Any]:
        """Commit workspace changes and persist Plane A Ticket, Answer Key & Hidden Tests."""
        blocked = self._require_write_access("save_assessment_scenario")
        if blocked:
            return blocked

        if not (self.repo_dir / ".git").is_dir():
            initialize_clean_baseline(self.repo_dir)

        commit_checkpoint(self.repo_dir, message="incident-active")
        _diff_text, _diff_files = get_commit_diff(self.repo_dir, "HEAD~1", "HEAD")

        safe_affected = [p.strip().replace("\\", "/") for p in affected_files if p and p.strip()]
        if not safe_affected:
            safe_affected = list(self.files_changed[:5]) or ["README.md"]

        sev = severity if severity in ("SEV1", "SEV2", "SEV3") else "SEV2"
        clean_symptoms = [s.strip() for s in symptoms if s and s.strip()][:8] or [
            "Production behavior deviates from expected acceptance criteria."
        ]
        clean_clues = [c.strip() for c in (clues or []) if c and c.strip()][:6]
        clean_ac = [a.strip() for a in acceptance_criteria if a and a.strip()][:8] or [
            "Identify and resolve the root cause with all tests passing cleanly."
        ]

        ticket = IncidentTicket(
            ticket_id=f"CF-{self.assessment.role_track.upper()}-001",
            source="JIRA",
            severity=sev,
            title=(ticket_title.strip() or f"{self.assessment.title} — Investigation")[:200],
            environment="production",
            observed_symptoms=clean_symptoms,
            reproduction_clues=clean_clues,
            acceptance_criteria=clean_ac,
        )

        # Write hidden verification suite strictly in Plane A
        self.ground_truth_dir.mkdir(parents=True, exist_ok=True)
        suite_dir = self.ground_truth_dir / "hidden_verification_suite"
        suite_dir.mkdir(parents=True, exist_ok=True)

        clean_test_name = Path(hidden_test_filename or "test_hidden_verification.py").name
        if not clean_test_name.startswith("test_"):
            clean_test_name = f"test_{clean_test_name}"
        if not clean_test_name.endswith(".py"):
            clean_test_name = f"{clean_test_name}.py"

        if hidden_test_code.strip():
            test_path = suite_dir / clean_test_name
            test_path.write_text(hidden_test_code.strip() + "\n", encoding="utf-8")
            hidden_cmd_obj = HiddenTestCommand(
                test_id="hidden_agent_verification",
                description="Verify candidate fix resolves injected behavioral defect(s)",
                command=["pytest", "-q", clean_test_name],
                timeout_seconds=30,
                weight=1.0,
                must_pass=True,
            )
        else:
            hidden_cmd_obj = HiddenTestCommand(
                test_id="hidden_workspace_pytest",
                description="Run workspace verification test suite cleanly",
                command=["pytest", "-q"],
                timeout_seconds=30,
                weight=1.0,
                must_pass=True,
            )

        clean_root_cause = root_cause_summary.strip()
        if len(clean_root_cause) < 30:
            clean_root_cause = (
                f"{clean_root_cause or 'Behavioral defect injected into workspace implementation.'} "
                "Requires inspecting execution paths and validating boundary conditions."
            )

        clean_diag = [s.strip() for s in (expected_diagnostic_steps or []) if s and s.strip()]
        while len(clean_diag) < 3:
            defaults = [
                "Inspect repository files and run the baseline test suite to reproduce behavior.",
                "Trace execution flow across affected modules to isolate the root cause.",
                "Implement a minimal fix and verify all unit and hidden checks pass.",
            ]
            clean_diag.append(defaults[len(clean_diag)])

        defect = InjectedDefect(
            category=f"{self.assessment.role_track}-behavioral-defect",
            affected_files=safe_affected,
            affected_symbols=[],
            symptom_description=clean_symptoms[0] if len(clean_symptoms[0]) >= 10 else (
                f"{clean_symptoms[0]} — observed during verification."
            ),
            why_not_syntax_error=(
                "All source files compile and import cleanly; the failure only manifests at runtime."
            ),
        )

        hint_ladder = [
            SocraticHintTier(
                level=1,
                focus_area="Reproduction & Boundary Check",
                guidance="Start by running the existing tests and testing boundary inputs directly.",
                guiding_questions=[
                    "Which inputs or state transitions are not exercised by the baseline tests?"
                ],
            ),
            SocraticHintTier(
                level=2,
                focus_area="Affected Module Inspection",
                guidance=f"Trace the logic inside {', '.join(safe_affected[:2])} step by step.",
                guiding_questions=[
                    "Where does the implementation diverge from the acceptance criteria?"
                ],
            ),
            SocraticHintTier(
                level=3,
                focus_area="Targeted Fix & Verification",
                guidance="Apply a minimal fix and add regression tests for each edge case.",
                guiding_questions=[
                    "Do all edge cases pass without breaking existing callers?"
                ],
            ),
        ]

        ground_truth = GroundTruthIncident(
            incident_id=ticket.ticket_id,
            session_id=f"staged-{self.assessment.assessment_id}",
            role_track=self.assessment.role_track,
            defect_count=1,
            defects=[defect],
            root_cause_summary=clean_root_cause,
            expected_diagnostic_sequence=clean_diag,
            canonical_fix_summary=(
                f"Fix the root cause across {', '.join(safe_affected[:3])} and verify with pytest."
            ),
            hidden_verification_commands=[hidden_cmd_obj],
            socratic_hint_ladder=hint_ladder,
            incident_ticket=ticket,
        )

        (self.ground_truth_dir / "GroundTruthIncident.json").write_text(
            ground_truth.model_dump_json(indent=2),
            encoding="utf-8",
        )
        (self.ground_truth_dir / "CandidateTicket.json").write_text(
            ticket.model_dump_json(indent=2),
            encoding="utf-8",
        )
        (self.ground_truth_dir / "scenario_meta.json").write_text(
            json.dumps(
                {
                    "affected_files": safe_affected,
                    "hidden_test_commands": [" ".join(hidden_cmd_obj.command)],
                    "engine": "organizer_coding_agent",
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        self.scenario_updated = True
        self.latest_ticket = ticket
        self.latest_ground_truth = ground_truth
        clean_problem_md = (problem_statement_md or "").strip()
        if not clean_problem_md:
            # Synthesize a crisp, natural-language problem statement for candidates
            # (no internal code spoilers or variable names)
            symptom_lines = "\n".join(f"- {s}" for s in clean_symptoms)
            ac_lines = "\n".join(f"- {a}" for a in clean_ac)
            clean_problem_md = (
                f"## {ticket.title}\n\n"
                f"### Background & Reported Behavior\n{symptom_lines}\n\n"
                f"### What You Need to Deliver\n{ac_lines}\n"
            )
        self.updated_problem_statement_md = clean_problem_md
        self._record_step(
            action="SCENARIO_SAVED",
            tool_name="save_assessment_scenario",
            summary=f"Saved Candidate Problem Brief, Answer Key & Hidden Suite ({len(safe_affected)} file(s))",
            detail=f"Ticket: {ticket.title}\nRoot cause: {ground_truth.root_cause_summary}",
        )
        return {
            "saved": True,
            "ticket_title": ticket.title,
            "affected_files": safe_affected,
            "hidden_test_commands": [" ".join(hidden_cmd_obj.command)],
            "problem_statement_saved": True,
        }
