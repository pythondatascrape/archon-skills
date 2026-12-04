---
name: plan-query
description: Look up one item of a phase plan by its id and print it briefly — a task (15.3), a sub-phase (15.03), a rule (15.3-R4), a clarification answer (CLAR-15-027), a decision record (D-25), or a contract, requirement or finding id (C-02, CW-118, AC-15-006, M-27) — instead of writing a python, jq or git-show script to read docs/tasks, docs/subtask or the phase documents. Use in coding, review, interview and pause-answering sessions.
---

`python3 ${CLAUDE_SKILL_DIR}/scripts/plan_query.py <id> [--repo .] [--full]`

| Id | Prints |
|---|---|
| `15.3`, `15.03` | the task: name, type, status, depends on, requirements, files, tests, commands, and each rule on one line |
| `15.3-R4` | the rule: subject, property, value, source, quote, and the tests that cover it |
| `CLAR-15-027` | the clarification's question and its whole answer (any letter case) |
| `D-25` | the decision record file (`**/decisions/D-25.json`), then the doc lines that mention it |
| anything else | the Markdown section whose heading names it, the tasks that list it as a requirement, and the doc lines that mention it |

- **Sources:** `docs/subtask/*/*.json`, `docs/fixes/*/subtask/*.json`, `docs/tasks/*.json` and `docs/**/*.md`.
- **Short form:** lists show the first 20 items and long lines are cut. `--full` shows whole lists and lines. Output never goes over 110 lines, even with `--full`.
- **Exit codes:** 0 when found, 1 when not found.
