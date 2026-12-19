"""Helpers for tailoring chaos scenarios and handling arbitrary external or greenfield repos."""

from __future__ import annotations

from pathlib import Path

from app.chaos.base import ChaosInjectionOutput
from app.schemas.common import RoleTrack, TaskType
from app.schemas.incident import (
    GroundTruthIncident,
    HiddenTestCommand,
    IncidentTicket,
    InjectedDefect,
    SocraticHintTier,
)

TEMPLATE_MARKERS: dict[RoleTrack, str] = {
    "sde": "fulfillment/inventory.py",
    "devops": "k8s/deployment.yaml",
    "security": "vault/documents.py",
    "qa": "payments/processor.py",
    "mlops": "mlservice/features.py",
    "aiops": "aiops_pipeline/correlator.py",
}

HIDDEN_CUSTOM_REPO_TEST = '''"""Hidden Plane A verification suite for organizer custom repository assessments."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path.cwd()


def test_repository_files_parse_cleanly() -> None:
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "hidden_verification_suite" in path.parts:
            continue
        suffix = path.suffix.lower()
        text = path.read_text(encoding="utf-8", errors="ignore")
        if suffix == ".py":
            ast.parse(text, filename=str(path))
        elif suffix in {".yaml", ".yml"}:
            list(yaml.safe_load_all(text))
        elif suffix == ".json":
            json.loads(text)


def test_repository_tests_pass_if_present() -> None:
    tests_dir = ROOT / "tests"
    if not tests_dir.is_dir() or not list(tests_dir.glob("test_*.py")):
        return
    env = dict(subprocess.os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        shell=False,
        env=env,
        timeout=45,
        check=False,
    )
    assert proc.returncode == 0, f"Repository test suite failed:\\n{proc.stdout}\\n{proc.stderr}"
'''


def is_curated_template_repo(role_track: RoleTrack, repo_dir: Path) -> bool:
    """Return True when repo_dir matches the expected curated starter template for role_track."""
    if role_track == "greenfield":
        return True
    marker = TEMPLATE_MARKERS.get(role_track)
    return bool(marker and (repo_dir / marker).is_file())


def tailor_output_for_organizer(
    output: ChaosInjectionOutput,
    *,
    task_type: TaskType = "BUG_FIX",
    custom_instructions: str = "",
) -> ChaosInjectionOutput:
    """Apply optional Organizer task_type and custom_instructions to the generated IncidentTicket."""
    cleaned_instructions = custom_instructions.strip()
    if task_type == "BUG_FIX" and not cleaned_instructions:
        return output

    ticket = output.ground_truth.incident_ticket
    clues = list(ticket.reproduction_clues)
    criteria = list(ticket.acceptance_criteria)

    if task_type != "BUG_FIX":
        clues.insert(0, f"Assessment Task Type: {task_type}")
    if cleaned_instructions:
        snippet = cleaned_instructions[:500]
        criteria.append(f"Organizer Requirements: {snippet}")

    updated_ticket = ticket.model_copy(
        update={
            "reproduction_clues": clues,
            "acceptance_criteria": criteria,
        }
    )
    updated_gt = output.ground_truth.model_copy(update={"incident_ticket": updated_ticket})
    return ChaosInjectionOutput(
        ground_truth=updated_gt,
        hidden_suite_files=dict(output.hidden_suite_files),
    )


def build_arbitrary_repo_output(
    *,
    session_id: str,
    role_track: RoleTrack,
    discovered_files: list[str],
    task_type: TaskType = "BUG_FIX",
    custom_instructions: str = "",
) -> ChaosInjectionOutput:
    """Generate a safe Plane A incident & verification suite for external/custom repositories."""
    key_files = [f for f in discovered_files if not f.startswith(".")][:5] or ["README.md"]
    cleaned_instructions = custom_instructions.strip()
    brief_summary = (
        cleaned_instructions[:300]
        if cleaned_instructions
        else f"Complete the {task_type.lower().replace('_', ' ')} engineering task for the {role_track} repository."
    )

    ground_truth = GroundTruthIncident(
        session_id=session_id,
        role_track=role_track,
        defect_count=1,
        defects=[
            InjectedDefect(
                category=f"custom_{task_type.lower()}",
                affected_files=key_files[:3],
                affected_symbols=[],
                symptom_description=f"Organizer custom {role_track} repository evaluation ({task_type}): {brief_summary}",
                why_not_syntax_error="Custom repository baseline preserved cleanly with zero syntax errors.",
            )
        ],
        root_cause_summary=(
            f"Organizer-scoped {role_track.upper()} assessment ({task_type}) over custom repository "
            f"files ({', '.join(key_files[:3])}). Candidate must analyze the codebase, satisfy all "
            f"organizer requirements, and keep tests and syntax verification green."
        ),
        expected_diagnostic_sequence=[
            "Inspect repository structure, README, and existing tests.",
            "Formulate a clear engineering plan or diagnostic hypothesis grounded in repository files.",
            "Implement clean, minimal changes satisfying the organizer specification.",
            "Run automated tests and syntax checks to verify zero regressions.",
        ],
        canonical_fix_summary=(
            f"Deliver clean, well-tested changes addressing the {task_type} objectives across "
            f"{', '.join(key_files[:3])} without introducing syntax or test regressions."
        ),
        hidden_verification_commands=[
            HiddenTestCommand(
                test_id="custom_repo_hidden_verification",
                description="Verify repository parses cleanly and automated test suite passes.",
                command=[
                    "python",
                    "-m",
                    "pytest",
                    "-q",
                    "hidden_verification_suite/test_hidden_custom.py",
                ],
                timeout_seconds=45,
                weight=1.0,
                must_pass=True,
            )
        ],
        socratic_hint_ladder=[
            SocraticHintTier(
                level=1,
                focus_area="Repository comprehension",
                guidance="Start by mapping the core modules and running any existing test suite to establish a verified baseline.",
                guiding_questions=["Which modules own the core workflow described in the brief?"],
            ),
            SocraticHintTier(
                level=2,
                focus_area="Targeted design & reproduction",
                guidance="Isolate the exact behavior or failure path with a focused reproduction test before editing implementation files.",
                guiding_questions=["What minimal test proves the current gap or requirement?"],
            ),
            SocraticHintTier(
                level=3,
                focus_area="Verification & regression safety",
                guidance="Ensure your diff stays scoped to the target files and all unit/integration tests pass after your final edit.",
                guiding_questions=["Did you re-run the full test suite after your final change?"],
            ),
        ],
        incident_ticket=IncidentTicket(
            ticket_id=f"ORG-{role_track.upper()}-001",
            source="JIRA",
            severity="SEV2",
            title=f"[{role_track.upper()}] {task_type.replace('_', ' ').title()} Assessment",
            environment=f"{role_track}-custom-repo",
            observed_symptoms=[brief_summary],
            reproduction_clues=[
                f"Key repository files discovered: {', '.join(key_files)}",
                f"Assessment Task Type: {task_type}",
            ],
            acceptance_criteria=[
                "Address all organizer requirements cleanly and idiomatically.",
                "Add or update automated tests verifying your solution.",
                "Ensure all repository source files parse cleanly with zero regressions.",
            ],
        ),
    )
    return ChaosInjectionOutput(
        ground_truth=ground_truth,
        hidden_suite_files={"test_hidden_custom.py": HIDDEN_CUSTOM_REPO_TEST},
    )
