"""Fixtures for task-checks: a throwaway git project with one sub-phase plan."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "task-checks"
GUARD = Path.home() / "dev" / "archon-workflows" / "coding-loop" / "hooks" / "bash_guard.py"
SUITE_LIST = {"commands": [], "suite_commands": ["uv run pytest -q"], "suite_patterns": ["(^|\\s)pytest(\\s|$)"]}


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=root, check=True,
                   capture_output=True)


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A git project whose task 07.2 has two commands; the cache lives in tmp_path."""
    root = tmp_path / "proj"
    (root / "docs" / "subtask" / "phase-07").mkdir(parents=True)
    (root / "tests").mkdir()
    git(root, "init", "-q")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("BASH_GUARD", str(tmp_path / "no-guard.py"))  # this script's own rules only, unless a test sets it
    return root


def plan(root: Path, commands: list, tid: str = "07.2", sub: str = "07.02") -> None:
    doc = {"subphase_id": sub, "tasks": [{"task_id": tid, "task_name": "Do a thing", "commands": commands}]}
    (root / "docs" / "subtask" / "phase-07" / f"{sub}.json").write_text(json.dumps(doc))
    git(root, "add", "-A")
    git(root, "commit", "-qm", "plan", "--allow-empty")


def run(root: Path, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "task_checks.py"), *args], cwd=root,
                          capture_output=True, text=True, env={**os.environ, **(env or {})})
