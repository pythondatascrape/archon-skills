from conftest import run


def body(r):
    """The printed source lines without their line-number column."""
    return [ln.split("  ", 1)[1] if "  " in ln.strip() else "" for ln in r.stdout.splitlines() if ln[:7].strip().isdigit()]


def test_python_function_with_its_decorator_and_line_numbers(project):
    r = run(project, "src/store.py", "decorated")
    assert r.returncode == 0, r.stderr
    assert "@decorator" in r.stdout and "return a * b" in r.stdout
    assert "helper" not in r.stdout
    assert r.stdout.splitlines()[0].startswith("src/store.py:")
    assert any(ln.lstrip().startswith("11") for ln in r.stdout.splitlines())


def test_python_method_by_dotted_name_and_class(project):
    r = run(project, "src/store.py", "Store.put")
    assert "self.value = value" in r.stdout and "def get(self" not in r.stdout
    whole = run(project, "src/store.py", "Store")
    assert "def get(self" in whole.stdout and "async def put" in whole.stdout and "module-level" not in whole.stdout


def test_an_ambiguous_name_lists_every_match(project):
    r = run(project, "src/store.py", "get")
    assert r.returncode == 0
    assert "Store.get" in r.stdout and "2 matches" in r.stdout


def test_python_module_constant(project):
    assert "LIMIT = 5" in run(project, "src/store.py", "LIMIT").stdout


def test_typescript_function_skips_braces_in_strings(project):
    r = run(project, "src/loader.ts", "parse")
    assert "return 2;" in r.stdout and "interface Shape" not in r.stdout


def test_typescript_class_method_interface_type_and_arrow(project):
    assert "return path;" in run(project, "src/loader.ts", "Loader.load").stdout
    assert "name: string;" in run(project, "src/loader.ts", "Shape").stdout
    assert "export type Id = string;" in run(project, "src/loader.ts", "Id").stdout
    arrow = run(project, "src/loader.ts", "handler")
    assert "return { ok: true };" in arrow.stdout and arrow.stdout.rstrip().endswith("};")


def test_go_function_and_method(project):
    assert "return &Store{}" in run(project, "src/store.go", "New").stdout
    m = run(project, "src/store.go", "Store.Get")
    assert "return key" in m.stdout and "func New" not in m.stdout


def test_markdown_section_by_heading_text_or_id(project):
    r = run(project, "docs/phase.md", "Objective")
    assert "Text one." in r.stdout and "Detail text." in r.stdout and "Auth text." not in r.stdout
    c = run(project, "docs/phase.md", "C-02")
    assert "Auth text." in c.stdout and "Req text." not in c.stdout


def test_list_shows_every_symbol_with_lines(project):
    r = run(project, "src/store.py", "--list")
    for name in ("helper", "decorated", "Store", "Store.get", "Store.put", "get", "LIMIT"):
        assert name in r.stdout
    assert "## 1. Objective" in run(project, "docs/phase.md", "--list").stdout


def test_not_found_suggests_close_names(project):
    r = run(project, "src/store.py", "helpr")
    assert r.returncode == 1 and "helper" in r.stdout


def test_long_definitions_are_capped_with_a_resume_hint(project):
    lines = ["def big():"] + [f"    x{i} = {i}" for i in range(300)] + ["    return 0", ""]
    (project / "src" / "big.py").write_text("\n".join(lines))
    r = run(project, "src/big.py", "big", "--max", "50")
    assert len(r.stdout.splitlines()) <= 55
    assert "--from" in r.stdout
    rest = run(project, "src/big.py", "big", "--max", "50", "--from", "51")
    assert "x49 = 49" in rest.stdout and "x10 = 10" not in rest.stdout


def test_find_locates_definitions_across_the_repo(project):
    r = run(project, "--find", "Store")
    assert "src/store.py:" in r.stdout and "src/store.go:" in r.stdout
    assert "loader.ts" not in r.stdout


def test_output_is_capped_by_default(project):
    lines = ["def huge():"] + [f"    y{i} = {i}" for i in range(1000)]
    (project / "src" / "huge.py").write_text("\n".join(lines) + "\n")
    assert len(run(project, "src/huge.py", "huge").stdout.splitlines()) <= 103


# ---- review round 1 (PR #14): hard caps and brace languages ----------------------------------------

TS2 = '''export class Widget extends Base {
  constructor(name: string) {
    super(name)
    doThing(name, 1)
  }

  handle = (e: Event) => {
    return e
  }

  private async load<T>(path: string): Promise<T> {
    return fetch(path)
  }
}

export function before(s: string) {
  return s.replace(/[{]/g, "")
}

export function after() {
  return 2
}
'''

RS = '''fn first<'a>(x: &'a str) -> &'a str {
    let c = 'x';
    x
}

fn second() {}
'''


def test_max_cannot_lift_the_ceiling(project):
    lines = ["def big():"] + [f"    x{i} = {i}" for i in range(2000)]
    (project / "src" / "big2.py").write_text("\n".join(lines) + "\n")
    r = run(project, "src/big2.py", "big", "--max", "2000")
    assert len(r.stdout.splitlines()) <= 105 and "--from" in r.stdout


def test_list_pages_at_100_names(project):
    (project / "src" / "many.py").write_text("".join(f"def f{i}():\n    pass\n\n" for i in range(250)))
    first = run(project, "src/many.py", "--list")
    assert len(first.stdout.splitlines()) <= 101 and "--list --from 101" in first.stdout
    second = run(project, "src/many.py", "--list", "--from", "101")
    assert second.stdout.splitlines()[0].endswith("f100")


def test_typescript_calls_are_not_methods_and_arrow_properties_are(project):
    (project / "src" / "w.ts").write_text(TS2)
    names = run(project, "src/w.ts", "--list").stdout
    assert "Widget.super" not in names and "Widget.doThing" not in names
    assert "Widget.constructor" in names and "Widget.handle" in names and "Widget.load" in names
    h = run(project, "src/w.ts", "Widget.handle")
    assert "return e" in h.stdout and "load" not in h.stdout
    assert "return fetch(path)" in run(project, "src/w.ts", "Widget.load").stdout


def test_a_regex_literal_does_not_swallow_the_next_function(project):
    (project / "src" / "w.ts").write_text(TS2)
    r = run(project, "src/w.ts", "before")
    assert "replace" in r.stdout and "function after" not in r.stdout


def test_rust_lifetimes_and_chars(project):
    (project / "src" / "lib.rs").write_text(RS)
    r = run(project, "src/lib.rs", "first")
    assert r.stdout.splitlines()[0].startswith("src/lib.rs:1-4 ")
    assert "fn second" not in r.stdout
