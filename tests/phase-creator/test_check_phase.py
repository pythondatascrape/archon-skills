import os
from pathlib import Path

import pytest
from conftest import check, phase_doc, write_project

LIVE = Path(os.path.expanduser("~/.archon/workflows/tasks/.shared"))


def test_a_registered_phase_is_ready(project):
    code, r = check(project)
    assert code == 0, r
    assert r["errors"] == []
    assert any("D-01" in i for i in r["info"]), "the decision due at phase 02 is reported"


@pytest.mark.skipif(not (LIVE / "phase_contract.py").is_file(), reason="compile-phase-tasks not installed")
def test_live_parser_agrees_with_the_built_in_copy(project):
    code, r = check(project, shared=str(LIVE))
    assert code == 0 and r["errors"] == []
    assert any(str(LIVE) in i for i in r["info"])


@pytest.mark.skipif(not (LIVE / "phase_contract.py").is_file(), reason="compile-phase-tasks not installed")
def test_built_in_copies_match_the_live_module(project):
    """Catches drift: when compile-phase-tasks changes a rule, the fallback copies must follow."""
    import importlib.util
    import sys
    sys.path.insert(0, str(LIVE))
    try:
        pc = __import__("phase_contract")
    finally:
        sys.path.remove(str(LIVE))
    spec = importlib.util.spec_from_file_location("check_phase", Path(__file__).resolve().parents[2]
                                                  / "phase-creator/scripts/check_phase.py")
    cp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cp)
    assert cp.AUTHORITY_FILES == pc.AUTHORITY_FILES
    for name in ("LIST_ID_RE", "HEADING_ID_RE", "ABS_PATH_RE", "PHASE_ID_RE", "DECISION_ID_RE",
                 "DECISION_RANGE_RE", "DECISION_FILE_RE"):
        assert getattr(cp, name).pattern == getattr(pc, name).pattern, name
    assert cp._map_decisions(project) == pc.map_decisions(project)
    text = (project / "docs/phase_docs/phase-02.md").read_text()
    assert cp._phase_requirement_ids(text) == pc.phase_requirement_ids(text)
    staged = {"D-01": {"phase": "Phase 2 entry"}, "D-02": {"phase": "02"}, "D-03": {"phase": "Phase 12"}}
    assert cp._decisions_due(staged, "02") == pc.decisions_due(staged, "02") == ["D-01", "D-02"]


def test_missing_authority_file_blocks(project):
    (project / "docs/phase_docs/contracts.md").unlink()
    code, r = check(project)
    assert code == 1 and any("contracts.md" in e and "B001" in e for e in r["errors"])


def test_phase_linked_only_outside_the_sequence_table_blocks(tmp_path):
    root = write_project(tmp_path / "p")
    m = root / "docs/phase_docs/00-master-implementation-map.md"
    m.write_text(m.read_text().replace("| [02](phase-02.md) | Thing 02 | 01 | AC-02-001–002 |\n", ""))
    code, r = check(root)
    assert code == 1 and any("no phase sequence row" in e for e in r["errors"])


def test_readme_must_link_the_phase(tmp_path):
    code, r = check(write_project(tmp_path / "p", readme_link=False))
    assert code == 1 and any("README.md does not link" in e for e in r["errors"])


def test_requirement_missing_from_register_blocks(tmp_path):
    root = write_project(tmp_path / "p", phase02=phase_doc("02", ["REQ-002", "REQ-003", "REQ-009"]))
    code, r = check(root)
    assert code == 1 and any(e.startswith("REQ-009 is not in docs/PRD.md") for e in r["errors"])


def test_register_assigns_a_requirement_the_doc_omits(tmp_path):
    root = write_project(tmp_path / "p", phase02=phase_doc("02", ["REQ-002"]))
    code, r = check(root)
    assert code == 1 and any("assigns REQ-003 to phase 02" in e for e in r["errors"])


def test_decision_row_with_a_pipe_in_a_cell_blocks(tmp_path):
    root = write_project(tmp_path / "p")
    m = root / "docs/phase_docs/00-master-implementation-map.md"
    m.write_text(m.read_text() + "| D-02 | Pipes | use `a | b` | Phase 02 entry |\n")
    code, r = check(root)
    assert code == 1 and any("D-02 has 5 cells" in e for e in r["errors"])


def test_absolute_path_blocks(tmp_path):
    root = write_project(tmp_path / "p", phase02=phase_doc("02", ["REQ-002", "REQ-003"],
                                                           extra="See /Users/someone/file.md\n"))
    code, r = check(root)
    assert code == 1 and any("absolute path" in e for e in r["errors"])


def test_work_units_must_be_numbered_in_order(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"], units=3).replace("### 02.2 — Unit 2", "### 02.5 — Unit 2")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    assert code == 1 and any("not numbered 02.1 to 02.3" in e for e in r["errors"])


def test_work_unit_from_another_phase_blocks(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"]).replace("### 02.2 — Unit 2", "### 01.2 — Unit 2")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    assert code == 1 and any("name another phase: 01.2" in e for e in r["errors"])


def test_acceptance_criteria_gap_blocks(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"]).replace("- **AC-02-002:**", "- **AC-02-004:**")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    assert code == 1 and any("not numbered 001 to 002" in e for e in r["errors"])


def test_an_id_defined_twice_is_a_warning(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"]) + "\n- **REQ-002:** again\n"
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    assert code == 0 and any("more than one list item: REQ-002" in w for w in r["warnings"])


def test_approval_follows_the_map_order_not_the_numbers(tmp_path):
    """The map runs 03 before 02: phase 03 needs only 01; phase 02 needs 03 too."""
    root = write_project(tmp_path / "p")
    (root / "docs/phase_docs/phase-03.md").write_text(phase_doc("03", ["REQ-002"]).replace("REQ-002", "REQ-004"))
    m = root / "docs/phase_docs/00-master-implementation-map.md"
    m.write_text(m.read_text().replace("| [02](phase-02.md) | Thing 02 |",
                                       "| [03](phase-03.md) | Thing 03 | 01 | AC-03-001 |\n| [02](phase-02.md) | Thing 02 |")
                 + "| REQ-004 | Text | [03](phase-03.md) | C-01 | AC-03-001 |\n")
    (root / "docs/phase_docs/README.md").write_text((root / "docs/phase_docs/README.md").read_text()
                                                   + "- [03 — Thing](phase-03.md)\n")
    code, r = check(root, phase="03")
    assert code == 0 and not any("APPROVED" in w for w in r["warnings"]), r
    code, r = check(root, phase="02")
    assert any("03 (MISSING)" in w for w in r["warnings"]), r


def test_a_regular_phase_does_not_mirror_a_hotfix(tmp_path):
    root = write_project(tmp_path / "p")
    hot = phase_doc("09", ["REQ-001"]).replace("# Phase 09 — Thing 09", "# Phase 09 — Hotfix: things")
    (root / "docs/phase_docs/phase-09.md").write_text(hot.replace("## 5. Out of Scope", "## 5. Findings"))
    code, r = check(root)
    assert any("mirrored phase: phase-01.md (phase)" in i for i in r["info"]), r
    assert not any("differ from" in w for w in r["warnings"])


def test_decisions_due_use_compile_rule_for_short_phase_numbers(tmp_path):
    root = write_project(tmp_path / "p")
    m = root / "docs/phase_docs/00-master-implementation-map.md"
    m.write_text(m.read_text() + "| D-02 | Cache | Redis | Phase 2 entry |\n| D-03 | Other | x | Phase 12 |\n")
    code, r = check(root)
    due = [i for i in r["info"] if i.startswith("decisions due")]
    assert due and "D-01, D-02" in due[0] and "D-03" not in due[0]


def test_unknown_decision_is_warned_but_decision_files_are_not(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"], extra="See D-07 and `contracts/decisions/D-08.json`.\n")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    w = [x for x in r["warnings"] if "decision register does not hold" in x]
    assert w and "D-07" in w[0] and "D-08" not in w[0]


def test_planning_audit_row_missing_is_a_warning(tmp_path):
    root = write_project(tmp_path / "p")
    a = root / "docs/phase_docs/planning-audit.md"
    a.write_text(a.read_text().replace("| REQ-003 | Planned | 02 | C-01 | AC-02-002 |\n", ""))
    code, r = check(root)
    assert code == 0 and any("REQ-003 has no row" in w for w in r["warnings"])


def test_paths_and_ids_inside_code_fences_are_ignored(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"], extra="```\n- **REQ-002:** sample\nsee `src/nope.py` D-09\n```\n")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    assert code == 0
    assert not any("src/nope.py" in w or "D-09" in w or "more than one" in w for w in r["warnings"]), r


def test_unapproved_earlier_phase_is_a_warning(project):
    (project / "docs/tasks/phase-01.json").write_text('{"approval_status": "PENDING_USER_APPROVAL"}')
    code, r = check(project)
    assert code == 0 and any("01 (PENDING_USER_APPROVAL)" in w for w in r["warnings"])


def test_missing_paths_are_warned_but_names_are_not(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"], extra="Uses `src/new_mod.py` and `runner/1`.\n")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    paths = [w for w in r["warnings"] if w.startswith("paths named")]
    assert code == 0 and paths and "src/new_mod.py" in paths[0] and "runner/1" not in paths[0]


def test_section_layout_is_compared_with_the_newest_other_phase(tmp_path):
    doc = phase_doc("02", ["REQ-002", "REQ-003"]).replace("## 5. Out of Scope", "## 5. Not Doing")
    code, r = check(write_project(tmp_path / "p", phase02=doc))
    assert code == 0 and any("differ from phase-01.md" in w and "Not Doing" in w for w in r["warnings"])


def test_bad_phase_id_and_missing_file(project):
    assert check(project, phase="x1")[0] == 1
    code, r = check(project, phase="09")
    assert code == 1 and any("phase-09.md does not exist" in e for e in r["errors"])


def _map(root):
    return root / "docs/phase_docs/00-master-implementation-map.md"


def test_order_line_that_leaves_out_a_new_last_phase_is_warned(tmp_path):
    root = write_project(tmp_path / "p")
    _map(root).write_text(_map(root).read_text() + "\nExecute **00 → 01 → 01 → 01**.\n")
    code, r = check(root)
    assert any("no order line names 02" in w for w in r["warnings"]), r
    _map(root).write_text(_map(root).read_text().replace("**00 → 01 → 01 → 01**", "**00 → 01 → 01 → 02**"))
    assert not any("order line" in w for w in check(root)[1]["warnings"])


def test_a_bold_id_on_an_order_line_places_the_phase(tmp_path):
    root = write_project(tmp_path / "p")
    _map(root).write_text(_map(root).read_text() + "\nExecute **00 → 01 → 01 → 01**, then **02**.\n")
    assert not any("order line" in w for w in check(root)[1]["warnings"])


def test_order_text_adds_earlier_phases_the_table_lists_later(tmp_path):
    """The table lists 03 after 02, but the order text runs 03 first: 02 needs 03 approved."""
    root = write_project(tmp_path / "p")
    (root / "docs/phase_docs/phase-03.md").write_text(phase_doc("03", ["REQ-004"]))
    _map(root).write_text(_map(root).read_text() + "| [03](phase-03.md) | Thing 03 | 01 | AC-03-001 |\n"
                          "\nExecute **00 → 01 → 03 → 02**.\n")
    code, r = check(root)
    assert any("03 (MISSING)" in w for w in r["warnings"]), r


def test_requirement_owned_by_another_phase_is_warned_unless_qualified(tmp_path):
    root = write_project(tmp_path / "p", phase02=phase_doc("02", ["REQ-001", "REQ-002", "REQ-003"]))
    code, r = check(root)
    assert any("assigns REQ-001 to phase 01, not 02" in w for w in r["warnings"]), r
    doc = phase_doc("02", ["REQ-001", "REQ-002", "REQ-003"]).replace(
        "- **REQ-001:** Text of REQ-001;", "- **REQ-001:** Phase 02 qualifies this;")
    root2 = write_project(tmp_path / "q", phase02=doc)
    assert not any("assigns REQ-001" in w for w in check(root2)[1]["warnings"])


@pytest.mark.skipif(not (LIVE / "phase_contract.py").is_file(), reason="compile-phase-tasks not installed")
def test_language_check_uses_compile_rules(project):
    pytest.importorskip("jsonschema")
    code, r = check(project, shared=str(LIVE))
    assert any(i.startswith("language: python") for i in r["info"]), r
    (project / "go.mod").write_text("module x\n")
    code, r = check(project, shared=str(LIVE))
    assert code == 1 and any("language unknown" in e for e in r["errors"]), r


@pytest.mark.skipif(not Path("/usr/bin/python3").is_file(), reason="no system python")
def test_runs_on_the_system_python(project):
    """Other skills run with plain python3; macOS ships 3.9, so no newer syntax."""
    import subprocess
    script = Path(__file__).resolve().parents[2] / "phase-creator/scripts/check_phase.py"
    r = subprocess.run(["/usr/bin/python3", str(script), "--repo", str(project), "--phase", "02"],
                       capture_output=True, text=True, env={"ARCHON_SHARED": str(project / "none"), "PATH": "/usr/bin:/bin"})
    assert r.returncode == 0, r.stderr
