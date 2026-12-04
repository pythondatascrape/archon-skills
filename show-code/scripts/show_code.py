#!/usr/bin/env python3
"""Print one definition or document section by name, with line numbers, instead of reading by line range.

    show_code.py <file> <name> [--max N] [--from LINE]   one function, class, method, constant or section
    show_code.py <file> --list [--from N]               every name in the file with its lines, 100 at a time
    show_code.py --find <name> [--repo .]               where <name> is defined in the repository

Names: `func`, `Class`, `Class.method` (Python by its syntax tree; TypeScript/JavaScript, Go and others by
their definition lines and matched braces), a module constant (`LIMIT`), or a Markdown heading by its text
or id (`Objective`, `C-02`, `15.3`): the section runs to the next heading of the same or a higher level.
Several matches: all are listed and the first is shown. Not found: exit 1 with close names.
Output is capped at --max source lines (default and highest 100); the last line then gives the --from that
continues. --find lists at most 30 places.
Stdlib only, Python 3.9.
"""
from __future__ import annotations

import argparse
import ast
import difflib
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_MAX = 100
HARD_MAX = 100  # source lines per call, whatever --max says: the coding loop refuses reads over 150 lines
LIST_MAX = 100   # names per --list call; --from pages on
FIND_MAX = 30
MD = {".md", ".markdown"}
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
CODE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".swift",
                 ".c", ".h", ".cpp", ".cs", ".rb", ".php", ".scala"}
# (regex with group "name", kind). Order matters only for the kind label.
DEF_LINES = [
    (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s+(?P<name>[A-Za-z_$][\w$]*)"), "function"),
    (re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(?P<name>[A-Za-z_$][\w$]*)"), "class"),
    (re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?interface\s+(?P<name>[A-Za-z_$][\w$]*)"), "interface"),
    (re.compile(r"^\s*(?:export\s+)?(?:declare\s+)?type\s+(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^=]*>)?\s*="), "type"),
    (re.compile(r"^\s*(?:export\s+)?(?:const\s+)?enum\s+(?P<name>[A-Za-z_$][\w$]*)"), "enum"),
    (re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\s*[:=]"), "const"),
    (re.compile(r"^func\s+\([^)]*?\*?\s*(?P<recv>\w+)(?:\[[^\]]*\])?\)\s+(?P<name>\w+)\s*[\[(]"), "method"),
    (re.compile(r"^func\s+(?P<name>\w+)\s*[\[(]"), "function"),
    (re.compile(r"^type\s+(?P<name>\w+)\s+"), "type"),
    (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(?P<name>\w+)"), "function"),
    (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait)\s+(?P<name>\w+)"), "type"),
]
CLASS_ARROW = re.compile(
    r"^\s+(?:(?:public|private|protected|static|readonly|override)\s+)*(?P<name>[A-Za-z_$][\w$]*)\s*[?!]?\s*"
    r"(?::[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=>")
JS_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}
METHOD_LINE = re.compile(
    r"^\s+(?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^;]*$")


NOT_METHODS = {"if", "for", "while", "switch", "catch", "return", "function", "else", "do", "with"}


class Def:
    def __init__(self, name: str, kind: str, start: int, end: int):
        self.name, self.kind, self.start, self.end = name, kind, start, end  # 1-based, inclusive


# ---- Python ---------------------------------------------------------------------------------------

def python_defs(text: str) -> list[Def]:
    tree = ast.parse(text)
    out: list[Def] = []

    def start_of(node) -> int:
        decos = getattr(node, "decorator_list", [])
        return min([node.lineno] + [d.lineno for d in decos])

    def walk(body, prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + node.name
                kind = "class" if isinstance(node, ast.ClassDef) else ("method" if prefix else "function")
                out.append(Def(name, kind, start_of(node), node.end_lineno or node.lineno))
                if isinstance(node, ast.ClassDef):
                    walk(node.body, name + ".")
            elif not prefix and isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name):
                        out.append(Def(t.id, "constant", node.lineno, node.end_lineno or node.lineno))
    walk(tree.body, "")
    return out


# ---- brace languages --------------------------------------------------------------------------------

CHAR_LIT = re.compile(r"'(?:\\.[^']*|[^\\'])'")
REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^") | {""}


def strip_strings(line: str, state: dict) -> str:
    """The line with strings, comments and (JavaScript) regular expressions blanked out. state carries block
    comments, template strings and the language: in Rust and Go a single quote starts a character only when
    one character follows (`'a'`, `'\\n'`), so `'a` lifetimes are code."""
    out, i, n = [], 0, len(line)
    lang = state.get("lang", "")
    while i < n:
        if state.get("block"):
            j = line.find("*/", i)
            if j < 0:
                return "".join(out)
            state["block"], i = False, j + 2
            continue
        if state.get("tmpl"):
            j = line.find("`", i)
            if j < 0:
                return "".join(out)
            state["tmpl"], i = False, j + 1
            continue
        ch = line[i]
        if line.startswith("//", i):
            break
        if line.startswith("/*", i):
            state["block"], i = True, i + 2
            continue
        if ch == "`" and lang == "js":
            state["tmpl"], i = True, i + 1
            continue
        if ch == "'" and lang in ("rs", "go"):
            m = CHAR_LIT.match(line, i)
            if m:
                i = m.end()
            else:
                out.append(ch)
                i += 1
            continue
        if ch in "'\"":
            j = i + 1
            while j < n and line[j] != ch:
                j += 2 if line[j] == "\\" else 1
            i = j + 1
            continue
        if ch == "/" and lang == "js" and "".join(out).rstrip()[-1:] in REGEX_BEFORE:
            j, klass = i + 1, False
            while j < n and (klass or line[j] != "/"):
                if line[j] == "\\":
                    j += 1
                elif line[j] == "[":
                    klass = True
                elif line[j] == "]":
                    klass = False
                j += 1
            if j < n:
                i = j + 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def lang_of(path: Path) -> str:
    return {".rs": "rs", ".go": "go"}.get(path.suffix, "js" if path.suffix in JS_SUFFIXES else "")


def block_end(lines: list[str], start: int, lang: str = "") -> int:
    """Last line (0-based) of the definition starting at `start`: its braces balanced, else a `;` or a blank line."""
    depth, opened, state = 0, False, {"lang": lang}
    for i in range(start, len(lines)):
        code = strip_strings(lines[i], state)
        for ch in code:
            if ch in "{(":
                depth += 1
                opened = opened or ch == "{"
            elif ch in "})":
                depth -= 1
        if opened and depth <= 0:
            return i
        if not opened and depth <= 0 and (code.rstrip().endswith(";") or (i > start and not lines[i].strip())):
            return i if lines[i].strip() else i - 1
    return len(lines) - 1


def opens_block(lines: list[str], i: int, lang: str) -> bool:
    """A method's line opens its body: it ends with `{` (after its parameters and return type), or the next
    non-blank line starts with `{`. A call such as `super(name)` or `doThing(x)` does not."""
    code = strip_strings(lines[i], {"lang": lang}).rstrip()
    if code.endswith("{"):
        return True
    for j in range(i + 1, min(i + 4, len(lines))):
        nxt = lines[j].strip()
        if nxt:
            return nxt.startswith("{") or (code.endswith(",") or code.endswith("(")) and "{" in nxt
    return False


def brace_defs(text: str, lang: str = "") -> list[Def]:
    lines = text.splitlines()
    out: list[Def] = []
    classes: list[tuple[str, int, int]] = []
    for i, line in enumerate(lines):
        for rx, kind in DEF_LINES:
            m = rx.match(line)
            if not m:
                continue
            name = m.group("name")
            if kind == "method" and "recv" in rx.groupindex:
                name = f"{m.group('recv')}.{name}"
            end = block_end(lines, i, lang)
            out.append(Def(name, kind, i + 1, end + 1))
            if kind == "class":
                classes.append((m.group("name"), i, end))
            break
    for cname, cs, ce in classes:
        depth_state, depth = {"lang": lang}, 0
        for i in range(cs, ce):
            code = strip_strings(lines[i], depth_state)
            member = depth == 1  # directly inside the class body
            depth += code.count("{") - code.count("}")
            if not member or i == cs:
                continue
            arrow = CLASS_ARROW.match(lines[i])
            m = arrow or METHOD_LINE.match(lines[i])
            if not m or m.group("name") in NOT_METHODS or (not arrow and not opens_block(lines, i, lang)):
                continue
            out.append(Def(f"{cname}.{m.group('name')}", "method", i + 1, block_end(lines, i, lang) + 1))
    return out


# ---- Markdown -----------------------------------------------------------------------------------------

def md_defs(text: str) -> list[Def]:
    lines, heads, fence = text.splitlines(), [], False
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        m = None if fence else HEADING.match(line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2)))
    out = []
    for k, (i, level, title) in enumerate(heads):
        end = len(lines) - 1
        for j, lv, _ in heads[k + 1:]:
            if lv <= level:
                end = j - 1
                break
        while end > i and not lines[end].strip():
            end -= 1
        out.append(Def("#" * level + " " + title, "section", i + 1, end + 1))
    return out


def md_match(d: Def, name: str) -> bool:
    title = d.name.lstrip("#").strip()
    want = name.lstrip("#").strip().lower()
    if title.lower() == want:
        return True
    words = re.split(r"[\s—–:|*]+", title.lower())
    return bool(words) and (words[0].rstrip(".") == want.rstrip(".") or want in title.lower())


# ---- shared ---------------------------------------------------------------------------------------

def defs_of(path: Path) -> list[Def]:
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix in MD:
        return md_defs(text)
    if path.suffix == ".py":
        try:
            return python_defs(text)
        except SyntaxError:
            pass
    return brace_defs(text, lang_of(path))


def matches(defs: list[Def], name: str, markdown: bool) -> list[Def]:
    if markdown:
        exact = [d for d in defs if d.name.lstrip("#").strip().lower() == name.lstrip("#").strip().lower()]
        return exact or [d for d in defs if md_match(d, name)]
    exact = [d for d in defs if d.name == name]
    if "." in name:
        return exact
    return exact + [d for d in defs if d.name != name and d.name.split(".")[-1] == name]


def show(path: Path, rel: str, d: Def, cap: int, frm: int | None) -> list[str]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    first = max(d.start, frm or d.start)
    last = min(d.end, first + cap - 1)
    width = len(str(d.end))
    out = [f"{rel}:{d.start}-{d.end} {d.kind} {d.name}"]
    out += [f"{n:>{width}}  {lines[n - 1]}" for n in range(first, last + 1)]
    if last < d.end:
        out.append(f"... {d.end - last} more lines (to {d.end}); rerun with --from {last + 1}")
    return out


def tracked(root: Path) -> list[Path]:
    r = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root,
                       capture_output=True)
    if r.returncode == 0:
        return [root / p for p in r.stdout.decode(errors="replace").split("\0") if p]
    return [p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts and "node_modules" not in p.parts]


def find(root: Path, name: str) -> int:
    hits = []
    for p in tracked(root):
        if p.suffix not in CODE_SUFFIXES:
            continue
        try:
            if p.stat().st_size > 2_000_000 or name.split(".")[-1] not in p.read_text(errors="replace"):
                continue
            for d in matches(defs_of(p), name, False):
                hits.append(f"{p.relative_to(root)}:{d.start} {d.kind} {d.name}")
        except (OSError, ValueError, SyntaxError, RecursionError):
            continue
    for h in hits[:FIND_MAX]:
        print(h)
    if len(hits) > FIND_MAX:
        print(f"... and {len(hits) - FIND_MAX} more")
    if not hits:
        print(f"{name}: no definition found")
    return 0 if hits else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("file", nargs="?")
    ap.add_argument("name", nargs="?")
    ap.add_argument("--list", action="store_true", help="list every name in the file")
    ap.add_argument("--find", metavar="NAME", help="where NAME is defined in the repository")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX, help=f"lines to print (at most {HARD_MAX})")
    ap.add_argument("--from", dest="frm", type=int, help="start printing at this line")
    a = ap.parse_args(argv)
    if a.find:
        return find(Path(a.repo).resolve(), a.find)
    if not a.file or not (a.list or a.name):
        ap.error("give <file> <name>, <file> --list, or --find <name>")
    path = Path(a.file)
    if not path.is_file():
        print(f"{a.file}: no such file")
        return 2
    try:
        defs = defs_of(path)
    except (OSError, RecursionError) as exc:
        print(f"{a.file}: cannot read ({exc})")
        return 2
    if a.list:
        first = max(1, a.frm or 1)
        page = defs[first - 1:first - 1 + LIST_MAX]
        for d in page:
            print(f"{d.start}-{d.end} {d.kind} {d.name}")
        rest = len(defs) - (first - 1 + len(page))
        if rest > 0:
            print(f"... {rest} more names; rerun with --list --from {first + len(page)}")
        return 0
    found = matches(defs, a.name, path.suffix in MD)
    if not found:
        names = [d.name for d in defs]
        close = difflib.get_close_matches(a.name, names, n=5, cutoff=0.5) or names[:10]
        print(f"{a.name}: not found in {a.file}; close names: {', '.join(close) or 'none'}")
        return 1
    out = []
    if len(found) > 1:
        out.append(f"{len(found)} matches: " + ", ".join(f"{d.name} ({d.start}-{d.end})" for d in found[:10]))
    out += show(path, a.file, found[0], min(max(1, a.max), HARD_MAX), a.frm)
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
