---
name: run-inspect
description: Summarise an Archon project's workflow state and run folders in one short, read-only report — state, current task and attempt, open clarification, last failures and transitions, open findings, full-suite runs, approval and pull request, and the newest runs — or one run folder's files, pending interview question and report. Use when answering or reviewing a paused run, or asked where a run stands, instead of listing and printing files under ~/.archon/workspaces by hand.
---

- **The newest phase:** `python3 ${CLAUDE_SKILL_DIR}/scripts/run_inspect.py [--repo .] [--workflow coding-loop] [--phase NN]`
- **One run folder:** `python3 ${CLAUDE_SKILL_DIR}/scripts/run_inspect.py --run <run id or its first characters>`

Details:
- **Where it looks:** the project's workspace under `$ARCHON_HOME/workspaces` (default `~/.archon`):
  - `_folder/<repo folder name>` for a folder project;
  - `<owner>/<repo folder name>` for a git one; the `origin` remote's owner decides between several.
- **Other workflows' state** (`--workflow compile-phase-tasks`, `decompose-phase-subtasks`, …) shows their short fields.
- **It never writes,** and output stays under 110 lines.
- **Exit codes:** 0 when found, 2 when no workspace, state or run matches. The message lists what does exist.
- **For live status, gates and approving:** use `archon workflow get <run id> --json` (see the archon-cli skill). This report reads the files the workflow left.
