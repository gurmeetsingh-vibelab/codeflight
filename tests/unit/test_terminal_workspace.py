"""Unit tests for Plane B terminal environment scrubbing and interactive SessionTerminal navigation."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest
from app.terminal import SessionTerminal, build_scrubbed_pty_env


def test_build_scrubbed_pty_env_prepends_python_bin_and_strips_plane_a_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "plane-a-gemini-secret-xyz")
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", "plane-a-antigravity-secret-xyz")
    monkeypatch.setenv("GOOGLE_API_KEY", "plane-a-google-secret-xyz")
    monkeypatch.setenv("DATABASE_PASSWORD", "plane-a-db-password-xyz")

    env = build_scrubbed_pty_env(tmp_path / "repo", "sess-term-env-1")

    expected_py_bin = str(Path(sys.executable).parent)
    path_entries = [entry for entry in env["PATH"].split(os.pathsep) if entry]
    assert path_entries, "PATH must not be empty in scrubbed PTY env"
    assert os.path.normcase(path_entries[0]) == os.path.normcase(expected_py_bin)

    assert "GEMINI_API_KEY" not in env
    assert "ANTIGRAVITY_API_KEY" not in env
    assert "GOOGLE_API_KEY" not in env
    assert "DATABASE_PASSWORD" not in env
    assert env["BUGFORGE_PLANE"] == "PLANE_B"
    assert env["BUGFORGE_SESSION"] == "sess-term-env-1"


async def _drain_until(
    queue: asyncio.Queue[str | None],
    predicate_text: str,
    timeout: float = 8.0,
) -> str:
    """Collect chunks from terminal subscriber queue until predicate_text appears or timeout."""
    collected: list[str] = []
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        try:
            chunk = await asyncio.wait_for(queue.get(), timeout=min(remaining, 0.5))
        except TimeoutError:
            continue
        if chunk is None:
            break
        collected.append(chunk)
        joined = "".join(collected)
        if predicate_text in joined:
            return joined
    return "".join(collected)


def test_session_terminal_cd_tests_and_python_version(tmp_path: Path) -> None:
    repo = tmp_path / "workspace_repo"
    tests_dir = repo / "tests"
    tests_dir.mkdir(parents=True)
    (tests_dir / "test_sample.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    async def _exercise() -> tuple[str, str, str]:
        term = SessionTerminal(session_id="sess-term-nav-1", workspace_repo=repo)
        try:
            await term.ensure_started()
            replay, queue = term.attach_subscriber()
            try:
                # Wait for initial prompt (or seed output)
                if "codeflight>" not in replay and os.name == "nt":
                    await _drain_until(queue, "codeflight>", timeout=6.0)

                # 1. Navigate into tests/ directory
                await term.write_input("cd tests\r")
                if os.name == "nt":
                    cd_out = await _drain_until(queue, "codeflight/tests>", timeout=6.0)
                else:
                    await term.write_input("pwd\n")
                    cd_out = await _drain_until(queue, "tests", timeout=6.0)

                # 2. Run python --version using the scrubbed venv PATH
                await term.write_input("python --version\r")
                py_out = await _drain_until(queue, "Python ", timeout=8.0)

                return cd_out, py_out, term.current_rel_cwd
            finally:
                term.detach_subscriber(queue)
        finally:
            await term.close()

    cd_output, py_output, rel_cwd = asyncio.run(_exercise())

    assert "The system cannot find the path specified" not in cd_output
    assert "No such file or directory" not in cd_output
    if os.name == "nt":
        assert "codeflight/tests>" in cd_output
        assert rel_cwd == "tests"
    assert "Python 3." in py_output
