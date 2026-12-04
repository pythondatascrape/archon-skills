"""Fixtures for plan-query: a project laid out the way compile and decompose leave it."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2] / "plan-query"

TASK = {
    "task_id": "15.3", "task_name": "Implement the Server page restore", "task_type": "FEATURE", "status": "PENDING",
    "requirements": ["CW-118", "AC-15-002"], "depends_on": ["15.2"],
    "files": [f"src/pkg/file{i}.py" for i in range(40)], "frozen": ["docs/x.md"],
    "rules": [{"id": f"15.3-R{i}", "subject": "src/pkg/restore.py", "property": f"p{i}",
               "value": f"Rule number {i} says something specific", "source": "docs/phase_docs/phase-15.md",
               "quote": f"Quote {i}"} for i in range(1, 6)],
    "tests": [{"name": "test_restore_works", "file": "tests/test_restore.py", "class": "POSITIVE", "covers": ["15.3-R1"]}],
    "commands": [{"command": "uv run pytest -q tests/test_restore.py", "source": "ci"}],
}

PHASE_DOC = """# Phase 15

## 2. Requirements addressed

- **CW-118 — Restore works:** the restore leaves a working server.

## 6. Work units

### 15.2 — Restore

Restore text.

## 16. Risks and open decisions

D-25 items are listed here.
"""

CONTRACTS = """# Contracts

## C-01 — Identity

Identity text.

## C-02 — Authentication and capability scope

Auth line one.
Auth line two.

## C-03 — Storage

Storage text.
"""


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    sub = root / "docs" / "subtask" / "phase-15"
    sub.mkdir(parents=True)
    (sub / "15.03.json").write_text(json.dumps({"subphase_id": "15.03", "tasks": [TASK]}))
    (root / "docs" / "tasks").mkdir()
    (root / "docs" / "tasks" / "phase-15.json").write_text(json.dumps({
        "phase_id": "15", "tasks": [TASK],
        "clarifications": [{"clarification_id": "CLAR-15-027", "question": "May older tests change?",
                            "answer": "Yes, the same rule as Phase 14. " + "Long detail. " * 30}]}))
    (root / "docs" / "phase_docs").mkdir()
    (root / "docs" / "phase_docs" / "phase-15.md").write_text(PHASE_DOC)
    (root / "docs" / "phase_docs" / "contracts.md").write_text(CONTRACTS)
    (root / "contracts" / "decisions").mkdir(parents=True)
    (root / "contracts" / "decisions" / "D-25.json").write_text(json.dumps(
        {"id": "D-25", "title": "Restore choices", "decision": "Keep skills on", "status": "accepted"}))
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "plan_query.py"), *args], cwd=root,
                          capture_output=True, text=True)
