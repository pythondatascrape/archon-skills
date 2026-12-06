#!/usr/bin/env python3
"""Check that one phase document is written and registered so compile-phase-tasks can start on it.

    python3 check_phase.py --repo <project root> --phase <id> [--json]

Errors (exit 1): compile-phase-tasks would refuse to start or stop on it, a register contradicts the
document, or the document breaks the numbering compile relies on. Warnings (exit 0): things to look
at, such as a different section layout from the mirrored phase, paths that do not exist yet, or
earlier phases that are not approved.

The parsing rules come from compile-phase-tasks' own module (.shared/phase_contract.py) when it
can be found ($ARCHON_SHARED, else ~/.archon/workflows/tasks/.shared); otherwise from the copies
below, which match it as of 2026-12.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True

# ---- compile-phase-tasks' rules (fallback copies; the live module wins when found) ----------

AUTHORITY_FILES = [
    "docs/PRD.md",
    "docs/phase_docs/00-master-implementation-map.md",
    "docs/phase_docs/contracts.md",
    "docs/phase_docs/planning-audit.md",
    "docs/phase_docs/README.md",
]
MASTER_MAP = "docs/phase_docs/00-master-implementation-map.md"
PHASE_ID_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")
LIST_ID_RE = re.compile(r"(?m)^\s*[-*]\s+\**([A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+)\**[:\s(]")
HEADING_ID_RE = re.compile(r"(?m)^#{2,4}\s+(\d+(?:\.\d+)+)\s+[—–-]")
ABS_PATH_RE = re.compile(r"(^|[\s\"'(=])(/Users/|/home/|/private/|/tmp/|/var/folders/|[A-Za-z]:\\)")
DECISION_ROW_RE = re.compile(r"D-\d{2}$")
DECISION_RANGE_RE = re.compile(r"\bD-(\d{2})\s*(?:\.\.|–|—|to|-)\s*D-(\d{2})\b")
DECISION_ID_RE = re.compile(r"\bD-\d{2}\b")
DECISION_FILE_RE = re.compile(r"(?:[\w./-]*/)?\bD-\d{2}\.json\b")


class RegisterError(ValueError):
    pass


def _phase_requirement_ids(text: str) -> list[str]:
    return list(dict.fromkeys(LIST_ID_RE.findall(text) + HEADING_ID_RE.findall(text)))


def _map_decisions(root: Path) -> dict[str, dict[str, str]]:
    path = root / MASTER_MAP
    if not path.is_file():
        return {}
    rows, header = {}, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("|"):
            header = []
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "ID":
            header = [c.lower() for c in cells]
        elif header and DECISION_ROW_RE.match(cells[0]):
            if not any("recommendation" in h for h in header):
                raise RegisterError(f"{MASTER_MAP}: decision table has no column whose header names a "
                                    f"recommendation (headers: {', '.join(header)})")
            if len(cells) != len(header):
                raise RegisterError(f"{MASTER_MAP}: decision row {cells[0]} has {len(cells)} cells, "
                                    f"the header has {len(header)}")
            rows[cells[0]] = dict(zip(header, cells))

    def col(row, *keys):
        for k in keys:
            for name, cell in row.items():
                if k in name:
                    return cell
        return ""
    return {d: {"phase": col(r, "must resolve", "gate", "owner", "phase"), "recommendation": rec}
            for d, r in rows.items() if (rec := col(r, "recommendation"))}


def _decision_ids(text: str) -> list[str]:
    text = DECISION_FILE_RE.sub(" ", text)
    ids = set(DECISION_ID_RE.findall(text))
    for a, b in DECISION_RANGE_RE.findall(text):
        ids |= {f"D-{n:02d}" for n in range(int(a), int(b) + 1)}
    return sorted(ids)


def _decisions_due(staged: dict, phase: str) -> list[str]:
    n = int(phase)
    due = []
    for d, entry in sorted(staged.items()):
        cell = str(entry.get("phase", "")).strip()
        bare = re.fullmatch(r"\d{1,2}", cell) and int(cell) == n
        named = any(int(m) == n for m in re.findall(r"\bPhase\s+(\d{1,2})(?!\d)", cell, re.I))
        if bare or named:
            due.append(d)
    return due


def load_rules() -> SimpleNamespace:
    builtin = SimpleNamespace(
        source="built-in copy", phase_requirement_ids=_phase_requirement_ids, map_decisions=_map_decisions,
        RegisterError=RegisterError, AUTHORITY_FILES=AUTHORITY_FILES, ABS_PATH_RE=ABS_PATH_RE,
        decision_ids=_decision_ids, decisions_due=_decisions_due, detect_language=None)
    shared = os.environ.get("ARCHON_SHARED") or str(Path.home() / ".archon/workflows/tasks/.shared")
    if not (Path(shared) / "phase_contract.py").is_file():
        return builtin
    sys.path.insert(0, shared)
    try:
        import phase_contract as pc  # type: ignore
        return SimpleNamespace(
            source=str(Path(shared) / "phase_contract.py"), phase_requirement_ids=pc.phase_requirement_ids,
            map_decisions=pc.map_decisions, RegisterError=pc.RegisterError, AUTHORITY_FILES=pc.AUTHORITY_FILES,
            ABS_PATH_RE=pc.ABS_PATH_RE, decision_ids=getattr(pc, "decision_ids", _decision_ids),
            decisions_due=getattr(pc, "decisions_due", _decisions_due),
            detect_language=getattr(pc, "detect_language", None))
    except Exception as exc:  # a broken install must not stop the check
        print(f"note: could not import {shared}/phase_contract.py ({exc}); using built-in rules", file=sys.stderr)
        return builtin
    finally:
        sys.path.remove(shared)


# ---- helpers ---------------------------------------------------------------------------------

TITLE_RE = re.compile(r"(?m)^#\s+Phase\s+([0-9.]+)\s+[—–-]\s+(.+)$")
SEQ_ROW_RE = re.compile(r"(?m)^\|\s*\[([0-9]+(?:\.[0-9]+)*)\]\(phase-\1\.md\)\s*\|")


def phase_key(pid: str) -> tuple:
    return tuple(int(p) for p in pid.split("."))


def phase_files(root: Path) -> dict[str, Path]:
    out = {}
    for f in (root / "docs/phase_docs").glob("phase-*.md"):
        pid = f.stem[len("phase-"):]
        if PHASE_ID_RE.match(pid):
            out[pid] = f
    return out


def kind_of(text: str) -> str:
    """'hotfix' when the title reads 'Hotfix…' (as update-add-phase decides), else 'phase'."""
    t = TITLE_RE.search(text)
    return "hotfix" if t and re.match(r"hotfix\b", t.group(2).strip(), re.I) else "phase"


def superseded(text: str) -> bool:
    head = "\n".join(text.splitlines()[:4]).lower()
    return "superseded" in head or "do not run" in head


def sections(text: str) -> list[str]:
    """`## N. Title` section titles, numbered, in order (work-unit headings excluded)."""
    return [m.group(1).strip() for m in re.finditer(r"(?m)^##\s+(\d+\.\s+.+?)\s*$", text)]


def section_body(text: str, number: int) -> str:
    m = re.search(rf"(?ms)^##\s+{number}\.\s.*?(?=^##\s+\d+\.\s|\Z)", text)
    return m.group(0) if m else ""


def strip_code_blocks(text: str) -> str:
    return re.sub(r"(?ms)^```.*?^```", "", text)


def table_rows_linking(text: str, phase: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        if line.lstrip().startswith("|") and f"phase-{phase}.md" in line:
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows


def mentions(text: str, ident: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(ident)}(?![\w-])", text))


def order_sequences(text: str) -> list[tuple[int, list[str]]]:
    """Order chains outside tables ('**00 → 01 → 02 → 03**'): (line number, phase ids in it).
    A chain is a run of at least four phase ids joined by arrows; a bold run counts on its own."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("|"):
            continue
        for part in re.split(r"\*\*", line):
            chain = re.findall(r"(?<![\w.-])(\d{2}(?:\.\d+)?)(?![\w-])(?=[^→]*(?:→|$))", part) if "→" in part else []
            if part.count("→") >= 3 and len(chain) >= 4:
                out.append((n, chain))
    return out


# ---- the check -------------------------------------------------------------------------------

def check(root: Path, phase: str) -> dict:
    R = load_rules()
    errors, warnings, info = [], [], [f"parsing rules: {R.source}"]
    rel = f"docs/phase_docs/phase-{phase}.md"

    if not PHASE_ID_RE.match(phase):
        return {"errors": [f"phase id {phase!r} is not a compile-phase-tasks phase id (digits, e.g. 07 or 03.5)"],
                "warnings": [], "info": info}
    missing = [p for p in R.AUTHORITY_FILES if not (root / p).is_file()]
    if missing:
        errors.append("compile refuses to start (B001): missing " + ", ".join(missing))
    doc_path = root / rel
    if not doc_path.is_file():
        errors.append(f"{rel} does not exist")
        return {"errors": errors, "warnings": warnings, "info": info}
    text = doc_path.read_text(encoding="utf-8")
    prose = strip_code_blocks(text)

    # --- project settings compile reads before it starts
    if R.detect_language:
        try:
            lang, why = R.detect_language(root)
            if lang:
                info.append(f"language: {lang} ({why})")
            else:
                errors.append(f"compile refuses to start: language unknown: {why}")
        except Exception as exc:  # e.g. jsonschema not installed for this python
            warnings.append(f"could not check the project's language and config here ({exc}); "
                            "compile's preflight checks them")
    cfg_path = root / ".archon/compile-phase-tasks.json"
    cfg = {}
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f".archon/compile-phase-tasks.json is not valid JSON: {exc}")
    if isinstance(cfg, dict) and isinstance(cfg.get("criterion_tests"), dict):
        ct = cfg["criterion_tests"]
        info.append(f"criterion_tests: each {ct.get('criterion')} needs a test named {ct.get('test')} "
                    "(name the Verification tests that way)")
    if isinstance(cfg, dict) and cfg.get("evidence_commands"):
        info.append("evidence goes where evidence_commands says: "
                    + ", ".join(str(e.get("file")) for e in cfg["evidence_commands"] if isinstance(e, dict)))

    # --- the document itself
    t = TITLE_RE.search(text)
    if not t or t.group(1) != phase:
        errors.append(f"{rel}: no title line '# Phase {phase} — <title>'")
    for m in R.ABS_PATH_RE.finditer(text):
        line = text[: m.start()].count("\n") + 1
        errors.append(f"{rel}:{line}: absolute path ({m.group(2)}…); write repository-relative paths")
        break

    ids = R.phase_requirement_ids(text)
    units = [i for i in ids if "." in i and i[0].isdigit()]
    wrong_units = [u for u in units if u.rsplit(".", 1)[0] != phase]
    if wrong_units:
        errors.append(f"{rel}: work-unit headings name another phase: {', '.join(wrong_units)} "
                      f"(they must be {phase}.1, {phase}.2, …)")
    own_units = [u for u in units if u not in wrong_units]
    if not own_units:
        errors.append(f"{rel}: no work-unit headings of the form '### {phase}.1 — <title>' "
                      "(compile reads them as requirements)")
    elif [u.rsplit(".", 1)[1] for u in own_units] != [str(n) for n in range(1, len(own_units) + 1)]:
        errors.append(f"{rel}: work units are not numbered {phase}.1 to {phase}.{len(own_units)} in order: "
                      + ", ".join(own_units))
    untraced = []
    for u in own_units:
        m = re.search(rf"(?ms)^#{{2,4}}\s+{re.escape(u)}\s+[—–-].*?(?=^#{{2,4}}\s|\Z)", text)
        if m and "Traceability" not in m.group(0):
            untraced.append(u)
    if untraced:
        warnings.append(f"{rel}: work units without a **Traceability:** line naming their requirements: "
                        + ", ".join(untraced))

    defined = LIST_ID_RE.findall(prose)
    dupes = sorted({i for i in defined if defined.count(i) > 1 and (i.startswith("AC-") or i[:1].isalpha())})
    if dupes:
        warnings.append(f"{rel}: IDs that open more than one list item: {', '.join(dupes)} "
                        "(compile counts each once; check none is a copy-paste slip)")

    acs = [i for i in ids if i.startswith("AC-")]
    own_acs = [a for a in acs if re.fullmatch(rf"AC-{re.escape(phase)}-\d+", a)]
    if not acs:
        warnings.append(f"{rel}: no acceptance criteria list items (- **AC-{phase}-001:** …); compile counts "
                        "only list-item IDs, so criteria kept in a table get no coverage rows")
    elif own_acs:
        nums = [int(a.rsplit("-", 1)[1]) for a in own_acs]
        if sorted(nums) != list(range(1, len(nums) + 1)):
            errors.append(f"{rel}: acceptance criteria are not numbered 001 to {len(nums):03d} without gaps: "
                          + ", ".join(own_acs))
    other_acs = [a for a in acs if a not in own_acs]
    if other_acs:
        warnings.append(f"{rel}: acceptance IDs that do not carry this phase's id: {', '.join(other_acs)}")

    # Register requirements: IDs that open a list item in §2 (decisions and clarifications excluded).
    reqs = [i for i in dict.fromkeys(LIST_ID_RE.findall(section_body(text, 2)))
            if not re.match(r"(AC|D|CLAR)-", i)]
    if not reqs:
        warnings.append(f"{rel}: §2 lists no requirement IDs (- **REQ-NNN:** …); every phase normally "
                        "owns or qualifies at least one register requirement")

    # --- section layout against the newest other phase of the same kind
    texts = {p: f.read_text(encoding="utf-8") for p, f in phase_files(root).items() if p != phase}
    kind = kind_of(text)
    same = [p for p, tx in texts.items() if kind_of(tx) == kind and not superseded(tx)]
    if same:
        newest = max(same, key=phase_key)
        mirror, mine = sections(texts[newest]), sections(text)
        if mirror and mine != mirror:
            diff = [f"{a!r} vs {b!r}" for a, b in zip(mine, mirror) if a != b]
            if len(mine) != len(mirror):
                diff.insert(0, f"{len(mine)} sections vs {len(mirror)}")
            warnings.append(f"{rel}: section headings differ from phase-{newest}.md: " + "; ".join(diff[:5]))
        info.append(f"mirrored phase: phase-{newest}.md ({kind})")

    # --- registration in the project's docs
    docs = {p: (root / p).read_text(encoding="utf-8") for p in R.AUTHORITY_FILES if (root / p).is_file()}
    map_text = docs.get(MASTER_MAP, "")
    order = list(dict.fromkeys(SEQ_ROW_RE.findall(map_text)))
    if map_text and phase not in order:
        errors.append(f"{MASTER_MAP} has no phase sequence row starting '| [{phase}](phase-{phase}.md) |', so "
                      "compile's discover step cannot place the phase in the order")
    readme = "docs/phase_docs/README.md"
    if readme in docs and f"phase-{phase}.md" not in docs[readme]:
        errors.append(f"{readme} does not link phase-{phase}.md")
    # Order text ("Execute **00 → 01 → …**"): compile's discover step reads it, with the table, to order
    # phases. Partial chains (a deferred path) are normal, so warn only when no chain names the phase.
    chains = [(path, n, seq) for path in (MASTER_MAP, readme) for n, seq in order_sequences(docs.get(path, ""))]
    text_before: set[str] = set()
    for _, _, seq in chains:
        if phase in seq:
            text_before |= set(seq[: seq.index(phase)])
    # "…→ 17**, then **18** and **19**, then **23**": a bold id on an order line also places the phase.
    bold_on_order_line = any(re.search(rf"\*\*{re.escape(phase)}\*\*", docs.get(path, "").splitlines()[n - 1])
                             for path, n, _ in chains)
    if chains and not bold_on_order_line and not any(phase in seq for _, _, seq in chains):
        where = ", ".join(f"{path.rsplit('/', 1)[-1]}:{n}" for path, n, _ in chains[:4])
        warnings.append(f"no order line names {phase} ({where}); add it where it runs, or compile's discover "
                        "step may find the order ambiguous (B004)")
    if map_text and re.search(r"(?m)^\s*P\d+\s*-->", map_text) and not re.search(
            rf"\bP{re.escape(phase.replace('.', '_'))}\b|\bP{re.escape(phase)}\b", map_text):
        warnings.append(f"{MASTER_MAP}: the dependency graph has no node P{phase} "
                        "(fine if the graph stops at an earlier phase on purpose)")

    try:
        decisions = R.map_decisions(root)
    except R.RegisterError as exc:
        errors.append(f"compile refuses to start: {exc} (a '|' inside a cell splits it; write it another way)")
        decisions = {}
    known = set(re.findall(r"(?m)^\|\s*(D-\d{2})\s*\|", map_text))
    unknown = [d for d in R.decision_ids(prose) if d not in known]
    if unknown and known:
        warnings.append(f"{rel} names decisions the master map's decision register does not hold: "
                        + ", ".join(unknown))
    try:
        due = R.decisions_due(decisions, phase)
    except ValueError:  # compile's own check takes whole-number phases only
        due = [d for d, row in decisions.items() if re.search(rf"(?i)\bphase\s+{re.escape(phase)}\b", row["phase"])]
        warnings.append(f"phase id {phase} is not a whole number: compile's map-decision check (decisions_due) "
                        "calls int() on it and fails; use a whole-number phase id")
    if due:
        info.append("decisions due at this phase (the compile interview must adopt or settle each): "
                    + ", ".join(sorted(due)))

    audit = docs.get("docs/phase_docs/planning-audit.md", "")
    registers = {"docs/PRD.md": docs.get("docs/PRD.md", ""), MASTER_MAP: map_text}
    for r in reqs:
        if not any(mentions(tx, r) for tx in registers.values()):
            errors.append(f"{r} is not in docs/PRD.md or the master map; add it to the requirements register "
                          "(and every table that lists requirements) before compiling")
        elif audit and re.search(r"(?m)^\|\s*[A-Z]+-\d+\s*\|", audit) and not mentions(audit, r):
            warnings.append(f"{r} has no row in docs/phase_docs/planning-audit.md")
    sec2 = section_body(text, 2)
    for r in reqs:
        item = re.search(rf"(?m)^\s*[-*]\s+\**{re.escape(r)}\b.*$", sec2)
        if item and re.search(r"(?i)qualif", item.group(0)):
            continue
        for path, tx in registers.items():
            for line in tx.splitlines():
                cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.lstrip().startswith("|") else []
                if cells and cells[0] == r:
                    owners = set(re.findall(r"\(phase-([0-9.]+)\.md\)", line))
                    if owners and phase not in owners:
                        warnings.append(f"{path} assigns {r} to phase {', '.join(sorted(owners))}, not {phase}; "
                                        f"if this phase only revisits it, say so in its §2 item ('qualifies'); "
                                        "otherwise remove it from §2")
    prefixes = {r.split("-", 1)[0] for r in reqs}
    for path, tx in registers.items():
        for row in table_rows_linking(tx, phase):
            first = row[0] if row else ""
            if any(first.startswith(p + "-") for p in prefixes) and first not in reqs:
                errors.append(f"{path} assigns {first} to phase {phase}, but {rel} does not list it in §2")

    # --- paths the doc names
    missing_paths = []
    for p in sorted(set(re.findall(r"`([\w.\-]+(?:/[\w.\-{}<>*]+)+)`", prose))):
        if any(ch in p for ch in "{}<>*") or p.startswith(("http", "~")):
            continue
        # A path has a file extension or starts in an existing folder; `runner/1` is a name, not a path.
        if "." not in p.rsplit("/", 1)[-1] and not (root / p.split("/", 1)[0]).is_dir():
            continue
        if not (root / p).exists():
            missing_paths.append(p)
    if missing_paths:
        warnings.append("paths named in the doc that do not exist yet (each must be an output a work unit "
                        "creates, a path relative to a folder the doc names, or a typo): "
                        + ", ".join(missing_paths[:15])
                        + (f" … (+{len(missing_paths) - 15})" if len(missing_paths) > 15 else ""))

    # --- earlier phases' task files, in the map's order (compile refuses until each is APPROVED)
    # Earlier phases: before it in the table or in any order line that names it (compile uses both).
    table_before = order[: order.index(phase)] if phase in order else []
    before = sorted(set(table_before) | text_before, key=phase_key)
    if before:
        unapproved = []
        for p in before:
            tf = root / f"docs/tasks/phase-{p}.json"
            status = "MISSING"
            if tf.is_file():
                try:
                    status = json.loads(tf.read_text(encoding="utf-8")).get("approval_status", "UNKNOWN")
                except (json.JSONDecodeError, AttributeError):
                    status = "UNREADABLE"
            if status != "APPROVED":
                unapproved.append(f"{p} ({status})")
        if unapproved:
            warnings.append("phases before this one (in the map's table or order text) whose docs/tasks file is not "
                            "APPROVED; compile refuses this phase (B004) until each is, superseded ones "
                            "included: " + ", ".join(unapproved[:12]) + (" …" if len(unapproved) > 12 else ""))

    return {"errors": errors, "warnings": warnings, "info": info}


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--repo", default=".", help="project root (holds docs/phase_docs)")
    ap.add_argument("--phase", required=True, help="phase id as in phase-<id>.md, e.g. 07 or 03.5")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    root = Path(a.repo).expanduser().resolve()
    result = check(root, a.phase.strip())
    if a.json:
        print(json.dumps(result, indent=2))
    else:
        for kind in ("errors", "warnings", "info"):
            for line in result[kind]:
                label = {"errors": "ERROR", "warnings": "WARNING", "info": "INFO"}[kind]
                print(f"{label:7} {line}")
        n, w = len(result["errors"]), len(result["warnings"])
        print(f"phase {a.phase}: {'ready to compile' if not n else f'{n} error(s)'}"
              f"{f', {w} warning(s)' if w else ''}")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
