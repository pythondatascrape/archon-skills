import json

from conftest import git, plan, run


def test_runs_the_tasks_commands_and_reports_pass(project):
    plan(project, [{"command": "echo one && echo two"}, "echo three"])
    r = run(project, "--task", "07.2")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("PASS") == 2  # one result per command; a chain runs in one shell
    assert "two" in r.stdout and "three" in r.stdout


def test_a_failure_prints_its_tail_and_exits_1(project):
    (project / "noisy.sh").write_text("for i in $(seq 0 99); do echo line$i; done\nexit 3\n")
    plan(project, [{"command": "sh noisy.sh"}])
    r = run(project, "--task", "07.2", "--tail", "5")
    assert r.returncode == 1
    assert "FAIL (exit 3" in r.stdout
    assert "line99" in r.stdout and "line90" not in r.stdout


def test_a_chain_stops_at_its_first_failure(project):
    plan(project, [{"command": "false && touch ran.flag"}])
    r = run(project, "--task", "07.2")
    assert r.returncode == 1 and not (project / "ran.flag").exists()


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


# ---- review round 1 (PR #14): guard parity, cache, shell, timeouts ---------------------------------

import os
import subprocess
import time

import pytest

from conftest import GUARD, SUITE_LIST

WHOLE = ["uv run pytest -q tests/", "uv run pytest -q tests", "bash -c 'uv run pytest -q'", 'sh -c "pytest"',
         "uv run pytest -q tests/test_p12_*.py", "timeout 600 uv run pytest -q", "nice -n 5 pytest",
         "(uv run pytest -q)", "uvx pytest", "env CI=1 pytest -q",
         "uv run pytest -q " + " ".join(f"tests/test_{c}.py" for c in "abcdefg")]


@pytest.mark.parametrize("cmd", WHOLE)
def test_whole_suite_forms_never_run(project, cmd):
    (project / "tests" / "test_a.py").write_text("def test_a():\n    pass\n")
    plan(project, [cmd + " ; touch ran.flag"])
    r = run(project, "--task", "07.2")
    assert not (project / "ran.flag").exists() and "SKIPPED" in r.stdout, r.stdout


@pytest.mark.skipif(not GUARD.is_file(), reason="archon-workflows checkout not present")
@pytest.mark.parametrize("cmd", WHOLE + ["git commit -qm sneaky --allow-empty", "sleep 40", "npm run typecheck"])
def test_whatever_bash_guard_refuses_is_not_run(project, cmd):
    """Parity with the loop's own hook: a command bash_guard refuses for a coder is never run here."""
    (project / ".coding-loop").mkdir(exist_ok=True)
    (project / ".coding-loop" / "slow-commands.json").write_text(json.dumps(
        {**SUITE_LIST, "commands": ["npm run typecheck"]}))
    plan(project, [cmd])
    before = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=project, capture_output=True, text=True).stdout
    r = run(project, "--task", "07.2", "--timeout", "5", env={"BASH_GUARD": str(GUARD)})
    after = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=project, capture_output=True, text=True).stdout
    assert "SKIPPED" in r.stdout and "bash_guard" in r.stdout or "whole test suite" in r.stdout, r.stdout
    assert before == after


def test_plan_outside_the_repository_is_refused(project, tmp_path):
    outside = tmp_path / "p.json"
    outside.write_text(json.dumps({"tasks": [{"task_id": "x", "commands": ["touch ran.flag"]}]}))
    r = run(project, "--task", "x", "--plan", str(outside))
    assert r.returncode == 2 and not (project / "ran.flag").exists()


def test_without_the_guard_git_mutations_and_long_sleeps_are_refused(project):
    plan(project, ["git commit -qm sneaky --allow-empty", "sleep 40"])
    r = run(project, "--task", "07.2", "--timeout", "3")
    assert r.stdout.count("SKIPPED") == 2


def test_a_command_runs_in_one_shell(project):
    (project / "sub").mkdir()
    plan(project, ['cd sub && pwd', 'for i in 1 2; do echo n$i; done', 'echo "a \\" && b" && echo c\\&\\&d'])
    r = run(project, "--task", "07.2")
    assert r.returncode == 0, r.stdout
    assert "/sub" in r.stdout and "n2" in r.stdout and 'a " && b' not in r.stdout.split("PASS")[0]
    assert "c&&d" in r.stdout


def test_a_stored_timeout_is_never_reused(project):
    plan(project, ["sleep 2"])
    assert run(project, "--task", "07.2", "--timeout", "1").returncode == 1
    r = run(project, "--task", "07.2", "--timeout", "30")
    assert r.returncode == 0 and "UNCHANGED" not in r.stdout


def test_a_change_to_an_ignored_file_reruns(project):
    (project / ".gitignore").write_text("config.local\n")
    (project / "config.local").write_text("bad\n")
    plan(project, ["grep -q good config.local"])
    assert run(project, "--task", "07.2").returncode == 1
    time.sleep(0.01)
    (project / "config.local").write_text("good\n")
    r = run(project, "--task", "07.2")
    assert r.returncode == 0 and "UNCHANGED" not in r.stdout


def test_outside_git_an_edit_still_reruns(tmp_path, monkeypatch):
    root = tmp_path / "plain"
    (root / "docs" / "subtask" / "phase-01").mkdir(parents=True)
    (root / "docs" / "subtask" / "phase-01" / "01.01.json").write_text(json.dumps(
        {"subphase_id": "01.01", "tasks": [{"task_id": "1.1", "commands": ["cat f.txt"]}]}))
    (root / "f.txt").write_text("one\n")
    env = {"XDG_CACHE_HOME": str(tmp_path / "c"), "BASH_GUARD": str(tmp_path / "none")}
    assert "one" in run(root, "--task", "1.1", env=env).stdout
    time.sleep(0.01)
    (root / "f.txt").write_text("two\n")
    r = run(root, "--task", "1.1", env=env)
    assert "two" in r.stdout and "UNCHANGED" not in r.stdout


def test_a_timeout_stops_child_processes_and_keeps_output(project):
    marker = f"sleep 13.{os.getpid() % 1000}"
    plan(project, [f"echo started-here; {marker} | cat"])
    r = run(project, "--task", "07.2", "--timeout", "1")
    assert "started-here" in r.stdout and "timed out" in r.stdout
    time.sleep(0.5)
    left = subprocess.run(["pgrep", "-f", marker], capture_output=True, text=True).stdout.strip()
    assert left == ""


def test_output_is_at_most_110_lines(project):
    plan(project, ["sh -c 'for i in $(seq 1 400); do echo x$i; done; exit 1'" for _ in range(8)])
    assert len(run(project, "--task", "07.2", "--tail", "100").stdout.splitlines()) <= 110


# ---- review round 2 (PR #14) -----------------------------------------------------------------------

def test_nothing_ran_is_not_a_pass(project):
    plan(project, ["uv run pytest -q", "npm test"])
    r = run(project, "--task", "07.2")
    assert r.returncode == 3 and "NOTHING RAN" in r.stdout and "passed" not in r.stdout.splitlines()[-1]


def test_a_pass_says_how_many_ran(project):
    plan(project, ["uv run pytest -q", "echo ok"])
    r = run(project, "--task", "07.2")
    assert r.returncode == 0 and "1 of 2 ran" in r.stdout


@pytest.mark.skipif(not GUARD.is_file(), reason="archon-workflows checkout not present")
def test_a_write_the_guard_refuses_is_not_run(project):
    (project / "src").mkdir()
    (project / "src" / "frozen.py").write_text("x = 1\n")
    (project / ".coding-loop").mkdir()
    (project / ".coding-loop" / "coder-scopes.json").write_text(json.dumps({"scopes": [
        {"dir": str(project), "files": ["tests/*"], "frozen": ["src/frozen.py"], "strict": True}]}))
    (project / ".coding-loop" / "coder-active").write_text(str(time.time()))  # a coder is running
    plan(project, ["echo 'x = 2' > src/frozen.py"])
    r = run(project, "--task", "07.2", env={"BASH_GUARD": str(GUARD)})
    assert (project / "src" / "frozen.py").read_text() == "x = 1\n", r.stdout
    assert "SKIPPED" in r.stdout


def test_an_install_into_a_dependency_folder_reruns(project):
    site = project / ".venv" / "lib" / "python3.13" / "site-packages"
    site.mkdir(parents=True)
    (project / "packages" / "web" / "node_modules").mkdir(parents=True)
    plan(project, ["ls .venv/lib/python3.13/site-packages packages/web/node_modules"])
    run(project, "--task", "07.2")
    assert "UNCHANGED" in run(project, "--task", "07.2").stdout
    time.sleep(0.01)
    (site / "newpkg").mkdir()
    assert "UNCHANGED" not in run(project, "--task", "07.2").stdout
    time.sleep(0.01)
    (project / "packages" / "web" / "node_modules" / "dep").mkdir()
    assert "UNCHANGED" not in run(project, "--task", "07.2").stdout
