# archon-skills

Claude Code skills for running Archon workflows, one folder per skill (each holds its `SKILL.md`).

| Skill | What it does |
|---|---|
| `archon-cli` | Drive Archon through its CLI: run, manage and author workflows |
| `archon-liveview` | Build and fix live browser views of Archon workflow runs |
| `coding-loop` | Operate and troubleshoot the coding-loop workflow |
| `rasrs` | Operate the rasrs project-memory server and its Archon wiring |
| `decision-record` | Create or check numbered decision records |
| `fingerprint-registry` | Check or update a registry of file fingerprints (sha256) |
| `phase-evidence-report` | Write or check a phase's evidence report |
| `requirement-traceability` | Map a phase's requirements to the tests that cover them |
| `schema-migration` | Create the next numbered migration or check numbering |
| `task-checks` | Run only the current task's checks; short result; no whole-suite runs, no repeat on an unchanged tree |
| `show-code` | Print one function, class or doc section by name, with line numbers |
| `plan-query` | Look up a task, rule, clarification, decision or contract by id |
| `phase-creator` | Write a new phase document for a named project and register it so compile-phase-tasks can start on it |
| `run-inspect` | Summarise a project's workflow state and run folders, read-only |

Install one skill: `cp -R <skill> ~/.claude/skills/`.

Tests (for the ten skills with scripts): `uv run --with pytest pytest -q -p no:cacheprovider tests/<skill>` (add `--with jsonschema` for `phase-creator`, so its language check is tested too)
