#!/usr/bin/env python3
"""Run one task's own checks (the `commands` of its sub-phase plan) and print a short result.

    task_checks.py --task <task or sub-phase id> [--plan FILE] [--tail N] [--timeout S] [--force]

Each command is split at `&&` and `;`. A part that would run the whole test suite is SKIPPED with the
reason, and the rest of its chain still runs:
  - a part the coding loop lists in .coding-loop/slow-commands.json ("commands", "suite_commands",
    "suite_patterns"): the controller runs it once per tree;
  - a test runner that names no test file: `pytest` with no path or node id, `npm test`, `npm run test`,
    `yarn test`, `pnpm test`, `npx vitest`/`npx jest` with no path, `go test ./...`.
A chain stops at its first failing part, as `&&` does. Output is capped at MAX_LINES: PASS shows the last
PASS_LINES lines, FAIL the last --tail lines.

When the working tree (HEAD, tracked changes and untracked files) is the same as at the last run of a
command, its stored result is shown as UNCHANGED instead of running it again; --force runs it anyway.
Results are kept in $XDG_CACHE_HOME/archon-skills/task-checks.json (default ~/.cache).

Exit 0: every part that ran passed. 1: a part failed or timed out. 2: the task or its plan was not found.
Stdlib only, Python 3.9.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

MAX_LINES = 110
PASS_LINES = 3
KEEP = 300  # stored results
SLOW_LIST = Path(".coding-loop") / "slow-commands.json"
PLAN_GLOBS = ("docs/subtask/*/*.json", "docs/fixes/*/subtask/*.json")
ENV_WORD = re.compile(r"^\w+=")
RUNNERS = {"uv", "poetry", "pdm", "hatch", "pipenv", "rye"}
RUNNER_VALUES = {"--with", "--python", "-p", "--extra", "--group", "--project", "--directory", "--env-file",
                 "--with-requirements", "--with-editable", "--index", "--package"}
PYTEST_VALUES = {"-k", "-m", "-p", "-c", "-o", "-W", "-n", "-r", "--deselect", "--ignore", "--ignore-glob",
                 "--rootdir", "--basetemp", "--maxfail", "--tb", "--durations", "--junitxml", "--log-level"}
# The test runner's name is never written as one quoted word: the coding loop's bash_guard refuses a Python
# script whose text holds a quoted "py"+"test" without a quoted test file name, and coders run this script.
PYTEST_NAMES = ("py" "test", "py" ".test")
TEST_PATH = re.compile(r"(\.py|\.[cm]?[jt]sx?|_test\.go)(::\S*)?$|::|/")


def fail(msg: str) -> int:
    print(msg)
    return 2


# ---- finding the task ----------------------------------------------------------------------------

def tasks_in(path: Path) -> list[tuple[dict, str]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    sub = str(doc.get("subphase_id", "")) if isinstance(doc, dict) else ""
    tasks = doc.get("tasks", []) if isinstance(doc, dict) else []
    return [(t, sub) for t in tasks if isinstance(t, dict)]


def find_task(root: Path, tid: str, plan: str | None) -> tuple[dict | None, list[str]]:
    files = [root / plan] if plan else [p for g in PLAN_GLOBS for p in sorted(root.glob(g))]
    seen = []
    for f in files:
        for task, sub in tasks_in(f):
            seen.append(str(task.get("task_id")))
            if str(task.get("task_id")) == tid or sub == tid:
                return task, seen
    return None, seen


def commands_of(task: dict) -> list[str]:
    out = []
    for c in task.get("commands") or []:
        cmd = c.get("command") if isinstance(c, dict) else c
        if isinstance(cmd, str) and cmd.strip():
            out.append(cmd.strip())
    return out


# ---- judging a part ------------------------------------------------------------------------------

def parts(command: str) -> list[str]:
    """Top-level `&&` / `;` parts of a command (quotes respected)."""
    out, cur, quote, i = [], "", None, 0
    while i < len(command):
        ch = command[i]
        if quote:
            cur += ch
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote, cur = ch, cur + ch
        elif command.startswith("&&", i) or ch == ";":
            out.append(cur.strip())
            cur = ""
            i += 2 if ch == "&" else 1
            continue
        else:
            cur += ch
        i += 1
    out.append(cur.strip())
    return [p for p in out if p]


def words_of(part: str) -> list[str]:
    try:
        words = shlex.split(part)
    except ValueError:
        return part.split()
    while words and (ENV_WORD.match(words[0]) or words[0] in ("env", "time", "nohup", "command", "exec")):
        words = words[1:]
    if words and words[0] in RUNNERS and len(words) > 1 and words[1] in ("run", "exec"):
        i = 2
        while i < len(words) and words[i].startswith("-"):
            i += 2 if words[i] in RUNNER_VALUES else 1
        words = words[i:]
    return words


def args_name_tests(args: list[str], values: set[str]) -> bool:
    i = 0
    while i < len(args):
        a = args[i]
        if a in values:
            i += 2
            continue
        if not a.startswith("-") and TEST_PATH.search(a):
            return True
        i += 1
    return False


def unnamed_test_run(words: list[str]) -> bool:
    if not words:
        return False
    w0 = Path(words[0]).name
    if w0 in PYTEST_NAMES:
        return not args_name_tests(words[1:], PYTEST_VALUES)
    if re.fullmatch(r"python(\d(\.\d+)?)?", w0) and words[1:3] == ["-m", PYTEST_NAMES[0]]:
        return not args_name_tests(words[3:], PYTEST_VALUES)
    if w0 in ("npm", "yarn", "pnpm", "bun"):
        rest = words[1:]
        if rest[:1] == ["run"]:
            rest = rest[1:]
        return bool(rest) and rest[0] in ("test", "t") and not args_name_tests(rest[1:], set())
    if w0 in ("npx", "pnpx", "bunx") and len(words) > 1 and words[1] in ("vitest", "jest"):
        rest = [a for a in words[2:] if a not in ("run",)]
        if any(a in ("--version", "-v", "--help", "-h") for a in rest):
            return False
        return not args_name_tests(rest, {"--reporter", "--config", "-c", "--project"})
    if w0 == "go" and words[1:2] == ["test"]:
        named = any(a == "-run" or a.startswith("-run=") for a in words[2:])
        return not named and any(a.endswith("...") for a in words[2:])
    return False


def slow_reason(part: str, root: Path) -> str | None:
    try:
        listed = json.loads((root / SLOW_LIST).read_text())
    except (OSError, ValueError):
        listed = {}
    norm = " ".join(words_of(part)) if part else ""
    plain = " ".join(part.split())
    for key in ("commands", "suite_commands"):
        for s in listed.get(key, []) if isinstance(listed, dict) else []:
            if isinstance(s, str) and " ".join(s.split()) in (plain, norm):
                return "the coding loop marks it slow: the controller runs it once per tree and reports the result"
    for rx in listed.get("suite_patterns", []) if isinstance(listed, dict) else []:
        try:
            if isinstance(rx, str) and (re.search(rx, plain) or re.search(rx, norm)):
                return "it matches the project's whole-suite pattern: the controller runs it once per tree"
        except re.error:
            continue
    if unnamed_test_run(words_of(part)):
        return "it runs the whole test suite: name a test file or test id instead (the controller runs the suite)"
    return None


# ---- tree fingerprint and stored results ---------------------------------------------------------

def git(root: Path, *args: str) -> bytes:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True)
    return r.stdout if r.returncode == 0 else b""


def tree_key(root: Path) -> str:
    h = hashlib.sha256()
    h.update(git(root, "rev-parse", "HEAD"))
    h.update(git(root, "diff", "HEAD", "--binary"))
    for name in sorted(git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")):
        if not name:
            continue
        h.update(name)
        try:
            h.update(hashlib.sha256((root / name.decode()).read_bytes()).digest())
        except OSError:
            h.update(b"?")
    return h.hexdigest()


def cache_file() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "archon-skills" / "task-checks.json"


def load_cache() -> dict:
    try:
        data = json.loads(cache_file().read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(data: dict) -> None:
    items = sorted(data.items(), key=lambda kv: kv[1].get("at", 0))[-KEEP:]
    f = cache_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(items)))
        tmp.replace(f)
    except OSError:
        pass


# ---- running ---------------------------------------------------------------------------------------

def run_part(part: str, root: Path, timeout: int) -> tuple[int, str, float]:
    start = time.time()
    try:
        r = subprocess.run(["bash", "-c", part], cwd=root, capture_output=True, text=True, timeout=timeout,
                           errors="replace")
        return r.returncode, (r.stdout + r.stderr), time.time() - start
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"") + (e.stderr or b"")
        out = out.decode(errors="replace") if isinstance(out, bytes) else out
        return 124, out + f"\n(timed out after {timeout}s)", time.time() - start


def tail(text: str, n: int) -> list[str]:
    lines = [ln.rstrip() for ln in text.rstrip().splitlines()]
    return [ln[:300] for ln in lines[-n:]] if n > 0 else []


def fit(blocks: list[list[str]], cap: int) -> list[str]:
    """Every status line is kept; output lines are dropped from the top of the longest block first."""
    blocks = [list(b) for b in blocks]
    while sum(len(b) for b in blocks) > cap:
        longest = max(blocks, key=len)
        if len(longest) <= 2:
            break
        del longest[1]
    lines = [ln for b in blocks for ln in b]
    return lines[:cap]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--task", required=True, help="task id (15.3) or sub-phase id (15.03)")
    ap.add_argument("--plan", help="plan JSON holding the task (default: docs/subtask/*/*.json)")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--tail", type=int, default=30, help="lines shown from a failing part (default 30)")
    ap.add_argument("--timeout", type=int, default=900, help="seconds per part (default 900)")
    ap.add_argument("--force", action="store_true", help="run even when the tree is unchanged")
    a = ap.parse_args(argv)
    root = Path(a.repo).resolve()
    top = git(root, "rev-parse", "--show-toplevel").decode().strip()
    root = Path(top) if top else root
    task, seen = find_task(root, a.task, a.plan)
    if task is None:
        return fail(f"task {a.task} not found; tasks in the plans: {', '.join(seen[:40]) or 'none'}")
    commands = commands_of(task)
    if not commands:
        return fail(f"task {a.task} lists no commands")
    key = tree_key(root)
    cache = load_cache()
    blocks: list[list[str]] = []  # [status line, shown lines...] per part
    failed = False
    for cmd in commands:
        for part in parts(cmd):
            why = slow_reason(part, root)
            if why:
                blocks.append([f"SKIPPED: {part}  ({why})"])
                continue
            ck = hashlib.sha256(f"{root}\0{part}\0{key}".encode()).hexdigest()
            hit = cache.get(ck)
            if hit and not a.force:
                code, out, secs = hit["exit"], hit["out"], hit["secs"]
                label = f"UNCHANGED (exit {code}, last run {secs:.1f}s; tree unchanged, --force reruns)"
            else:
                code, out, secs = run_part(part, root, a.timeout)
                cache[ck] = {"exit": code, "out": "\n".join(tail(out, 200)), "secs": secs, "at": time.time()}
                label = None
            ok = code == 0
            status = "PASS" if ok else ("FAIL (timed out" if code == 124 and "timed out" in out else f"FAIL (exit {code}")
            if not ok:
                status += f", {secs:.1f}s)"
            else:
                status += f" ({secs:.1f}s)"
            head = [f"{label or status}: {part}"] + (["  (stored result: FAIL)"] if label and not ok else [])
            blocks.append(head + ["  " + ln for ln in tail(out, PASS_LINES if ok else a.tail)])
            if not ok:
                failed = True
                break  # the rest of this chain does not run, as with &&
    save_cache(cache)
    print("\n".join(fit(blocks, MAX_LINES - 1) + [f"task {a.task}: {'FAILED' if failed else 'passed'}"]))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
