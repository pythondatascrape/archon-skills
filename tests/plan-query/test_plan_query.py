from conftest import run


def test_task_summary(project):
    r = run(project, "15.3")
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "Implement the Server page restore" in out and "15.2" in out and "CW-118" in out
    assert "15.3-R1" in out and "Rule number 5" in out
    assert "tests/test_restore.py::test_restore_works" in out
    assert "uv run pytest -q tests/test_restore.py" in out
    assert "and 20 more" in out  # 40 files, 20 shown


def test_subphase_id_and_file_list_in_full(project):
    r = run(project, "15.03", "--full")
    assert "src/pkg/file39.py" in r.stdout


def test_rule_by_id(project):
    r = run(project, "15.3-R4")
    assert "Rule number 4" in r.stdout and "Quote 4" in r.stdout and "Rule number 5" not in r.stdout
    assert "15.3" in r.stdout and "src/pkg/restore.py" in r.stdout


def test_clarification_shows_question_and_whole_answer(project):
    r = run(project, "CLAR-15-027")
    assert "May older tests change?" in r.stdout and r.stdout.count("Long detail.") == 30


def test_clarification_id_is_case_insensitive(project):
    assert "May older tests change?" in run(project, "clar-15-027").stdout


def test_decision_record_file(project):
    r = run(project, "D-25")
    assert "Restore choices" in r.stdout and "Keep skills on" in r.stdout
    assert "phase-15.md" in r.stdout  # its mentions in the docs are listed too


def test_contract_section_from_markdown(project):
    r = run(project, "C-02")
    assert "Auth line one." in r.stdout and "Auth line two." in r.stdout
    assert "Storage text." not in r.stdout and "Identity text." not in r.stdout


def test_requirement_lists_its_tasks_and_mentions(project):
    r = run(project, "CW-118")
    assert "15.3" in r.stdout and "Restore works" in r.stdout


def test_unknown_id_exits_1(project):
    r = run(project, "ZZ-404")
    assert r.returncode == 1 and "ZZ-404" in r.stdout


def test_output_is_capped(project):
    import json
    big = {"subphase_id": "15.09", "tasks": [{"task_id": "15.9", "task_name": "Big", "rules": [
        {"id": f"15.9-R{i}", "value": "v" * 50} for i in range(500)]}]}
    (project / "docs" / "subtask" / "phase-15" / "15.09.json").write_text(json.dumps(big))
    assert len(run(project, "15.9").stdout.splitlines()) <= 125
