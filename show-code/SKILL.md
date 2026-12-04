---
name: show-code
description: Print one function, class, method, constant or Markdown section by name, with line numbers, instead of reading a file by line ranges (sed -n, head, cat) or re-reading it. Also lists every name in a file and finds where a name is defined. Use before editing code, and to read a phase document or contract section (C-02, 15.3, "Objective").
---

- **One definition:** `python3 ${CLAUDE_SKILL_DIR}/scripts/show_code.py <file> <name>`
  - `<name>` can be:
    - a function or class: `helper`, `Store`;
    - a method: `Store.get` (in Go, the receiver type: `Store.Get`);
    - a module constant: `LIMIT`;
    - a Markdown heading, by its text or id: `C-02`, `16.4`, `Objective`.
  - Python is read by its syntax tree. TypeScript, JavaScript, Go and Rust are read by their definition lines and matched braces, skipping strings, comments, regular expressions and Rust lifetimes. A TypeScript class's methods include arrow-function properties (`handle = (e) => {`).
  - The first line gives `file:start-end kind name`. When the name matches several definitions, all are listed and the first is shown.
- **Long definitions** stop at 100 source lines (`--max` can lower this, never raise it). The last line gives the `--from <line>` that continues it.
- **Every name in a file:** `show_code.py <file> --list`, with each name's lines, 100 names at a time (`--list --from 101` continues).
- **Where a name is defined:** `show_code.py --find <name>` searches the repository's tracked code files and lists up to 30 places.
- **Not found:** exit 1, with close names.

Read each definition once, keep the line numbers it gives, and edit from them; don't print the same thing again.
