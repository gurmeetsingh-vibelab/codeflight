"""Candidate Agent Flow / Loop Builder execution & Antigravity Python SDK script exporter."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.harness.workspace_tools import (
    list_workspace_files,
    read_jailed_file,
    run_workspace_test_cmd,
    search_workspace_code,
)
from app.schemas.harness import AgentFlowRequest, AgentFlowResponse, FlowStepResult


def render_antigravity_sdk_script(flow: AgentFlowRequest) -> str:
    """Generate a ready-to-run Antigravity Python SDK loop script inside Plane B."""
    files_repr = repr(flow.target_files)
    steps_repr = repr(flow.steps)
    return f'''"""Candidate-generated Antigravity Agent Loop: {flow.flow_name}

Run inside your sandbox terminal:
    python custom_agent_loop.py
Requires `pip install google-antigravity` for live agent execution.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys

GOAL = {flow.goal!r}
TARGET_FILES = {files_repr}
STEPS = {steps_repr}
MAX_ITERATIONS = {flow.max_iterations}
TEST_COMMAND = {flow.test_command!r}


async def run_loop() -> None:
    try:
        from google.antigravity import Agent, CapabilitiesConfig, LocalAgentConfig
    except ImportError:
        print("google-antigravity SDK not installed in this sandbox; running verification command only.")
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], check=False)
        sys.exit(proc.returncode)

    config = LocalAgentConfig(
        system_instructions=f"You are an autonomous debugging loop agent. Goal: {{GOAL}}",
        capabilities=CapabilitiesConfig(),
    )
    async with Agent(config) as agent:
        for iteration in range(1, MAX_ITERATIONS + 1):
            print(f"\\n=== Agent Loop Iteration {{iteration}}/{{MAX_ITERATIONS}} ===")
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q"],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0:
                print("All tests passed! Stopping loop.")
                return
            prompt = (
                f"Iteration {{iteration}}. Goal: {{GOAL}}. Target files: {{TARGET_FILES}}.\\n"
                f"Latest test output:\\n{{proc.stdout}}\\n{{proc.stderr}}"
            )
            response = await agent.chat(prompt)
            async for token in response:
                print(token, end="", flush=True)
            print()


if __name__ == "__main__":
    asyncio.run(run_loop())
'''


async def execute_agent_flow(
    *,
    session_id: str,
    workspace_repo: Path,
    flow: AgentFlowRequest,
) -> AgentFlowResponse:
    """Execute a candidate-configured multi-step Agent Loop inside Plane B."""
    step_results: list[FlowStepResult] = []
    tests_passed = False
    iterations_run = 0

    for iteration in range(1, flow.max_iterations + 1):
        iterations_run = iteration
        for step in flow.steps:
            if step == "RUN_TESTS":
                passed, exit_code, out = await asyncio.to_thread(
                    run_workspace_test_cmd, workspace_repo, session_id, flow.test_command
                )
                tests_passed = passed
                last_line = out.splitlines()[-1] if out else f"exit={exit_code}"
                step_results.append(
                    FlowStepResult(
                        iteration=iteration,
                        step=step,
                        status="ok" if passed else "failed",
                        summary=f"`{flow.test_command}` -> exit {exit_code} ({last_line[:160]})",
                    )
                )
            elif step == "SEARCH_CODE":
                hits = search_workspace_code(
                    workspace_repo, flow.search_query or flow.goal.split()[0], max_hits=5
                )
                step_results.append(
                    FlowStepResult(
                        iteration=iteration,
                        step=step,
                        status="ok",
                        summary=f"Found {len(hits)} code reference(s): {'; '.join(hits[:2]) or 'none'}",
                    )
                )
            elif step == "INSPECT_FILES":
                files = flow.target_files or list_workspace_files(workspace_repo)[:3]
                read_counts = []
                for f in files[:4]:
                    txt = read_jailed_file(workspace_repo, f)
                    if txt is not None:
                        read_counts.append(f"{f} ({len(txt.splitlines())}L)")
                step_results.append(
                    FlowStepResult(
                        iteration=iteration,
                        step=step,
                        status="ok",
                        summary=f"Inspected {', '.join(read_counts) or 'no matching files'}",
                    )
                )
            elif step == "AGENT_ANALYZE":
                step_results.append(
                    FlowStepResult(
                        iteration=iteration,
                        step=step,
                        status="ok",
                        summary=(
                            f"Evaluated goal '{flow.goal[:80]}' — "
                            f"{'tests green; ready to verify diff' if tests_passed else 'reproduced failure; refine patch and re-run loop'}."
                        ),
                    )
                )

        if tests_passed and flow.stop_on_tests_pass:
            break

    exported_path: str | None = None
    if flow.export_sdk_script:
        script_file = (workspace_repo / "custom_agent_loop.py").resolve()
        if script_file.is_relative_to(workspace_repo.resolve()):
            script_file.write_text(render_antigravity_sdk_script(flow), encoding="utf-8")
            exported_path = "custom_agent_loop.py"

    return AgentFlowResponse(
        flow_name=flow.flow_name,
        iterations_run=iterations_run,
        tests_passed=tests_passed,
        step_results=step_results,
        exported_script_path=exported_path,
    )
