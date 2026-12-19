"""Jailed Plane A workspace tools with automatic step citation logging."""

from __future__ import annotations

import difflib
import json
import py_compile
import shlex
import shutil
import subprocess
import sys
import threading
import tomllib
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from app.ingestion.git_ops import (
    cleanup_ephemeral_build_artifacts,
    commit_checkpoint,
    get_commit_diff,
    initialize_clean_baseline,
    is_ephemeral_artifact_path,
)
from app.languages import ALLOWED_SAFE_TEST_EXECUTABLES
from app.logging_utils import get_logger
from app.memory.guardrails import check_problem_brief_spoilers
from app.memory.schemas import WorkspaceGuardrails
from app.middleware.path_jail import resolve_jailed_path
from app.organizer_agent.cancellation import AgentRunCancelledError
from app.organizer_agent.dossier import (
    AssessmentDossier,
    build_assessment_dossier_from_scenario,
    save_assessment_dossier,
)
from app.organizer_agent.schemas import AgentStepCitation
from app.schemas.assessment import AssessmentConfig
from app.schemas.incident import (
    GroundTruthIncident,
    HiddenTestCommand,
    IncidentTicket,
    InjectedDefect,
    SocraticHintTier,
)
from app.terminal.env_scrubber import build_safe_subprocess_env

logger = get_logger("organizer_agent.tools", plane="PLANE_A")

IGNORED_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"})
ALLOWED_TEST_RUNNERS = ALLOWED_SAFE_TEST_EXECUTABLES
_FORBIDDEN_SHELL_TOKENS = frozenset({";", "&&", "||", "|", "`", "$("})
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
        cancel_event: threading.Event | None = None,
        guardrails: WorkspaceGuardrails | None = None,
        on_step: Callable[[AgentStepCitation], None] | None = None,
    ) -> None:
        self.repo_dir = repo_dir.resolve()
        self.ground_truth_dir = ground_truth_dir.resolve()
        self.assessment = assessment
        self.allow_writes = allow_writes
        self.cancel_event = cancel_event
        self.guardrails: WorkspaceGuardrails = guardrails or WorkspaceGuardrails()
        self._on_step = on_step
        self.steps: list[AgentStepCitation] = []
        self.files_changed: list[str] = []
        self.scenario_updated: bool = False
        self.latest_ticket: IncidentTicket | None = None
        self.latest_ground_truth: GroundTruthIncident | None = None
        self.latest_dossier: AssessmentDossier | None = None
        self.updated_problem_statement_md: str | None = None

    def check_cancelled(self) -> None:
        """Halt immediately with a cited CANCELLED step if the organizer stopped the run."""
        if self.cancel_event is not None and self.cancel_event.is_set():
            if not any(s.action == "CANCELLED" for s in self.steps):
                self._record_step(
                    action="CANCELLED",
                    tool_name="cancellation",
                    summary="Stopped by organizer",
                    status="info",
                )
            raise AgentRunCancelledError("Stopped by organizer")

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
        if self._on_step is not None:
            try:
                self._on_step(step)
            except Exception as exc:  # noqa: BLE001
                logger.debug("on_step callback failed: %s", exc)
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

    def _jail_ground_truth(self, raw_path: str) -> tuple[Path, str]:
        """Strictly jail a Plane A relative path inside `self.ground_truth_dir`."""
        cleaned = (raw_path or "").strip().replace("\\", "/").lstrip("./")
        if not cleaned or "\x00" in cleaned:
            raise ValueError("Hidden suite path must be a non-empty relative path.")
        parts = PurePosixPath(cleaned).parts
        if any(p == ".." for p in parts) or cleaned.startswith("/") or (parts and ":" in parts[0]):
            raise ValueError(f"Unsafe Plane A path rejected: {raw_path!r}")
        if ".git" in parts:
            raise ValueError("Direct access to .git metadata is forbidden.")
        # Reject symlinks anywhere along the un-resolved chain inside ground_truth_dir
        probe = self.ground_truth_dir
        for part in parts:
            probe = probe / part
            if probe.is_symlink():
                raise ValueError(f"Symbolic links are forbidden in Plane A: {raw_path!r}")
        resolved = resolve_jailed_path(self.ground_truth_dir, cleaned)
        if not resolved.is_relative_to(self.ground_truth_dir):
            raise ValueError(f"Path escapes Plane A ground truth directory: {raw_path!r}")
        rel = resolved.relative_to(self.ground_truth_dir).as_posix()
        return resolved, rel

    def _track_changed(self, rel_path: str) -> None:
        if not is_ephemeral_artifact_path(rel_path) and rel_path not in self.files_changed:
            self.files_changed.append(rel_path)

    # ------------------------------------------------------------------
    # Read-only tools (available in both Chat/Plan and Coding Agent mode)
    # ------------------------------------------------------------------

    def list_files(self, subdir: str = "") -> dict[str, Any]:
        """List relative file paths inside the staged repository."""
        self.check_cancelled()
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
        self.check_cancelled()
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
        self.check_cancelled()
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

    def read_hidden_suite(self, filename: str = "", max_chars: int = 12000) -> dict[str, Any]:
        """Organizer-only Plane A tool to list or read staged hidden tests & answer keys."""
        self.check_cancelled()
        cleaned = (filename or "").strip()
        if not cleaned:
            files: list[str] = []
            if self.ground_truth_dir.is_dir():
                for p in sorted(self.ground_truth_dir.rglob("*")):
                    if not p.is_file() or p.is_symlink():
                        continue
                    rel_parts = p.relative_to(self.ground_truth_dir).parts
                    if any(part in IGNORED_DIRS for part in rel_parts):
                        continue
                    rel = p.relative_to(self.ground_truth_dir).as_posix()
                    if is_ephemeral_artifact_path(rel):
                        continue
                    files.append(rel)
            self._record_step(
                action="READ_FILE",
                tool_name="read_hidden_suite",
                summary=(
                    f"Listed Plane A hidden suite ({len(files)} file"
                    f"{'s' if len(files) != 1 else ''})"
                ),
                status="done" if files else "info",
                detail="\n".join(files[:80]) if files else "(no Plane A scenario files saved yet)",
            )
            return {"files": files[:100], "count": len(files)}

        try:
            target, rel = self._jail_ground_truth(cleaned)
            if not target.is_file() and not rel.startswith("hidden_verification_suite/"):
                alt_target, alt_rel = self._jail_ground_truth(f"hidden_verification_suite/{rel}")
                if alt_target.is_file():
                    target, rel = alt_target, alt_rel
        except ValueError as exc:
            self._record_step(
                action="READ_FILE",
                tool_name="read_hidden_suite",
                summary=f"Rejected hidden suite read: {exc}",
                target_path=cleaned,
                status="error",
            )
            return {"error": str(exc)}

        if not target.is_file():
            self._record_step(
                action="READ_FILE",
                tool_name="read_hidden_suite",
                summary=f"Hidden suite file not found: {rel}",
                target_path=rel,
                status="error",
            )
            return {"error": f"Hidden suite file not found: {rel}"}

        text = target.read_text(encoding="utf-8", errors="replace")
        line_count = len(text.splitlines())
        truncated = len(text) > max_chars
        self._record_step(
            action="READ_FILE",
            tool_name="read_hidden_suite",
            summary=f"Read Plane A artifact {rel} ({line_count} lines)",
            target_path=rel,
        )
        return {
            "path": rel,
            "lines": line_count,
            "truncated": truncated,
            "content": text[:max_chars],
        }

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
        self.check_cancelled()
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
            if self.guardrails.enforce_hidden_test_isolation:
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
            self._record_step(
                action="GUARDRAIL",
                tool_name="write_file",
                summary=f"Hidden-test isolation guardrail relaxed; allowing write to {rel}",
                target_path=rel,
                status="info",
            )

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

        # Validate multi-language syntax when guardrail is enabled
        if self.guardrails.enforce_no_syntax_errors:
            suffix = target.suffix.lower()
            syntax_err: str | None = None
            if suffix == ".py":
                try:
                    py_compile.compile(str(target), doraise=True)
                except py_compile.PyCompileError as exc:
                    syntax_err = f"Python syntax error in {rel}: {exc}"
            elif suffix == ".json":
                try:
                    json.loads(content)
                except json.JSONDecodeError as exc:
                    syntax_err = f"JSON parse error in {rel}: {exc}"
            elif suffix in {".yaml", ".yml"}:
                try:
                    list(yaml.safe_load_all(content))
                except yaml.YAMLError as exc:
                    syntax_err = f"YAML parse error in {rel}: {exc}"
            elif suffix == ".toml":
                try:
                    tomllib.loads(content)
                except tomllib.TOMLDecodeError as exc:
                    syntax_err = f"TOML parse error in {rel}: {exc}"
            elif suffix in {".js", ".mjs", ".cjs"} and shutil.which("node"):
                chk = subprocess.run(
                    [shutil.which("node") or "node", "--check", str(target)],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if chk.returncode != 0:
                    syntax_err = (
                        f"JavaScript syntax error in {rel}: "
                        f"{(chk.stderr or chk.stdout).strip()[:400]}"
                    )

            if syntax_err is not None:
                # Revert broken syntax automatically
                if existed:
                    target.write_text("\n".join(old_lines) + "\n", encoding="utf-8")
                else:
                    target.unlink(missing_ok=True)
                self._record_step(
                    action="SYNTAX_ERROR",
                    tool_name="write_file",
                    summary=f"Rejected syntax error in {rel} (reverted)",
                    target_path=rel,
                    status="error",
                    detail=syntax_err,
                )
                return {"error": syntax_err}
        else:
            self._record_step(
                action="GUARDRAIL",
                tool_name="write_file",
                summary=f"Syntax validation guardrail relaxed for {rel}",
                target_path=rel,
                status="info",
            )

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
        self.check_cancelled()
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
        self.check_cancelled()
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
        self.check_cancelled()
        blocked = self._require_write_access("run_tests")
        if blocked:
            return blocked
        raw_cmd = (command or "").strip() or "pytest -q"
        if any(tok in raw_cmd for tok in _FORBIDDEN_SHELL_TOKENS):
            self._record_step(
                action="RUN_TESTS",
                tool_name="run_tests",
                summary="Blocked shell chaining tokens in verification command",
                status="error",
            )
            return {"error": "Shell chaining metacharacters (;, &&, |, backticks) are not allowed."}
        try:
            parts = shlex.split(raw_cmd)
        except ValueError as exc:
            return {"error": f"Invalid command syntax: {exc}"}
        if not parts:
            parts = ["pytest", "-q"]

        executable = parts[0].lower()
        if executable not in ALLOWED_TEST_RUNNERS:
            self._record_step(
                action="RUN_TESTS",
                tool_name="run_tests",
                summary=f"Blocked unsupported command '{parts[0]}'",
                status="error",
            )
            return {
                "error": (
                    f"Command '{parts[0]}' is not in the allowed verification runners "
                    "(pytest, python, node, npm, npx, go, cargo, javac, java, mvn, gradle, "
                    "g++, gcc, clang++, cmake, ctest, make, dotnet, ruby, rspec, php, phpunit, bash)."
                )
            }

        if executable == "pytest":
            cmd = [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", *parts[1:]]
        elif executable in {"python", "python3"}:
            cmd = [sys.executable, "-B", *parts[1:]]
        else:
            resolved_bin = shutil.which(parts[0])
            if not resolved_bin:
                msg = (
                    f"Runtime '{parts[0]}' is not installed on this host. "
                    "You can still author the code & tests cleanly; install the toolchain locally "
                    "or deploy with Cloud Run multi-language runtimes to execute it."
                )
                self._record_step(
                    action="RUN_TESTS",
                    tool_name="run_tests",
                    summary=f"Runtime '{parts[0]}' not installed on this host",
                    status="info",
                    detail=msg,
                )
                return {"command": raw_cmd, "exit_code": 127, "output": msg}
            cmd = [resolved_bin, *parts[1:]]

        run_env = build_safe_subprocess_env(self.repo_dir)
        stdout_text = ""
        stderr_text = ""
        returncode = 0
        stop_watcher = threading.Event()
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.repo_dir),
                env=run_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            watcher_thread: threading.Thread | None = None
            if self.cancel_event is not None:
                cancel_ev = self.cancel_event

                def _watch_cancel() -> None:
                    while not stop_watcher.is_set():
                        if cancel_ev.is_set():
                            try:
                                proc.kill()
                            except OSError:
                                pass
                            return
                        stop_watcher.wait(0.1)

                watcher_thread = threading.Thread(target=_watch_cancel, daemon=True)
                watcher_thread.start()

            try:
                stdout_text, stderr_text = proc.communicate(timeout=30)
                returncode = proc.returncode if proc.returncode is not None else 1
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                self._record_step(
                    action="RUN_TESTS",
                    tool_name="run_tests",
                    summary=f"Test command timed out: {command}",
                    status="error",
                )
                return {"error": "Test execution timed out after 30s."}
            finally:
                stop_watcher.set()
                if watcher_thread is not None:
                    watcher_thread.join(timeout=1.0)
        finally:
            cleanup_ephemeral_build_artifacts(self.repo_dir)

        self.check_cancelled()

        output = ((stdout_text or "") + "\n" + (stderr_text or "")).strip()
        tail = output[-2000:] if output else "(no output)"
        status_label = "passed" if returncode == 0 else f"exited {returncode}"
        self._record_step(
            action="RUN_TESTS",
            tool_name="run_tests",
            summary=f"Ran `{command}` ({status_label})",
            status="done" if returncode == 0 else "info",
            detail=tail,
        )
        return {
            "command": command,
            "exit_code": returncode,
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
        hidden_test_command: str = "",
        clues: list[str] | None = None,
        severity: str = "SEV2",
        executive_overview: str = "",
        what_was_built_or_injected: str = "",
        how_candidate_is_evaluated: str = "",
        proficiency_rubric_json: str = "",
        reference_solution_walkthrough: str = "",
        hidden_tests_explained: list[str] | None = None,
        file_summaries: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Commit workspace changes and persist Plane A Ticket, Answer Key, Dossier & Hidden Tests."""
        self.check_cancelled()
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

        # Write hidden verification suite strictly in Plane A (language-agnostic)
        self.ground_truth_dir.mkdir(parents=True, exist_ok=True)
        suite_dir = self.ground_truth_dir / "hidden_verification_suite"
        suite_dir.mkdir(parents=True, exist_ok=True)

        clean_test_name = Path(hidden_test_filename or "test_hidden_verification.py").name
        if not clean_test_name or clean_test_name in {".", ".."}:
            clean_test_name = "test_hidden_verification.py"

        parsed_custom_cmd: list[str] = []
        if hidden_test_command and hidden_test_command.strip():
            try:
                toks = shlex.split(hidden_test_command.strip())
                if toks and toks[0].lower() in ALLOWED_TEST_RUNNERS:
                    parsed_custom_cmd = toks
            except ValueError:
                parsed_custom_cmd = []

        if hidden_test_code.strip():
            test_path = suite_dir / clean_test_name
            test_path.write_text(hidden_test_code.strip() + "\n", encoding="utf-8")
            if parsed_custom_cmd:
                cmd_list = parsed_custom_cmd
            elif clean_test_name.endswith(".py"):
                cmd_list = ["python", "-m", "pytest", "-q", f"hidden_verification_suite/{clean_test_name}"]
            elif clean_test_name.endswith((".js", ".mjs", ".cjs")):
                cmd_list = ["node", "--test", f"hidden_verification_suite/{clean_test_name}"]
            elif clean_test_name.endswith(".ts"):
                cmd_list = ["npx", "tsx", "--test", f"hidden_verification_suite/{clean_test_name}"]
            elif clean_test_name.endswith("_test.go"):
                cmd_list = ["go", "test", "./..."]
            else:
                cmd_list = ["python", "-m", "pytest", "-q"]
            hidden_cmd_obj = HiddenTestCommand(
                test_id="hidden_agent_verification",
                description="Verify candidate fix resolves injected behavioral defect(s)",
                command=cmd_list,
                timeout_seconds=45,
                weight=1.0,
                must_pass=True,
            )
        else:
            hidden_cmd_obj = HiddenTestCommand(
                test_id="hidden_workspace_verification",
                description="Run workspace verification test suite cleanly",
                command=parsed_custom_cmd or ["python", "-m", "pytest", "-q"],
                timeout_seconds=45,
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
                f"### Context & System Overview\n"
                f"You are investigating a reported production issue in **{self.assessment.title}**. "
                "The application compiles and baseline checks pass, but end-to-end behavior diverges "
                "from business requirements under real operating conditions.\n\n"
                f"### Reported Incident & Business Impact\n{symptom_lines}\n\n"
                f"### Expected Outcomes & Acceptance Criteria\n{ac_lines}\n\n"
                "### Constraints\n"
                "- Preserve existing public interfaces and baseline test compatibility.\n"
                "- Handle edge cases cleanly and add targeted regression tests."
            )

        if self.guardrails.enforce_natural_language_brief:
            spoiler_warnings, sanitized_md = check_problem_brief_spoilers(
                clean_problem_md,
                safe_affected,
            )
            if spoiler_warnings:
                clean_problem_md = sanitized_md
                self._record_step(
                    action="GUARDRAIL",
                    tool_name="save_assessment_scenario",
                    summary=(
                        f"Sanitized {len(spoiler_warnings)} code spoiler"
                        f"{'s' if len(spoiler_warnings) != 1 else ''} from candidate problem brief"
                    ),
                    status="info",
                    detail="\n".join(f"- {w}" for w in spoiler_warnings),
                )
        else:
            self._record_step(
                action="GUARDRAIL",
                tool_name="save_assessment_scenario",
                summary="Natural-language brief spoiler guardrail relaxed; saved brief verbatim",
                status="info",
            )

        self.updated_problem_statement_md = clean_problem_md

        # Parse optional file_summaries defensively if an LLM passed JSON string
        parsed_file_summaries: dict[str, str] | None = None
        if isinstance(file_summaries, dict):
            parsed_file_summaries = {
                str(k): str(v) for k, v in file_summaries.items() if str(k).strip()
            }
        elif isinstance(file_summaries, str) and file_summaries.strip():
            try:
                raw_fs = json.loads(file_summaries)
                if isinstance(raw_fs, dict):
                    parsed_file_summaries = {
                        str(k): str(v) for k, v in raw_fs.items() if str(k).strip()
                    }
            except ValueError:
                parsed_file_summaries = None

        all_changed_files = list(dict.fromkeys([*_diff_files, *self.files_changed]))
        dossier = build_assessment_dossier_from_scenario(
            assessment=self.assessment,
            ground_truth_dir=self.ground_truth_dir,
            ticket=ticket,
            ground_truth=ground_truth,
            candidate_problem_statement_md=clean_problem_md,
            diff_text=_diff_text,
            files_changed=all_changed_files,
            executive_overview=executive_overview,
            what_was_built_or_injected=what_was_built_or_injected,
            how_candidate_is_evaluated=how_candidate_is_evaluated,
            proficiency_rubric_json=proficiency_rubric_json,
            reference_solution_walkthrough=reference_solution_walkthrough,
            hidden_tests_explained=hidden_tests_explained,
            file_summaries=parsed_file_summaries,
            inline_hidden_test_code=hidden_test_code,
        )
        self.latest_dossier = save_assessment_dossier(self.ground_truth_dir, dossier)

        self._record_step(
            action="SCENARIO_SAVED",
            tool_name="save_assessment_scenario",
            summary=(
                "Saved Candidate Problem Brief, Assessment Dossier, Answer Key & Hidden Suite "
                f"({len(safe_affected)} file(s))"
            ),
            detail=f"Ticket: {ticket.title}\nRoot cause: {ground_truth.root_cause_summary}",
        )
        return {
            "saved": True,
            "ticket_title": ticket.title,
            "affected_files": safe_affected,
            "hidden_test_commands": [" ".join(hidden_cmd_obj.command)],
            "problem_statement_saved": True,
            "dossier_saved": True,
        }
