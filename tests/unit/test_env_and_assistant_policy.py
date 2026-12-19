"""Unit tests for git clone env builder, PTY env scrubbing with candidate key, and assistant privacy."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from app.harness.candidate_assistant import (
    _format_offline_chat_reply,
    build_chat_system_instruction,
)
from app.ingestion.repo_loader import _shallow_clone_github, build_safe_git_clone_env
from app.terminal import build_scrubbed_pty_env


def test_git_clone_env_preserves_windows_dns_vars_and_strips_plane_a_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("WINDIR", r"C:\Windows")
    monkeypatch.setenv("TEMP", r"C:\Temp")
    monkeypatch.setenv("USERPROFILE", r"C:\Users\runner")
    monkeypatch.setenv("GEMINI_API_KEY", "plane-a-gemini-secret")
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", "plane-a-antigravity-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "plane-a-google-secret")

    env = build_safe_git_clone_env()

    assert env.get("SYSTEMROOT") == r"C:\Windows"
    assert env.get("WINDIR") == r"C:\Windows"
    assert env.get("TEMP") == r"C:\Temp"
    assert env.get("USERPROFILE") == r"C:\Users\runner"
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert "GEMINI_API_KEY" not in env
    assert "ANTIGRAVITY_API_KEY" not in env
    assert "GOOGLE_API_KEY" not in env


def test_shallow_clone_github_passes_safe_env_and_shell_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("WINDIR", r"C:\Windows")
    monkeypatch.setenv("GEMINI_API_KEY", "plane-a-gemini-secret")
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", "plane-a-antigravity-secret")

    captured: dict[str, Any] = {}

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    dst = tmp_path / "cloned_repo"
    _shallow_clone_github("https://github.com/octocat/Hello-World", dst, timeout_seconds=30)

    assert captured["cmd"][:5] == ["git", "clone", "--depth", "1", "--single-branch"]
    assert captured["kwargs"]["shell"] is False
    passed_env = captured["kwargs"]["env"]
    assert passed_env.get("SYSTEMROOT") == r"C:\Windows"
    assert passed_env.get("WINDIR") == r"C:\Windows"
    assert passed_env["GIT_TERMINAL_PROMPT"] == "0"
    assert "GEMINI_API_KEY" not in passed_env
    assert "ANTIGRAVITY_API_KEY" not in passed_env


def test_build_scrubbed_pty_env_exposes_candidate_key_only_when_passed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "plane-a-gemini-secret")
    monkeypatch.setenv("ANTIGRAVITY_API_KEY", "plane-a-antigravity-secret")
    monkeypatch.setenv("GOOGLE_API_KEY", "plane-a-google-secret")

    with_key = build_scrubbed_pty_env(
        tmp_path / "repo",
        "sess-pty-1",
        candidate_api_key="bf_cand_0123456789abcdef01234567",
    )
    assert with_key["CANDIDATE_GEMINI_API_KEY"] == "bf_cand_0123456789abcdef01234567"
    assert "GEMINI_API_KEY" not in with_key
    assert "ANTIGRAVITY_API_KEY" not in with_key
    assert "GOOGLE_API_KEY" not in with_key

    without_key = build_scrubbed_pty_env(
        tmp_path / "repo",
        "sess-pty-2",
        candidate_api_key=None,
    )
    assert "CANDIDATE_GEMINI_API_KEY" not in without_key
    assert "GEMINI_API_KEY" not in without_key
    assert "ANTIGRAVITY_API_KEY" not in without_key

    blank_key = build_scrubbed_pty_env(
        tmp_path / "repo",
        "sess-pty-3",
        candidate_api_key="   ",
    )
    assert "CANDIDATE_GEMINI_API_KEY" not in blank_key


def test_assistant_system_instruction_is_server_side_and_offline_reply_is_clean() -> None:
    sys_inst = build_chat_system_instruction(
        candidate_chat_instructions="Never emit complete code patches.",
        candidate_chat_skills=["socratic-advisor", "docs-helper"],
    )
    assert "Never emit complete code patches." in sys_inst
    assert "socratic-advisor" in sys_inst
    assert "docs-helper" in sys_inst

    offline = _format_offline_chat_reply(
        prompt_text="Why does retry backoff overflow?",
        target_files=["service/retry.py"],
    )
    assert "Active Organizer Skills" not in offline
    assert "Active Organizer Instructions" not in offline
    assert "gemini-" not in offline.lower()
    assert "Never emit complete code patches." not in offline
    assert "socratic-advisor" not in offline
