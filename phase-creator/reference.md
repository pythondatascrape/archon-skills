# phase-creator reference

## The document

File: `docs/phase_docs/phase-NN.md`. `NN` is a whole number, zero-padded like the other files (`07`, `23`). Dotted ids (`03.5`) are accepted by compile's file lookup but break its map-decision check, so do not use them. compile-phase-tasks finds the file only by this name.

Most projects use the 17 sections below (written by `coding-project-intake`). Some use other titles, for example "Ordered Work Units" or "Decisions and Compilation Readiness". **The mirror wins:** use its numbers, titles and order exactly. Do not add or drop sections.

| § | Usual title | What goes in it |
|---|---|---|
| title | `# Phase NN — <title>` | A plain title that says what the phase delivers. |
| nav | link line | Copy the mirror's navigation line and status text, for example `Status: planned, not executed.` |
| 1 | Objective | Why the phase exists and what is true today, with exact file and function references. End with one sentence on what the phase changes. |
| 2 | PRD Requirements Addressed | Only requirements this phase owns, plus existing ones it qualifies (say "qualifies" in that item). One list item per requirement: `- **REQ-NNN:** <register text>; <contract>; <AC id>.` (copy the mirror's form). The text matches the PRD register row word for word. |
| 3 | Entry Criteria | The phases that must be merged or closed first, and the decisions that must be approved (with dates). |
| 4 | Scope | One bullet per work unit, ending `(NN.k)`. |
| 5 | Out of Scope | What is left out and where it goes instead. Name follow-ups. |
| 6 | Technical Requirements | The work units (below). |
| 7 | Interfaces and Contracts | Each contract that changes (by id), the change, and the version bump. Say "No HTTP route, command or page changes" when that is true. |
| 8 | Data and State | Migrations (numbered, never edit a shipped one), what is stored and for how long, or "No database migration." |
| 9 | Error and Failure Handling | The mirror's table: Detection, Behavior, Retry, Source mutation, Observable result. |
| 10 | Security and Safety Constraints | Each rule the phase adds or relies on. Each rule has a negative test. Name `SECURITY_MODEL.md` when its invariants change. |
| 11 | Testing Requirements | The mirror's subsections (for example Unit, Contract, Integration, Acceptance, Negative, Failure-Path, Regression). Browser tests: see the rules below. |
| 12 | Acceptance Criteria | `- **AC-NN-001:** …` list items, numbered 001 upward without gaps, one per requirement in §2, then the mirror's closing criterion (for example "All §6 checks and owner requirement evidence are recorded; …"). |
| 13 | Completion Gate | Where and how the evidence is recorded (as the mirror and `evidence_commands` say: for example `docs/evidence/phase-NN.md` or `testdata/results/phase-NN.json`), and on which machines. |
| 14 | Deliverables | One bullet per delivered thing. |
| 15 | Dependencies for Future Phases | What later phases or other repositories build on. |
| 16 | Risks and Design Considerations | `- **<risk>.** <what limits it>` |
| 17 | Open Questions | "None. D-NN records the owner's direction (approved YYYY-MM-DD)." or the open questions. An open question here is asked again in the compile interview. |

### A work unit

```
### NN.k — <title>

**Traceability:** REQ-NNN[, REQ-…]; D-NN; owner criteria in §12.

**Requirement:** <one sentence: what is true when the unit is done>

**Rationale:** <why; the problem today>

**Inputs:** <existing files, functions, schemas and contracts, in backticks, exact>

**Outputs:** <what the unit adds or changes; end with "tests">

**Behavior and constraints:**
- <one testable rule per bullet, with exact names, limits, codes and paths>

**Failure behavior:** <what happens on each failure, with the error code>

**Verification:**
- '<test name in the project's form: a plain sentence in podtrak, `TestAC{phase}{n}` where `criterion_tests` says so>'.
- … Preserve expected/actual results and test configuration in the phase evidence report.
```

Copy the mirror's labels if they differ. Number units `NN.1`, `NN.2`, … in order, with an em dash (`—`) after the number.

## Rules that compile-phase-tasks checks

compile-phase-tasks reads the document by code and refuses or stops on these. `check_phase.py` checks the ones marked ✓.

1. ✓ The five authority files exist: `docs/PRD.md`, and in `docs/phase_docs/`: `00-master-implementation-map.md`, `contracts.md`, `planning-audit.md` and `README.md`.
2. ✓ The master map's phase sequence table has a row whose first cell is `[NN](phase-NN.md)`. Compile's discover step works out the order from the whole map, mainly its order text ("Execute 00 → 01 → …"), so every order line in the map and README must include the new phase where it runs. If the table and the order text disagree, discover may stop as ambiguous (B004). Compile's discover step finds the phase there and quotes the map word for word.
3. ✓ Every phase before this one in the map's order has an `APPROVED` `docs/tasks/phase-XX.json`. Otherwise compile stops with B004. A superseded phase still counts if it comes earlier in the order. Say so to the user.
4. ✓ The decision register reads cleanly. The header row starts with `ID` and one column header contains "recommendation". Every `D-NN` row has as many cells as the header. **Never put `|` inside a cell**, not even in code.
5. ✓ (duplicates as a warning) Requirement IDs are what compile counts. Every ID that opens a list item anywhere in the document (`- **REQ-211:**`, `- **AC-23-001:**`, `- CW-131 —`, even `- C-09 …`) and each `### NN.k — ` heading needs a coverage row in the task file. So open list items with an ID only when you mean it as a requirement; otherwise put the ID mid-sentence.
6. ✓ No absolute paths (`/Users/`, `/home/`, `/tmp/`, `C:\`). Use repository-relative paths only. Do not quote files outside the repository.
7. Every rule a task takes from the document is quoted word for word, and every name, path and number in it must appear in a cited source. So write each limit, code, path and name **literally** in the document ("at most 64 KB", `NOT_ALLOWED`, `packages/server/src/ext-host/contracts.ts`). Do not write "the usual limit" or "as before" unless the earlier source is named.
8. ✓ (as a warning) The source files a task cites must exist, and tasks cite the paths the document names. A named path that does not exist yet must be something a work unit creates (listed in its Outputs).
9. ✓ (with `jsonschema` installed) The project's language is known and the config file is valid. The language comes from `language` in `.archon/compile-phase-tasks.json`; else from the marker files (`go.mod`; `pyproject.toml`/`setup.py`/`setup.cfg`/`requirements.txt`; `tsconfig.json`; `package.json`; `tsconfig.json` with `package.json` counts as TypeScript); else from one language named in `docs/PRD.md`. Validation commands must be standard for the language or listed in `command_patterns`. Use the commands and test-selection form the master map's execution rules give. Do not invent new scripts unless a work unit creates them.
10. When `criterion_tests` is set, every AC needs a test with the derived name; the validator fails an AC without one. Name those tests in Verification.
11. Project memory must be connected (preflight stops with a "memory" or "mcp" failure otherwise). The skill cannot check this; if compile stops there, the `rasrs` skill helps.
12. A map decision whose "must resolve before" column names this phase ("Phase NN entry") must be adopted or settled in the compile interview. If the owner already approved it, the D-row says so with the date.
13. When the project has `SECURITY_MODEL.md` and the phase changes trust boundaries, §10 says what changes. Compile then adds a documentation task for it.

## Writing rules

- **Browser tests run once.** Each work unit's Verification uses unit, contract and integration tests only. Browser (end-to-end) tests appear only in §11 Acceptance Tests, "run only in the phase's final validation task". No task runs the same tests twice "as proof".
- Test names follow the project's form (the mirror's Verification and `criterion_tests`). Each is unique in the repository: grep for it.
- One fact per bullet, with concrete values. Each bullet can become one rule of a task.
- Requirement text in §2, the PRD register, the map inventory and the AC text in §12 say the same thing. Copy how the mirror relates them; in podtrak-style projects they are word for word identical.
- Plain words. Name things exactly as the code names them.
- Never claim delivered behavior. A phase document is a plan.

## Where a phase is registered

Edit only what exists in the project. Mirror the previous phase's entry in each place. Search **all five authority files** (PRD, map, contracts, audit, README) for each kind below; a project may keep any of them in any file (for example, the requirements register in the map instead of the PRD). Typical places, in podtrak-style projects:

| File | What to add |
|---|---|
| `docs/PRD.md` | Requirements register: one row per new requirement (next free IDs, never renumber). The functional scope list: one numbered item naming the phase. A per-phase table, if there is one. |
| `00-master-implementation-map.md` | Phase sequence table: `\| [NN](phase-NN.md) \| <title> \| <dependencies> \| AC-NN-001–0XX \|` in execution order. Requirement inventory: one row per new requirement. Decision register: one row per new decision, with the right number of cells. Dependency graph (`PNN` node and edges) if the graph still lists recent phases. The order text if it lists phases. The requirement total ("all 215 requirements"). |
| `README.md` (phase_docs) | The phase list (`- [NN — <title>](phase-NN.md)`). The execution-order sentence. A dated note on when and why the phase was written, if the README keeps those. |
| `planning-audit.md` | Coverage rows (`\| REQ-NNN \| Planned \| NN \| C-xx \| AC-NN-00k \|`). A dependency bullet ("NN needs …; it changes C-…"). The totals in its validation text. |
| `contracts.md`, `routes.md`, other catalogs | Only when the phase changes them, and only the entries it changes. |

Also look in all five files for:

- **Per-phase paragraphs**, for example "Phase 22 follows Phase 21 …" or "Phase 23 provides …": add one for the new phase in the same form.
- **Other phase tables and lists** (rows linking `[NN](phase-NN.md)`, bullet lists of phases).
- **Order sequences** ("00 → 01 → … → 23", "order 00 to 10"): add the phase where it runs. If the map's order text and its sequence table disagree, compile's discover step may stop as ambiguous (B004).
- **Counts and ranges**: "215 requirements", "24 phase plans", "Phases 01–23", "REQ-001 to REQ-215".
- **Links**: every link you add resolves.

The `update-add-phase` workflow's `.shared/phase_add.py` (`detect`) finds these places by code; read it if a project's layout is unclear.
