---
name: task-checks
description: Run only the current task's own checks (the commands in its sub-phase plan) and get a short pass/fail result, instead of running test suites, type checks or linters by hand. Use whenever a coding-loop task needs its checks run, after each edit, and before saying a task is done. It never runs what the coding loop's guard refuses (whole test suites, git changes, long waits), and it does not run a check again while nothing has changed.
---

`python3 ${CLAUDE_SKILL_DIR}/scripts/task_checks.py --task <task id> [--tail 30] [--timeout 900] [--force]`

- **Task id:** the task (`15.3`) or its sub-phase (`15.03`). The commands come from `docs/subtask/*/*.json`, or from `--plan <file inside the repository>`.
- **How it runs:** each command runs whole in one shell from the repository root, so `cd`, loops and quoting work as written. An `&&` chain stops at its first failure.
- **Result per command:**
  - `PASS` shows the last 3 lines;
  - `FAIL` shows the last `--tail` lines;
  - a timeout stops the command and all its child processes, and shows what they had printed.
  The last line says whether the task passed and how many commands ran.
- **Exit codes:**
  - 0: passed;
  - 1: failed;
  - 2: the task, its commands or the plan were not found;
  - 3: **nothing ran**, because every command was skipped. That is not a pass: run the tests you changed by file or test id.
- **SKIPPED:** a command, or one `&&` part of it, that is refused is not run. The reason is shown. Refused means:
  - anything the coding loop's `bash_guard` refuses for a coder: git changes, the loop's slow and whole-suite commands, long sleeps, shell writes outside your permitted files, project rules;
  - a test run that names no test file, or names a directory, a glob, a variable or more than 5 files. This holds behind `bash -c`, `timeout`, `nice`, `env`, `uv run`, `uvx` and subshells.

  To check one test, name it, for example `uv run pytest -q tests/test_x.py::test_y`. The controller runs the whole suite once per tree.
- **UNCHANGED:** the stored result of the same command when no file in the repository has changed since it ran. Ignored files count. Dependency folders (`node_modules`, `.venv`) count through installs and removals; an in-place edit inside them does not. Edit something, or pass `--force`, to run it again. A timed-out run is never reused. Don't rerun to "make sure".
- **Output** stays at 110 lines or fewer.
