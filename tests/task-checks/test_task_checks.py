import json

from conftest import git, plan, run


def test_runs_the_tasks_commands_and_reports_pass(project):
    plan(project, [{"command": "echo one && echo two"}, "echo three"])
    r = run(project, "--task", "07.2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("PASS") == 3  # each part of a chain is reported
    assert "two" in r.stdout and "three" in r.stdout


def test_a_failure_prints_its_tail_and_exits_1(project):
    (project / "noisy.sh").write_text("for i in $(seq 0 99); do echo line$i; done\nexit 3\n")
    plan(project, [{"command": "sh noisy.sh"}])
    r = run(project, "--task", "07.2", "--tail", "5")
    assert r.returncode == 1
    assert "FAIL (exit 3" in r.stdout
    assert "line99" in r.stdout and "line90" not in r.stdout


def test_a_chain_stops_at_its_first_failure(project):
    plan(project, [{"command": "false && echo never"}])
    r = run(project, "--task", "07.2")
    assert r.returncode == 1 and "never" not in r.stdout


def test_the_subphase_id_finds_the_task_too(project):
    plan(project, ["echo ok"])
    assert run(project, "--task", "07.02").returncode == 0


def test_unknown_task_exits_2_and_names_the_ids(project):
    plan(project, ["echo ok"])
    r = run(project, "--task", "09.9")
    assert r.returncode == 2 and "07.2" in r.stdout + r.stderr


def test_an_unnamed_pytest_run_is_skipped_not_run(project):
    plan(project, ["uv run pytest -q && echo after", "python3 -m pytest tests/test_a.py -q"])
    r = run(project, "--task", "07.2")
    assert "SKIPPED" in r.stdout and "whole test suite" in r.stdout
    assert "after" in r.stdout  # the rest of the chain still runs
    assert "tests/test_a.py" in r.stdout  # the named run is attempted


def test_whole_suite_runners_of_other_languages_are_skipped(project):
    plan(project, ["npm test", "npx vitest run", "go test ./...", "npx vitest run test/a.test.ts --version"])
    r = run(project, "--task", "07.2")
    assert r.stdout.count("SKIPPED") == 3, r.stdout


def test_the_loops_slow_list_is_honoured(project):
    (project / ".coding-loop").mkdir()
    (project / ".coding-loop" / "slow-commands.json").write_text(json.dumps(
        {"commands": ["npm run typecheck"], "suite_commands": [], "suite_patterns": ["^make all$"]}))
    plan(project, ["npm run typecheck && echo typed", "make all", "echo fine"])
    r = run(project, "--task", "07.2")
    assert r.stdout.count("SKIPPED") == 2 and "controller" in r.stdout
    assert "typed" in r.stdout and "fine" in r.stdout


def test_an_unchanged_tree_reuses_the_last_result(project):
    plan(project, ["echo run-$RANDOM-$$"])
    first = run(project, "--task", "07.2")
    second = run(project, "--task", "07.2")
    assert "UNCHANGED" in second.stdout and "UNCHANGED" not in first.stdout
    assert second.returncode == first.returncode == 0


def test_an_edit_or_new_file_makes_it_run_again(project):
    plan(project, ["echo ok"])
    run(project, "--task", "07.2")
    (project / "tests" / "new.py").write_text("x = 1\n")
    assert "UNCHANGED" not in run(project, "--task", "07.2").stdout
    assert "UNCHANGED" in run(project, "--task", "07.2").stdout
    (project / "tests" / "new.py").write_text("x = 2\n")
    assert "UNCHANGED" not in run(project, "--task", "07.2").stdout


def test_force_reruns_and_a_cached_failure_still_fails(project):
    plan(project, ["exit 4"])
    assert run(project, "--task", "07.2").returncode == 1
    cached = run(project, "--task", "07.2")
    assert cached.returncode == 1 and "UNCHANGED" in cached.stdout
    assert "UNCHANGED" not in run(project, "--task", "07.2", "--force").stdout


def test_output_never_exceeds_the_line_cap(project):
    plan(project, [f"sh -c 'for i in $(seq 1 400); do echo x$i; done; exit 1'" for _ in range(8)])
    r = run(project, "--task", "07.2", "--tail", "100")
    assert len(r.stdout.splitlines()) <= 120


def test_a_timeout_is_a_failure(project):
    plan(project, ["sleep 5"])
    r = run(project, "--task", "07.2", "--timeout", "1")
    assert r.returncode == 1 and "timed out" in r.stdout


def test_explicit_plan_file(project):
    other = project / "elsewhere.json"
    other.write_text(json.dumps({"tasks": [{"task_id": "3.1", "commands": ["echo hi"]}]}))
    git(project, "add", "-A")
    assert run(project, "--task", "3.1", "--plan", "elsewhere.json").returncode == 0


def test_the_script_text_passes_the_coding_loops_guard():
    """bash_guard (archon-workflows coding-loop/hooks) refuses a Python script whose text holds a quoted
    pytest word and no quoted test file: coders could then not run this skill in a Python project."""
    import re
    from conftest import SKILL
    text = (SKILL / "scripts" / "task_checks.py").read_text()
    runs_pytest = re.compile(r"""pytest\.main\s*\(|['"]pytest['"]|['"]py\.test['"]""")
    names_file = re.compile(r"""['"][\w./-]+\.py(::[\w\[\].-]+)?['"]""")
    assert not (runs_pytest.search(text) and not names_file.search(text))
