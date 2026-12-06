"""Fixtures: a throwaway project with a registered phase 01 and a new phase 02."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "phase-creator" / "scripts" / "check_phase.py"

SECTIONS = ["Objective", "PRD Requirements Addressed", "Entry Criteria", "Scope", "Out of Scope",
            "Technical Requirements"]


def phase_doc(n: str, reqs: list[str], units: int = 2, extra: str = "") -> str:
    lines = [f"# Phase {n} — Thing {n}", "", "Status: planned, not executed.", ""]
    lines += ["## 1. Objective", "", "Do the thing in `src/app.py`.", "", "## 2. PRD Requirements Addressed", ""]
    lines += [f"- **{r}:** Text of {r}; C-01; AC-{n}-{i:03d}." for i, r in enumerate(reqs, 1)]
    lines += ["", "## 3. Entry Criteria", "", "- D-01 approved.", "", "## 4. Scope", "", "- x", "",
              "## 5. Out of Scope", "", "None.", "", "## 6. Technical Requirements", ""]
    for k in range(1, units + 1):
        lines += [f"### {n}.{k} — Unit {k}", "", f"**Traceability:** {', '.join(reqs)}.", "", "Body.", ""]
    lines += ["## 7. Acceptance Criteria", ""]
    lines += [f"- **AC-{n}-{i:03d}:** Text of {r}." for i, r in enumerate(reqs, 1)]
    return "\n".join(lines) + "\n" + extra


def write_project(root: Path, phase02: str | None = None, map_extra_row: str = "", readme_link: bool = True,
                  prd_reqs=("REQ-001", "REQ-002", "REQ-003")):
    d = root / "docs" / "phase_docs"
    d.mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("")
    (root / "pyproject.toml").write_text("[project]\nname = 'x'\n")  # compile needs a known language
    (root / "docs" / "PRD.md").write_text(
        "# PRD\n\n## Requirements register\n\n| ID | Requirement | Contract | Owner |\n| --- | --- | --- | --- |\n"
        + "".join(f"| {r} | Text of {r} | C-01 | x |\n" for r in prd_reqs))
    (d / "00-master-implementation-map.md").write_text(
        "# Map\n\n## Phase sequence\n\n| Phase | Deliverable | Dependency | Gate |\n| --- | --- | --- | --- |\n"
        "| [01](phase-01.md) | Thing 01 | None | AC-01-001 |\n"
        "| [02](phase-02.md) | Thing 02 | 01 | AC-02-001–002 |\n\n"
        "## Requirement inventory\n\n| Requirement | Obligation | Owner | Contract | Verification |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| REQ-001 | Text | [01](phase-01.md) | C-01 | AC-01-001 |\n"
        "| REQ-002 | Text | [02](phase-02.md) | C-01 | AC-02-001 |\n"
        "| REQ-003 | Text | [02](phase-02.md) | C-01 | AC-02-002 |\n" + map_extra_row + "\n"
        "## Decision register\n\n| ID | Decision | Recommendation / alternatives | Must resolve before |\n"
        "| --- | --- | --- | --- |\n| D-01 | Stack | Python | Phase 02 entry |\n")
    (d / "contracts.md").write_text("# Contracts\n\n## C-01 — Config\n")
    (d / "planning-audit.md").write_text(
        "# Audit\n\n| ID | Coverage | Owner | Contract | Verification |\n| --- | --- | --- | --- | --- |\n"
        "| REQ-001 | Planned | 01 | C-01 | AC-01-001 |\n| REQ-002 | Planned | 02 | C-01 | AC-02-001 |\n"
        "| REQ-003 | Planned | 02 | C-01 | AC-02-002 |\n")
    (d / "README.md").write_text("# Docs\n\n## Phases\n\n- [01 — Thing](phase-01.md)\n"
                                 + ("- [02 — Thing](phase-02.md)\n" if readme_link else ""))
    (d / "phase-01.md").write_text(phase_doc("01", ["REQ-001"], units=1))
    (d / "phase-02.md").write_text(phase02 if phase02 is not None else phase_doc("02", ["REQ-002", "REQ-003"]))
    (root / "docs" / "tasks").mkdir()
    (root / "docs" / "tasks" / "phase-01.json").write_text(json.dumps({"approval_status": "APPROVED"}))
    return root


def check(root: Path, phase: str = "02", shared: str = "") -> tuple[int, dict]:
    env = {"ARCHON_SHARED": shared or str(root / "no-such-dir"), "PATH": "/usr/bin:/bin", "HOME": str(root)}
    r = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(root), "--phase", phase, "--json"],
                       capture_output=True, text=True, env=env)
    return r.returncode, json.loads(r.stdout)


@pytest.fixture
def project(tmp_path):
    return write_project(tmp_path / "proj")
