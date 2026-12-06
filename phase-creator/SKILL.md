---
name: phase-creator
description: "Write a new phase document (docs/phase_docs/phase-NN.md) for a named project and register it in the project's PRD, master implementation map, README and planning audit, so compile-phase-tasks (or plan-phase) can start on it. Use when the user says 'write a phase', 'add a phase', 'new phase doc', 'create phase NN for <repo>', or asks to plan new work as a phase of a project that has docs/phase_docs. NOT for: compiling a phase into tasks (compile-phase-tasks / plan-phase workflows), running or fixing the coding loop (coding-loop skill), or a project with no docs/phase_docs yet (coding-project-intake workflow)."
---

# phase-creator

Works on any project that keeps its plan in `docs/PRD.md` and `docs/phase_docs/`. The project decides the format; this skill copies it. `reference.md` (next to this file) holds the document anatomy, the compile-readiness rules and the list of places a phase is registered. Read it before step 4.

## 0. Know the repository

The user must name the project. If they did not give a path (or a name that maps to exactly one `~/dev/<name>` with `docs/phase_docs/`), ask. Do not assume the current directory. Call it `REPO` below; every path is relative to it.

Refuse and say why when `REPO/docs/phase_docs/00-master-implementation-map.md` is missing: that project needs `coding-project-intake` first.

The `update-add-phase` Archon workflow does the same job with code-applied edits and approval gates (`archon workflow run update-add-phase "add a phase for <what>"` from `REPO`). Mention it once if the user wants the workflow route; otherwise continue here.

## 1. Read the project (before asking anything)

1. `docs/phase_docs/README.md`: the phase list and the execution-order text.
2. `docs/phase_docs/00-master-implementation-map.md`: the phase sequence table, the requirement inventory, the decision register (its column headers), the dependency graph, the execution rules (allowed validation commands, test naming, language).
3. `docs/PRD.md`: the functional scope list and the requirements register (ID prefix, the highest ID, the column layout).
4. `docs/phase_docs/contracts.md` (contract IDs and versions), `planning-audit.md`, and `routes.md` or other catalogs if present.
5. **The mirror:** the phase document of the same kind with the highest number, not marked superseded (the checker picks the same one; `update-add-phase` instead picks the one most recently changed in git, which can differ). Read it in full. The new document copies its shape exactly. Kinds: a title that starts "Hotfix" (`# Phase 35 — Hotfix: …`) is a hotfix; anything else is a regular phase. A regular phase never mirrors a hotfix.
6. `SECURITY_MODEL.md` files, if any, and `.archon/compile-phase-tasks.json`. Follow what it sets: `language`, `command_patterns` (allowed commands), `criterion_tests` (each AC needs a test of that name, for example `AC-{phase}-{n}` → `TestAC{phase}{n}`), `evidence_commands` (where evidence goes), `contract_globs` / `compatibility_file` / `companion_files` (files a contract change must also touch).
7. `docs/tasks/phase-*.json` statuses: compile refuses a phase until every earlier phase in the map's order is `APPROVED`.

## 2. Settle the phase with the user

Ask only what the documents do not answer. Use AskUserQuestion, 1 to 3 questions per round, each with a recommended answer drawn from the docs (first option, marked Recommended). Topics:

- **Placement:** the number (default: the highest regular phase + 1; hotfix numbers like 35 do not count) and where it runs in the execution order.
- **Dependencies:** which phases and decisions must be done first.
- **Goal, scope, out of scope.**
- **Requirements:** which are new (they get the next register IDs) and which existing IDs the phase only qualifies.
- **Decisions:** each owner choice the phase needs; whether it goes in the decision register and whether it is already approved (with date).
- **Contracts:** which contracts change, and the version bump.

Never fill a gap with your own assumption. If the user accepts a recommendation, that is an answer.

## 3. Read the code the phase touches

Find the real files, functions, schemas, commands and test helpers the phase changes or builds on. Every existing path, identifier and number the document names must be exact: compile-phase-tasks quotes the document word for word into task rules, and the files a task cites must exist.

## 4. Write `docs/phase_docs/phase-NN.md`

Follow `reference.md` § "The document". Copy the mirror's title line, navigation line, section numbers and titles, work-unit heading form, Traceability lines, acceptance-criteria form and closing criterion. New content only; never copy the mirror's facts.

## 5. Register the phase

Follow `reference.md` § "Where a phase is registered". Each table gets a row in the style of its last row. Each prose list or count gets the same edit the previous phase got. Touch only what the phase needs.

## 6. Check

```
uv run -q --with jsonschema python ${CLAUDE_SKILL_DIR}/scripts/check_phase.py --repo REPO --phase NN
```

It uses compile-phase-tasks' own parser (`~/.archon/workflows/tasks/.shared/phase_contract.py`) when present. Without `uv`, run it with `python3`; it then skips the language and config check.

Use a whole-number phase id (`24`, not `23.5`): compile's map-decision check fails on dotted ids.

- **ERROR** lines (exit 1): compile would refuse or stop, a register contradicts the document, or the work-unit, AC or title numbering is broken. Fix every one, then run it again.
- **WARNING** lines: read each one. Fix it, or tell the user why it stays. Examples: a path that a work unit creates is fine; an earlier phase (in the map's order) that is not APPROVED blocks compile until it is, even a superseded one.
- **INFO** lines: the decisions the compile interview will ask about, the test-naming and evidence rules from the project config, and the mirrored phase.

Then search all five authority files for stale totals and ranges ("215 requirements", "24 phase documents", "Phases 01–23") and for broken links you added, and fix them.

## 7. Report

Tell the user:

- the files you wrote and changed;
- the checker's result, with any warning left and why;
- the decisions the compile interview will ask about (the checker's "decisions due" line);
- the next command, from `REPO`: `archon workflow run plan-phase --input phase=NN "Plan phase NN"` (or `compile-phase-tasks` with the same input).

Do not commit or push unless the user asks. Tell them the doc changes must be committed before `plan-phase`. Its own commit step refuses to run while other changes are staged, and the coding loop starts from a clean tree.
