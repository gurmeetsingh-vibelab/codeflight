"""Post-injection syntax guard ensuring injected defects are NEVER trivial syntax errors."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import yaml


class SyntaxGuardError(RuntimeError):
    """Raised if an injected defect accidentally introduced a syntax/parse error."""


def verify_repository_parses_cleanly(repo_dir: Path) -> None:
    """Verify all Python, YAML, and JSON files in repo_dir parse without syntax errors."""
    for file_path in repo_dir.rglob("*"):
        if not file_path.is_file() or ".git" in file_path.parts:
            continue
        suffix = file_path.suffix.lower()
        text = file_path.read_text(encoding="utf-8", errors="strict")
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
