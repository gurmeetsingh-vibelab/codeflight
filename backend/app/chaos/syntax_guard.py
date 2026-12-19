"""Post-injection multi-language syntax guard ensuring injected defects are NEVER syntax errors."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import yaml


class SyntaxGuardError(RuntimeError):
    """Raised if an injected defect accidentally introduced a syntax/parse error."""


_SKIP_DIRS = frozenset({".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"})


def verify_repository_parses_cleanly(repo_dir: Path) -> None:
    """Verify Python, YAML, JSON, TOML, and JS files in repo_dir parse without syntax errors."""
    node_bin = shutil.which("node")
    for file_path in repo_dir.rglob("*"):
        if not file_path.is_file() or any(part in _SKIP_DIRS for part in file_path.parts):
            continue
        suffix = file_path.suffix.lower()
        if suffix not in {".py", ".yaml", ".yml", ".json", ".toml", ".js", ".mjs", ".cjs"}:
            continue
        try:
            text = file_path.read_text(encoding="utf-8", errors="strict")
        except UnicodeDecodeError:
            continue

        if suffix == ".py":
            try:
                ast.parse(text, filename=str(file_path))
            except SyntaxError as exc:
                raise SyntaxGuardError(
                    f"Injected Python syntax error in {file_path.name}: {exc}"
                ) from exc
        elif suffix in {".yaml", ".yml"}:
            try:
                list(yaml.safe_load_all(text))
            except yaml.YAMLError as exc:
                raise SyntaxGuardError(
                    f"Injected YAML syntax error in {file_path.name}: {exc}"
                ) from exc
        elif suffix == ".json":
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                raise SyntaxGuardError(
                    f"Injected JSON syntax error in {file_path.name}: {exc}"
                ) from exc
        elif suffix == ".toml":
            try:
                tomllib.loads(text)
            except tomllib.TOMLDecodeError as exc:
                raise SyntaxGuardError(
                    f"Injected TOML syntax error in {file_path.name}: {exc}"
                ) from exc
        elif suffix in {".js", ".mjs", ".cjs"} and node_bin:
            proc = subprocess.run(
                [node_bin, "--check", str(file_path)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout).strip()[:300]
                raise SyntaxGuardError(
                    f"Injected JavaScript syntax error in {file_path.name}: {detail}"
                )
