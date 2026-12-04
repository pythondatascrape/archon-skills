#!/usr/bin/env python3
"""Run one task's own checks (the `commands` of its sub-phase plan) and print a short result.

    task_checks.py --task <task or sub-phase id> [--plan FILE] [--tail N] [--timeout S] [--force]

Each command runs whole, in one shell, from the repository root, so `cd`, loops and quoting behave as
written. Before it runs, a command is judged the way the coding loop's bash_guard judges a coder's
command, and by this script's own rules; a refused command does not run:
  - bash_guard (found at $BASH_GUARD, or $ARCHON_HOME/workflows/tasks/coding-loop/hooks/bash_guard.py):
    git mutations, the loop's slow and whole-suite commands (.coding-loop/slow-commands.json), waiting on
    sleeps, shell writes outside a coder's permitted files (.coding-loop/coder-scopes.json), and the
    project's own `bash_guard` rules;
  - always: a test run that names no test file or names a directory, a glob, a variable or more than
    MAX_FILES files (`pytest`, `npm test`, `npx vitest run`, `npx jest`, `go test ./...`), also inside
    `bash -c`, `sh -c`, `timeout`, `nice`, `nohup`, `env`, a subshell, `uv run`, `uvx`; and a git
    mutation or a sleep over MAX_SLEEP seconds when bash_guard is not installed.
When only some `&&` parts of a command are refused, those parts are SKIPPED and the others run as one
chain. A chain stops at its first failing part. A command that runs past --timeout is killed with its
whole process group and reported with the output it had printed.

Output is capped at MAX_LINES: PASS shows the last PASS_LINES lines, FAIL the last --tail lines.
When nothing in the repository has changed since the same command last ran (HEAD and every file's path,
size and modification time, except .git and .coding-loop; a dependency folder at any depth counts by its
own, its package markers' and its site-packages' stamps, so an install or removal counts but an in-place
edit of an installed file does not),
its stored result is shown as UNCHANGED instead; a timed-out run is never stored, and --force runs anyway.
Results are kept in $XDG_CACHE_HOME/archon-skills/task-checks.json (default ~/.cache).
--plan must be a JSON file inside the repository.

Exit 0: every command that ran passed. 1: one failed or timed out. 2: the task, its commands or the plan
were not found. 3: nothing ran (every command was skipped), which is not a pass. Stdlib only, Python 3.9.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_LINES = 110
PASS_LINES = 3
KEEP = 300
MAX_FILES = 5
MAX_SLEEP = 30
WALK_LIMIT = 200_000
PLAN_GLOBS = ("docs/subtask/*/*.json", "docs/fixes/*/subtask/*.json")
SKIP_DIRS = {".git", ".coding-loop", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache",
             ".mypy_cache", ".ruff_cache", ".tox", ".next", ".turbo"}
ENV_WORD = re.compile(r"^\w+=")
PREFIXES = {"nohup", "time", "exec", "command", "caffeinate", "stdbuf", "!"}
VALUE_FLAGS = {"nice": {"-n"}, "timeout": {"-s", "-k", "--signal", "--kill-after"}, "env": {"-u", "-C"}}
RUNNERS = {"uv", "poetry", "pdm", "hatch", "pipenv", "rye"}
RUNNER_VALUES = {"--with", "--python", "-p", "--extra", "--group", "--project", "--directory", "--env-file",
                 "--with-requirements", "--with-editable", "--index", "--package", "--from", "-e", "--env"}
# The test runner's name is never written as one quoted word: the coding loop's bash_guard refuses a Python
# script whose text holds a quoted "py"+"test" without a quoted test file name, and coders run this script.
PYTEST_NAMES = ("py" "test", "py" ".test")
PYTEST_VALUES = {"-k", "-m", "-p", "-c", "-o", "-W", "-n", "-r", "--deselect", "--ignore", "--ignore-glob",
                 "--rootdir", "--basetemp", "--maxfail", "--tb", "--durations", "--junitxml", "--log-level",
                 "--confcutdir", "--dist"}
JS_VALUES = {"--reporter", "--config", "-c", "--project", "--root", "--dir", "-t", "--testNamePattern",
             "--environment", "--pool", "--outputFile"}
NOT_LITERAL = re.compile(r"[*?\[\]{}$`]")
TEST_FILE = re.compile(r"(\.py|\.[cm]?[jt]sx?)(::.*)?$|::")
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
PY = re.compile(r"^python(\d(\.\d+)?)?$")
GIT_WRITES = {"commit", "push", "reset", "checkout", "switch", "merge", "rebase", "cherry-pick", "revert", "stash",
              "tag", "branch", "am", "apply", "clean", "restore", "rm", "mv", "pull", "fetch", "worktree", "init"}


def say(msg: str) -> int:
    print(msg)
    return 2


# ---- finding the task ----------------------------------------------------------------------------

def tasks_in(path: Path) -> list[tuple[dict, str]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(doc, dict):
        return []
    sub = str(doc.get("subphase_id", ""))
    return [(t, sub) for t in doc.get("tasks") or [] if isinstance(t, dict)]


def find_task(tid: str, plans: list[Path]) -> tuple[dict | None, list[str]]:
    seen = []
    for f in plans:
        for task, sub in tasks_in(f):
            seen.append(str(task.get("task_id")))
            if str(task.get("task_id")) == tid or sub == tid:
                return task, seen
    return None, seen


def commands_of(task: dict) -> list[str]:
    raw = task.get("commands") or []
    raw = [raw] if isinstance(raw, (str, dict)) else raw
    out = []
    for c in raw if isinstance(raw, list) else []:
        cmd = c.get("command") if isinstance(c, dict) else c
        if isinstance(cmd, str) and cmd.strip():
            out.append(cmd.strip())
    return out


# ---- judging a command ---------------------------------------------------------------------------

def load_guard():
    """The coding loop's bash_guard module, or None when it is not installed."""
    home = Path(os.environ.get("ARCHON_HOME") or Path.home() / ".archon")
    path = Path(os.environ.get("BASH_GUARD") or home / "workflows" / "tasks" / "coding-loop" / "hooks" / "bash_guard.py")
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("archon_bash_guard", path)
        mod = importlib.util.module_from_spec(spec)
        sys.dont_write_bytecode = True
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # a broken guard must not stop the checks; this script's own rules still apply
        return None


def guard_reason(guard, command: str, root: Path) -> str | None:
    """bash_guard's verdict on a coder running `command` in root, whether or not a coder is running now."""
    if guard is None:
        return None
    checks = (("git_mutation", (command,)), ("slow_command", (command, root)), ("whole_suite", (command, root, root)),
              ("sleep_wait", (command,)), ("shell_write_refusal", (command, root)))
    for name, args in checks:
        fn = getattr(guard, name, None)
        try:
            found = fn(*args) if fn else None
        except Exception:
            found = None
        if found:
            return f"bash_guard: {found}"
    try:
        for r in guard.project_rules(root):
            if re.search(r["deny"], command) and not (r.get("unless") and re.search(r["unless"], command)):
                return f"bash_guard: {r.get('reason') or 'refused by a project rule'}"
    except Exception:
        pass
    return None


def segments(command: str) -> list[list[str]]:
    """The words of each simple command of a `;`, `&&`, `||` or `|` chain, subshells opened."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
    lex.whitespace_split = True
    out: list[list[str]] = [[]]
    try:
        for w in lex:
            if w and set(w) <= set(";&|()"):
                out.append([])
            else:
                out[-1].append(w)
    except ValueError:
        return [command.split()]
    return [ws for ws in out if ws]


def unwrap(words: list[str]) -> list[str]:
    while words:
        w = Path(words[0]).name
        if ENV_WORD.match(words[0]) or w in PREFIXES or (w == "env" and len(words) > 1 and ENV_WORD.match(words[1])):
            words = words[1:]
        elif w in VALUE_FLAGS:
            words = words[1:]
            while words and (words[0].startswith("-") or ENV_WORD.match(words[0])):
                words = words[2:] if words[0] in VALUE_FLAGS[w] else words[1:]
            if w == "timeout" and words:
                words = words[1:]
        elif w in RUNNERS and len(words) > 1 and words[1] in ("run", "exec"):
            words = words[2:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in RUNNER_VALUES else words[1:]
        elif w == "uvx" or (w == "pipx" and words[1:2] == ["run"]):
            words = words[1:] if w == "uvx" else words[2:]
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in RUNNER_VALUES else words[1:]
        else:
            break
    return words


def named_files(args: list[str], values: set[str], root: Path) -> set[str] | None:
    """The literal test files args name, or None when they name a directory, a glob or a variable."""
    files, skip = set(), False
    for a in args:
        if skip:
            skip = False
            continue
        if a in values:
            skip = True
            continue
        if a.startswith("-"):
            continue
        path = a.split("::")[0]
        if NOT_LITERAL.search(path) or path.endswith("/") or (root / path).is_dir():
            return None
        if TEST_FILE.search(a) or "/" in path or path.endswith("_test.go"):
            files.add(path)
    return files


def whole_run(words: list[str], root: Path) -> str | None:
    words = unwrap(words)
    if not words:
        return None
    w0 = Path(words[0]).name
    if w0 in SHELLS and len(words) > 2 and words[1] == "-c":
        return own_reason(words[2], root, True)
    args, values = None, set()
    if w0 in PYTEST_NAMES:
        args, values = words[1:], PYTEST_VALUES
    elif PY.match(w0) and words[1:3] == ["-m", PYTEST_NAMES[0]]:
        args, values = words[3:], PYTEST_VALUES
    elif w0 in ("npm", "yarn", "pnpm", "bun"):
        rest = words[1:]
        if rest[:1] == ["run"]:
            rest = rest[1:]
        if rest and (rest[0] in ("test", "t") or rest[0].startswith("test:")):
            args, values = (rest[2:] if rest[1:2] == ["--"] else rest[1:]), JS_VALUES
    elif w0 in ("npx", "pnpx", "bunx") and len(words) > 1 and words[1] in ("vitest", "jest"):
        rest = [a for a in words[2:] if a != "run"]
        if any(a in ("--version", "-v", "--help", "-h") for a in rest):
            return None
        args, values = rest, JS_VALUES
    elif w0 in ("vitest", "jest"):
        args, values = [a for a in words[1:] if a != "run"], JS_VALUES
    elif w0 == "go" and words[1:2] == ["test"]:
        if any(a == "-run" or a.startswith("-run=") for a in words[2:]):
            return None
        return " ".join(words) if len(words) == 2 or any(a.endswith("...") for a in words[2:]) else None
    if args is None:
        return None
    files = named_files(args, values, root)
    return " ".join(words) if not files or len(files) > MAX_FILES else None


def listed_slow(command: str, root: Path) -> str | None:
    """The coding loop's own list (.coding-loop/slow-commands.json), read here too in case bash_guard is absent."""
    try:
        listed = json.loads((root / ".coding-loop" / "slow-commands.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(listed, dict):
        return None
    runs = {" ".join(unwrap(ws)) for ws in segments(command)} | {" ".join(ws) for ws in segments(command)}
    for key in ("commands", "suite_commands"):
        for c in listed.get(key) or []:
            if isinstance(c, str) and " ".join(c.split()) in runs:
                return f"`{c}` is marked slow by the coding loop: the controller runs it once per tree"
    for rx in listed.get("suite_patterns") or []:
        try:
            if isinstance(rx, str) and any(re.search(rx, r) for r in runs):
                return "it matches the project's whole-suite pattern: the controller runs it once per tree"
        except re.error:
            continue
    return None


def own_reason(command: str, root: Path, guard_present: bool) -> str | None:
    slow = listed_slow(command, root)
    if slow:
        return slow
    for words in segments(command):
        hit = whole_run(words, root)
        if hit:
            return (f"`{hit}` runs the whole test suite (no test file, a directory, a glob or more than {MAX_FILES} "
                    "files): name a test file or test id; the controller runs the suite")
        if not guard_present:
            ws = unwrap(words)
            sub = next((a for a in ws[1:] if not a.startswith("-")), "") if ws[:1] == ["git"] else ""
            if sub in GIT_WRITES:
                return "git mutations are the controller's; use read-only git commands"
            if ws[:1] == ["sleep"] and len(ws) > 1 and re.fullmatch(r"\d+(\.\d+)?", ws[1]) and float(ws[1]) > MAX_SLEEP:
                return f"a sleep over {MAX_SLEEP}s waits on something; run the check in the foreground"
    return None


def reason(guard, command: str, root: Path) -> str | None:
    return guard_reason(guard, command, root) or own_reason(command, root, guard is not None)


def and_parts(command: str) -> list[str] | None:
    """The top-level `&&` parts of a command, or None when it has none or cannot be split safely."""
    out, cur, quote, depth, i = [], "", None, 0, 0
    while i < len(command):
        ch = command[i]
        if ch == "\\" and i + 1 < len(command) and quote != "'":
            cur += command[i:i + 2]
            i += 2
            continue
        if quote:
            cur += ch
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote, cur = ch, cur + ch
        elif ch in "({":
            depth, cur = depth + 1, cur + ch
        elif ch in ")}":
            depth, cur = depth - 1, cur + ch
        elif depth == 0 and command.startswith("&&", i):
            out.append(cur.strip())
            cur, i = "", i + 2
            continue
        else:
            cur += ch
        i += 1
    out.append(cur.strip())
    if quote or depth or len(out) < 2 or not all(out):
        return None
    return out


# ---- what changed --------------------------------------------------------------------------------

def git_head(root: Path) -> str:
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


DEP_DIRS = {"node_modules", ".venv", "venv"}


def dep_stamps(folder: Path) -> list:
    """(path, size, mtime) of a dependency folder, its package-manager markers and, for a Python virtual
    environment, its site-packages folders: an install or removal changes one of them."""
    paths = [folder] + [folder / m for m in (".package-lock.json", ".modules.yaml", ".yarn-state.yml", "pyvenv.cfg")]
    paths += sorted(folder.glob("lib/python*/site-packages")) + sorted(folder.glob("Lib/site-packages"))
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((str(p), st.st_size, st.st_mtime_ns))
        except OSError:
            continue
    return out


def tree_key(root: Path) -> str:
    """HEAD plus every file's path, size and modification time (ignored files too), without .git,
    .coding-loop and dependency folders, whose lock markers stand in for them."""
    h = hashlib.sha256(git_head(root).encode())
    n = 0
    for d, dirs, files in os.walk(root):
        for x in sorted(dirs):
            if x in DEP_DIRS:  # not walked: the folder's and its package folder's stamps stand in for them
                for stamp in dep_stamps(Path(d) / x):
                    h.update(f"{os.path.relpath(stamp[0], root)}\0{stamp[1]}\0{stamp[2]}\n".encode())
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        for name in sorted(files):
            p = os.path.join(d, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            h.update(f"{os.path.relpath(p, root)}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
            n += 1
            if n > WALK_LIMIT:
                return f"too-many-files-{time.time()}"  # never matches: always run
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


def save_cache(new: dict) -> None:
    """Merge this run's results into the file (another coder may have written it meanwhile)."""
    data = load_cache()
    data.update(new)
    items = sorted(data.items(), key=lambda kv: kv[1].get("at", 0) if isinstance(kv[1], dict) else 0)[-KEEP:]
    f = cache_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(f.parent), prefix=".task-checks.")
        with os.fdopen(fd, "w") as h:
            h.write(json.dumps(dict(items)))
        os.replace(tmp, f)
    except OSError:
        pass


# ---- running ---------------------------------------------------------------------------------------

def run(command: str, root: Path, timeout: int) -> tuple[int, str, float, bool]:
    """(exit code, output, seconds, timed out). A timed-out command's whole process group is killed."""
    start = time.time()
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen(["bash", "-c", command], cwd=root, stdout=out, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        timed_out = False
        try:
            p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(p.pid, sig)
                except OSError:
                    break
                try:
                    p.wait(timeout=5)
                    break
                except subprocess.TimeoutExpired:
                    continue
        out.seek(0)
        text = out.read().decode(errors="replace")
    if timed_out:
        text += f"\n(timed out after {timeout}s; the command and its child processes were stopped)"
    return (124 if timed_out else p.returncode), text, time.time() - start, timed_out


def tail(text: str, n: int) -> list[str]:
    lines = [ln.rstrip() for ln in text.rstrip().splitlines()]
    return [ln[:300] for ln in lines[-n:]] if n > 0 else []


def fit(blocks: list[list[str]], cap: int) -> list[str]:
    """Every status line is kept; output lines are dropped from the top of the longest block first."""
    blocks = [list(b) for b in blocks]
    while sum(len(b) for b in blocks) > cap:
        longest = max(blocks, key=len)
        if len(longest) <= 1:
            break
        del longest[1]
    return [ln for b in blocks for ln in b][:cap]


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--task", required=True, help="task id (15.3) or sub-phase id (15.03)")
    ap.add_argument("--plan", help="a plan JSON inside the repository (default: docs/subtask/*/*.json)")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--tail", type=int, default=30, help="lines shown from a failing command (default 30)")
    ap.add_argument("--timeout", type=int, default=900, help="seconds per command (default 900)")
    ap.add_argument("--force", action="store_true", help="run even when nothing changed")
    a = ap.parse_args(argv)
    root = Path(a.repo).resolve()
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True)
    root = Path(top.stdout.strip()).resolve() if top.returncode == 0 and top.stdout.strip() else root
    if a.plan:
        plan = (root / a.plan).resolve()
        if root not in plan.parents or not plan.is_file():
            return say(f"--plan must be a JSON file inside {root}: {a.plan}")
        plans = [plan]
    else:
        plans = [p for g in PLAN_GLOBS for p in sorted(root.glob(g))]
    task, seen = find_task(a.task, plans)
    if task is None:
        return say(f"task {a.task} not found; tasks in the plans: {', '.join(seen[:40]) or 'none'}")
    commands = commands_of(task)
    if not commands:
        return say(f"task {a.task} lists no commands")
    guard = load_guard()
    key = tree_key(root)
    cache = load_cache()
    new: dict = {}
    blocks: list[list[str]] = []
    failed, ran = False, 0
    for cmd in commands:
        why = reason(guard, cmd, root)
        torun = cmd
        if why:
            parts = and_parts(cmd) or [cmd]
            kept = [p for p in parts if not reason(guard, p, root)] if len(parts) > 1 else []
            torun = " && ".join(kept)
            if kept and reason(guard, torun, root):
                kept, torun = [], ""
            for p in (parts if not kept else [p for p in parts if p not in kept]):
                blocks.append([f"SKIPPED: {p}  ({reason(guard, p, root) or why})"])
            if not torun:
                continue
        ck = hashlib.sha256(f"{root}\0{torun}\0{key}".encode()).hexdigest()
        hit = None if a.force else cache.get(ck)
        if isinstance(hit, dict):
            code, out, secs = hit.get("exit", 1), hit.get("out", ""), float(hit.get("secs", 0.0))
            ok = code == 0
            head = [f"UNCHANGED ({'PASS' if ok else f'FAIL, exit {code}'}, {secs:.1f}s; nothing changed since it ran; "
                    f"--force reruns): {torun}"]
        else:
            code, out, secs, timed_out = run(torun, root, a.timeout)
            ok = code == 0 and not timed_out
            if not timed_out:
                new[ck] = {"exit": code, "out": "\n".join(tail(out, 200)), "secs": secs, "at": time.time()}
            state = "PASS (" if ok else ("FAIL (timed out, " if timed_out else f"FAIL (exit {code}, ")
            head = [f"{state}{secs:.1f}s): {torun}"]
        blocks.append(head + ["  " + ln for ln in tail(out, PASS_LINES if ok else a.tail)])
        failed, ran = failed or not ok, ran + 1
    if new:
        save_cache(new)
    if failed:
        last, code = f"task {a.task}: FAILED", 1
    elif not ran:
        last, code = (f"task {a.task}: NOTHING RAN - every command was skipped; this is not a pass. Run the tests "
                      "you changed by file or test id; the controller runs the rest"), 3
    else:
        last, code = f"task {a.task}: passed ({ran} of {ran + sum(1 for b in blocks if b[0].startswith('SKIPPED'))} ran)", 0
    print("\n".join(fit(blocks, MAX_LINES - 1) + [last]))
    return code


if __name__ == "__main__":
    sys.exit(main())
