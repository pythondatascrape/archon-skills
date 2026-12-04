#!/usr/bin/env python3
"""Look up one item of a phase plan by id and print it briefly, instead of a throwaway script.

    plan_query.py <id> [--repo .] [--full]

  15.3 or 15.03     a task (or a sub-phase's tasks): name, type, status, dependencies, requirements,
                    files, tests, commands and its rules, one line each
  15.3-R4           one rule: subject, property, value, source and quote
  CLAR-15-027       one clarification: its question and whole answer (any case)
  D-25              a decision record file (**/decisions/D-25.json), then where the docs mention it
  anything else     (C-02, CW-118, AC-15-006, REQ-12, F7 ...): the Markdown section whose heading names it,
                    the tasks that list it as a requirement, and other lines that mention it

Plans are read from docs/subtask/*/*.json, docs/fixes/*/subtask/*.json and docs/tasks/*.json; documents
from docs/**/*.md. --full prints whole lists and long lines; output is still capped at MAX_LINES lines.
Exit 0: found. 1: not found. Stdlib only, Python 3.9.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

MAX_LINES = 110
SHORT = 160      # characters per line when not --full
LIST_SHORT = 20  # list items shown when not --full
MENTIONS = 12
SUBPLANS = ("docs/subtask/*/*.json", "docs/fixes/*/subtask/*.json")
TASKPLANS = ("docs/tasks/*.json",)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
TASK_ID = re.compile(r"^(?:PR-\d+\.)?\d+(?:\.\d+)+$")
RULE_ID = re.compile(r"^(?:PR-\d+\.)?\d+(?:\.\d+)+-R\d+$", re.I)
CLAR_ID = re.compile(r"^(?:CLAR|ANS|Q)-[\w.-]+$", re.I)
DECISION_ID = re.compile(r"^D-\d+$", re.I)


class Out:
    def __init__(self, full: bool):
        self.lines: list[str] = []
        self.full = full

    def add(self, text: str = "", indent: str = "") -> None:
        for ln in str(text).splitlines() or [""]:
            ln = indent + ln
            self.lines.append(ln if self.full or len(ln) <= SHORT else ln[:SHORT - 1] + "…")

    def items(self, label: str, values, fmt: Callable[[Any], str] = str) -> None:
        if isinstance(values, (str, dict)):
            values = [values]
        values = list(values) if isinstance(values, (list, tuple)) else ([] if values is None else [values])
        if not values:
            return
        shown = values if self.full else values[:LIST_SHORT]
        self.add(f"{label} ({len(values)}):")
        for v in shown:
            self.add(fmt(v), "  ")
        if len(values) > len(shown):
            self.add(f"and {len(values) - len(shown)} more (--full)", "  ")

    def print(self) -> None:
        lines = self.lines
        if len(lines) > MAX_LINES:
            lines = lines[:MAX_LINES - 1] + [f"... {len(lines) - MAX_LINES + 1} more lines (cut)"]
        print("\n".join(lines))


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def plan_tasks(root: Path, globs) -> list[tuple[Path, str, dict, dict]]:
    """(file, sub-phase id, task, document) for every task in the plans."""
    out = []
    for g in globs:
        for f in sorted(root.glob(g)):
            doc = load(f)
            if not isinstance(doc, dict):
                continue
            for t in doc.get("tasks") or []:
                if isinstance(t, dict):
                    out.append((f, str(doc.get("subphase_id", "")), t, doc))
    return out


def rel(root: Path, f: Path) -> str:
    try:
        return str(f.relative_to(root))
    except ValueError:
        return str(f)


def test_name(t) -> str:
    return f"{t.get('file', '?')}::{t.get('name', '?')}" if isinstance(t, dict) else str(t)


def command_of(c) -> str:
    return c.get("command", "") if isinstance(c, dict) else str(c)


def rule_line(r) -> str:
    return f"{r.get('id', '?')}: {r.get('value', '')}" if isinstance(r, dict) else str(r)


def show_task(out: Out, root: Path, f: Path, task: dict) -> None:
    out.add(f"Task {task.get('task_id')}: {task.get('task_name', '')}  [{rel(root, f)}]")
    meta = [f"{k} {task[k]}" for k in ("task_type", "status", "expected_gate") if task.get(k)]
    if meta:
        out.add("  " + ", ".join(meta))
    for key, label in (("depends_on", "depends on"), ("requirements", "requirements")):
        v = task.get(key)
        if v:
            out.add(f"{label}: {', '.join(map(str, v)) if isinstance(v, list) else v}")
    out.items("files", task.get("files"))
    if isinstance(task.get("frozen"), list) and task["frozen"]:
        out.add(f"frozen files: {len(task['frozen'])}")
    out.items("tests", task.get("tests"), test_name)
    out.items("commands", task.get("commands"), command_of)
    out.items("rules", task.get("rules"), rule_line)


def by_task(out: Out, root: Path, ident: str) -> bool:
    found = False
    for f, sub, task, _ in plan_tasks(root, SUBPLANS):
        if str(task.get("task_id")) == ident or sub == ident:
            if found:
                out.add("")
            show_task(out, root, f, task)
            found = True
    if not found:
        for f, _, task, _ in plan_tasks(root, TASKPLANS):
            if str(task.get("task_id")) == ident:
                show_task(out, root, f, task)
                return True
    return found


def by_rule(out: Out, root: Path, ident: str) -> bool:
    for globs in (SUBPLANS, TASKPLANS):
        for f, _, task, _ in plan_tasks(root, globs):
            for r in task.get("rules") if isinstance(task.get("rules"), list) else []:
                if isinstance(r, dict) and str(r.get("id", "")).lower() == ident.lower():
                    out.add(f"Rule {r['id']} of task {task.get('task_id')} ({task.get('task_name', '')})  [{rel(root, f)}]")
                    for k in ("subject", "property", "value", "source", "quote"):
                        if r.get(k) not in (None, ""):
                            out.add(f"{k}: {r[k]}")
                    covered = [test_name(t) for t in task.get("tests") or []
                               if isinstance(t, dict) and r["id"] in (t.get("covers") or [])]
                    out.items("tests covering it", covered)
                    return True
    return False


def by_clarification(out: Out, root: Path, ident: str) -> bool:
    out.full = True  # an answer is read whole
    for g in TASKPLANS:
        for f in sorted(root.glob(g)):
            doc = load(f)
            clars = doc.get("clarifications") if isinstance(doc, dict) else None
            for c in clars if isinstance(clars, list) else []:
                if not isinstance(c, dict):
                    continue
                cid = str(c.get("clarification_id") or c.get("id") or "")
                if cid.lower() == ident.lower():
                    out.add(f"{cid}  [{rel(root, f)}]")
                    out.add(f"Question: {c.get('question', '')}")
                    out.add(f"Answer: {c.get('answer', '')}")
                    return True
    return False


def md_files(root: Path) -> list[Path]:
    skip = {"node_modules", ".git", ".coding-loop", ".venv"}
    return sorted(p for p in root.glob("docs/**/*.md") if not skip & set(p.parts))


def md_section(out: Out, root: Path, ident: str) -> bool:
    """The first section whose heading names ident (as a word)."""
    word = re.compile(rf"(?<![\w-]){re.escape(ident)}(?![\w-])", re.I)
    for f in md_files(root):
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        fence = False
        for i, line in enumerate(lines):
            if line.lstrip().startswith(("```", "~~~")):
                fence = not fence
            m = None if fence else HEADING.match(line)
            if not (m and word.search(m.group(2))):
                continue
            level, end, inner = len(m.group(1)), len(lines), False
            for j in range(i + 1, len(lines)):
                if lines[j].lstrip().startswith(("```", "~~~")):
                    inner = not inner
                    continue
                h = None if inner else HEADING.match(lines[j])
                if h and len(h.group(1)) <= level:
                    end = j
                    break
            out.add(f"{rel(root, f)}:{i + 1}-{end}")
            for ln in lines[i:end]:
                out.add(ln)
            return True
    return False


def mentions(out: Out, root: Path, ident: str) -> bool:
    word = re.compile(rf"(?<![\w-]){re.escape(ident)}(?![\w-])", re.I)
    hits = []
    for f in md_files(root):
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if word.search(line):
                hits.append(f"{rel(root, f)}:{n}: {line.strip()}")
    if hits:
        out.items("mentioned in", hits)
    return bool(hits)


def requirement_tasks(out: Out, root: Path, ident: str) -> bool:
    tasks = []
    for _, _, task, _ in plan_tasks(root, SUBPLANS) or plan_tasks(root, TASKPLANS):
        reqs = task.get("requirements")
        reqs = reqs if isinstance(reqs, list) else [reqs]
        if any(str(r).lower() == ident.lower() for r in reqs if r is not None):
            tasks.append(f"{task.get('task_id')}: {task.get('task_name', '')}")
    out.items("tasks with this requirement", tasks)
    return bool(tasks)


def by_decision(out: Out, root: Path, ident: str) -> bool:
    name = ident.upper()
    found = False
    for f in sorted(root.glob(f"**/decisions/{name}.json")):
        if "node_modules" in f.parts:
            continue
        doc = load(f)
        out.add(f"{name}  [{rel(root, f)}]")
        if isinstance(doc, dict):
            for k, v in doc.items():
                out.add(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}")
        found = True
        break
    if not found:
        found = md_section(out, root, ident)
    out.add("")
    return mentions(out, root, ident) or found


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("id")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--full", action="store_true", help="whole lists and long lines")
    a = ap.parse_args(argv)
    root, ident = Path(a.repo).resolve(), a.id.strip()
    out = Out(a.full)
    if RULE_ID.match(ident):
        found = by_rule(out, root, ident)
    elif TASK_ID.match(ident):
        found = by_task(out, root, ident)
    elif CLAR_ID.match(ident):
        found = by_clarification(out, root, ident)
    elif DECISION_ID.match(ident):
        found = by_decision(out, root, ident)
    else:
        found = md_section(out, root, ident)
        if found:
            out.add("")
        found = requirement_tasks(out, root, ident) | found
        found = mentions(out, root, ident) | found
    if not found:
        print(f"{ident}: not found in the plans (docs/subtask, docs/tasks) or docs/**/*.md")
        return 1
    out.print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
