---
name: task-checks
description: Run only the current task's own checks (the commands in its sub-phase plan) and get a short pass/fail result, instead of running test suites, type checks or linters by hand. Use whenever a coding-loop task needs its checks run, after each edit, and before saying a task is done. It never runs the whole test suite and does not run a check again while the files are unchanged.
---

`python3 ${CLAUDE_SKILL_DIR}/scripts/task_checks.py --task <task id> [--tail 30] [--timeout 900] [--force]`

- **Task id:** the task (`15.3`) or its sub-phase (`15.03`). The commands come from `docs/subtask/*/*.json`, or from `--plan <file>`.
- **Result per command part:**
  - `PASS` shows the last 3 lines;
  - `FAIL` shows the last `--tail` lines, and the rest of that `&&` chain does not run;
  - `SKIPPED` names why.
  The last line says whether the task passed. Exit 0 means passed, 1 failed, 2 means the task or its commands were not found.
- **SKIPPED: whole-suite parts.** A part listed in `.coding-loop/slow-commands.json` is not run, and neither is a test run that names no test file (`pytest`, `npm test`, `npx vitest run`, `go test ./...`). The coding loop's controller runs those once per tree. To check one test, run it by file or test id, for example `uv run pytest -q tests/test_x.py::test_y`.
- **UNCHANGED:** the stored result of the same command on the same files. Edit something, or pass `--force`, to run it again. Don't rerun to "make sure": an unchanged tree gives the same result.
- **Output** stays under 110 lines, so it can't flood your context.
