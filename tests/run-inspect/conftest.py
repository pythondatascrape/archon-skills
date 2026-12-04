"""Fixtures for run-inspect: a fake Archon home holding one project's run state and run folders."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "run-inspect"

STATE = {
    "phase": "07", "state": "AWAITING_CLARIFICATION", "branch": "phase/07", "current_task": "07.3", "attempt": 2,
    "cursor": 2, "pending": None, "strikes": 1, "stopped": None,
    "done": {"07.1": {"gate": "GREEN"}, "07.2": {"gate": "GREEN"}},
    "clarification": {"task": "07.3", "questions": ["Which folder holds the new migration?"]},
    "failures": [{"task": "07.3", "reason": f"gate RED: test_x failed ({i})"} for i in range(6)],
    "history": [{"from": f"S{i}", "to": f"S{i + 1}", "reason": f"step {i}"} for i in range(9)],
    "findings": [{"id": "ADV-001", "severity": "P1", "status": "OPEN"}, {"id": "ADV-002", "severity": "P2", "status": "RESOLVED"}],
    "suite_runs": {"count": 2, "log": [{"label": "start-checks", "command": "uv run pytest -q", "exit": 0}]},
    "pr": {"number": 12, "url": "https://example.invalid/pr/12"},
    "big_blob": {"k": "v" * 50000},
}


@pytest.fixture
def home(tmp_path):
    """ARCHON_HOME with project "proj" (a folder project) and a repo checkout at tmp_path/proj."""
    archon = tmp_path / "archon"
    ws = archon / "workspaces" / "_folder" / "proj"
    st = ws / "state" / "coding-loop" / "phase-07"
    st.mkdir(parents=True)
    (st / "state.json").write_text(json.dumps(STATE))
    older = ws / "state" / "coding-loop" / "phase-06"
    older.mkdir(parents=True)
    (older / "state.json").write_text(json.dumps({"phase": "06", "state": "COMPLETE"}))
    past = time.time() - 3600
    os.utime(older / "state.json", (past, past))
    runs = ws / "artifacts" / "runs"
    for i, rid in enumerate(("aaa111", "bbb222")):
        d = runs / rid
        (d / "interview").mkdir(parents=True)
        (d / "report.md").write_text("# Report\n" + "".join(f"line {n}\n" for n in range(200)))
        (d / "interview" / "state.json").write_text(json.dumps({"pending": {"id": "Q-07-003", "question": "Pick a name?"}}))
        os.utime(d, (past + i * 60, past + i * 60))
    repo = tmp_path / "proj"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    return {"archon": archon, "repo": repo}


def run(home: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "run_inspect.py"), *args], cwd=home["repo"],
                          capture_output=True, text=True, env={**os.environ, "ARCHON_HOME": str(home["archon"])})
