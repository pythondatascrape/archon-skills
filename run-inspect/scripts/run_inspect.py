#!/usr/bin/env python3
"""Summarise an Archon project's workflow state and run folders, read-only, in one short report.

    run_inspect.py [--repo .] [--workflow coding-loop] [--phase NN] [--run RUN_ID_OR_PREFIX]

Finds the project's workspace under $ARCHON_HOME/workspaces (default ~/.archon): `_folder/<name>` for a
folder project, `<owner>/<name>` for a git one (the repository folder's name; the git remote's owner
decides between several). Without --run it prints:
  - the newest (or --phase) state/<workflow>/phase-*/state.json: state, task and attempt, tasks done,
    an open clarification's questions, the last 3 failures, the last 5 transitions, findings by status
    and severity, full-suite runs, approval and pull request (other workflows: their short fields);
  - the 5 newest run folders under artifacts/runs.
With --run: that run folder's files with sizes, the pending question of interview/state.json, and the
first lines of report.md.
It never writes. Output is capped at MAX_LINES. Exit 0: found. 2: no workspace or state for the project.
Stdlib only, Python 3.9.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

MAX_LINES = 110
SHORT = 200
REPORT_LINES = 40
RECENT_RUNS = 5


def home() -> Path:
    return Path(os.environ.get("ARCHON_HOME") or Path.home() / ".archon")


def clip(v, n: int = SHORT) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1] + "…"


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def owner_of(repo: Path) -> str | None:
    r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=repo, capture_output=True, text=True)
    m = re.search(r"[:/]([^/:]+)/[^/]+?(?:\.git)?$", r.stdout.strip()) if r.returncode == 0 else None
    return m.group(1) if m else None


def workspace(repo: Path) -> tuple[Path | None, list[str]]:
    root = home() / "workspaces"
    name = repo.name
    cands = sorted(p for p in root.glob(f"*/{name}") if p.is_dir())
    known = sorted({p.name for p in root.glob("*/*") if p.is_dir()})
    if not cands:
        return None, known
    if len(cands) > 1:
        owner = owner_of(repo)
        pick = [c for c in cands if c.parent.name == owner] or [c for c in cands if c.parent.name == "_folder"]
        cands = pick or cands
    return cands[0], known


def newest(paths: list[Path]) -> Path | None:
    return max(paths, key=lambda p: p.stat().st_mtime) if paths else None


def age(path: Path) -> str:
    s = time.time() - path.stat().st_mtime
    return f"{int(s // 60)} min ago" if s < 5400 else (f"{s / 3600:.1f} h ago" if s < 172800 else f"{s / 86400:.0f} days ago")


def summarise_loop(s: dict, out: list[str]) -> None:
    done = s.get("done") or {}
    head = f"phase {s.get('phase')} - {s.get('state')}"
    if s.get("current_task"):
        head += f" - task {s['current_task']}, attempt {s.get('attempt')}"
    out.append(head)
    out.append(f"{len(done)} done; branch {s.get('branch')}; strikes {s.get('strikes', 0)}"
               + (f"; stopped: {clip(s['stopped'])}" if s.get("stopped") else "")
               + (f"; pending AI step: {s['pending']}" if s.get("pending") else ""))
    cl = s.get("clarification")
    if cl:
        qs = cl.get("questions") if isinstance(cl, dict) else None
        out.append(f"open clarification{' for ' + str(cl.get('task')) if isinstance(cl, dict) and cl.get('task') else ''}:")
        for q in (qs if isinstance(qs, list) else [cl])[:5]:
            out.append("  - " + clip(q, 400))
    fails = s.get("failures") or []
    if fails:
        out.append(f"failures ({len(fails)}), last 3:")
        out += ["  - " + clip(f.get("reason", f) if isinstance(f, dict) else f) for f in fails[-3:]]
    hist = s.get("history") or []
    if hist:
        out.append("last transitions:")
        for h in hist[-5:]:
            if isinstance(h, dict):
                out.append(f"  {h.get('from')} -> {h.get('to')}: {clip(h.get('reason', ''), 150)}")
    finds = [f for f in s.get("findings") or [] if isinstance(f, dict)]
    if finds:
        open_ = [f for f in finds if f.get("status") not in ("RESOLVED", "CLOSED", "DISMISSED", "WAIVED")]
        sev: dict[str, int] = {}
        for f in open_:
            sev[str(f.get("severity"))] = sev.get(str(f.get("severity")), 0) + 1
        out.append(f"findings: {len(finds)}, {len(open_)} open" + (f" ({', '.join(f'{k} {v}' for k, v in sorted(sev.items()))})" if sev else ""))
        for f in open_[:5]:
            out.append(f"  {f.get('id')} {f.get('severity')} {clip(f.get('title') or f.get('summary') or f.get('file') or '', 140)}")
    sr = s.get("suite_runs")
    if isinstance(sr, dict) and sr.get("count"):
        last = (sr.get("log") or [{}])[-1]
        out.append(f"full-suite runs: {sr['count']}; last: {last.get('label', '')} `{last.get('command', '')}` exit {last.get('exit')}")
    if s.get("approval"):
        a = s["approval"]
        out.append(f"approval: {a.get('decision') if isinstance(a, dict) else clip(a)}")
    pr = s.get("pr")
    if isinstance(pr, dict) and pr.get("url"):
        out.append(f"pull request: {pr['url']}")


def summarise_other(s: dict, out: list[str]) -> None:
    for k, v in s.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out.append(f"{k}: {clip(v)}")
        elif isinstance(v, list):
            out.append(f"{k}: {len(v)} items")
        elif isinstance(v, dict):
            out.append(f"{k}: {len(v)} keys")


def show_run(run_dir: Path, out: list[str]) -> None:
    out.append(f"run {run_dir.name} ({age(run_dir)}): {run_dir}")
    files = sorted(p for p in run_dir.rglob("*") if p.is_file())
    for p in files[:40]:
        out.append(f"  {p.relative_to(run_dir)}  {p.stat().st_size} bytes")
    if len(files) > 40:
        out.append(f"  ... and {len(files) - 40} more files")
    iv = load(run_dir / "interview" / "state.json")
    if isinstance(iv, dict):
        pend = iv.get("pending") or iv.get("current")
        if pend:
            q = pend.get("question") if isinstance(pend, dict) else pend
            qid = pend.get("id", "") if isinstance(pend, dict) else ""
            out.append(f"pending question {qid}: {clip(q, 600)}")
    rep = run_dir / "report.md"
    if rep.is_file():
        lines = rep.read_text(encoding="utf-8", errors="replace").splitlines()
        out.append(f"report.md (first {min(REPORT_LINES, len(lines))} of {len(lines)} lines):")
        out += ["  " + clip(ln, 200) for ln in lines[:REPORT_LINES]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--workflow", default="coding-loop", help="state folder to read (default coding-loop)")
    ap.add_argument("--phase", help="phase id (default: the newest state)")
    ap.add_argument("--run", help="a run id, or the start of one")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=repo, capture_output=True, text=True)
    repo = Path(top.stdout.strip()) if top.returncode == 0 and top.stdout.strip() else repo
    ws, known = workspace(repo)
    if ws is None:
        print(f"no Archon workspace for {repo.name} under {home() / 'workspaces'}; projects there: {', '.join(known[:30]) or 'none'}")
        return 2
    out = [f"workspace: {ws}"]
    runs_dir = ws / "artifacts" / "runs"
    runs = sorted((p for p in runs_dir.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True) \
        if runs_dir.is_dir() else []
    if a.run:
        hit = [r for r in runs if r.name.startswith(a.run)]
        if not hit:
            print(f"no run folder starting {a.run} in {runs_dir}")
            return 2
        show_run(hit[0], out)
    else:
        sdir = ws / "state" / a.workflow
        states = sorted(sdir.glob("*/state.json")) if sdir.is_dir() else []
        if a.phase:
            states = [p for p in states if p.parent.name in (f"phase-{a.phase}", a.phase)]
        st = newest(states)
        if st is None:
            others = sorted(p.name for p in (ws / "state").iterdir()) if (ws / "state").is_dir() else []
            print(f"no {a.workflow} state{' for phase ' + a.phase if a.phase else ''} in {ws}; workflows with state: {', '.join(others) or 'none'}")
            return 2
        s = load(st)
        out.append(f"state: {st} ({age(st)})")
        if isinstance(s, dict) and ("done" in s or "current_task" in s or {"phase", "state"} <= set(s)):
            summarise_loop(s, out)
        elif isinstance(s, dict):
            summarise_other(s, out)
        else:
            out.append("state.json cannot be read")
        if runs:
            out.append(f"recent runs ({len(runs)} in {runs_dir}):")
            for r in runs[:RECENT_RUNS]:
                out.append(f"  {r.name}  {age(r)}")
    if len(out) > MAX_LINES:
        out = out[:MAX_LINES - 1] + [f"... {len(out) - MAX_LINES + 1} more lines (cut)"]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
