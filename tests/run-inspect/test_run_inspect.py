from conftest import run


def test_newest_phase_state_summary(home):
    r = run(home)
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert "phase 07" in out and "AWAITING_CLARIFICATION" in out and "07.3" in out
    assert "2 done" in out and "attempt 2" in out
    assert "Which folder holds the new migration?" in out
    assert "gate RED: test_x failed (5)" in out and "failed (0)" not in out  # last 3 failures only
    assert "`npm run e2e` exit 1" in out and "xxxxxxxxxx" not in out
    assert "reroute to the task owning those files" in out  # a clarification is shown whole
    assert "S8 -> S9" in out and "S2 -> S3" not in out  # last 5 transitions only
    assert "1 open" in out and "P1" in out and "The lock is released before the write finishes." in out
    assert "https://example.invalid/pr/12" in out
    assert "vvvvvvvvvv" not in out


def test_a_chosen_phase(home):
    r = run(home, "--phase", "06")
    assert "phase 06" in r.stdout and "COMPLETE" in r.stdout


def test_recent_runs_are_listed_newest_first(home):
    out = run(home).stdout
    assert out.index("bbb222") < out.index("aaa111")


def test_one_run_folder(home):
    r = run(home, "--run", "aaa111")
    assert r.returncode == 0
    assert "report.md" in r.stdout and "interview/state.json" in r.stdout
    assert "Pick a name?" in r.stdout and "CLAR-07-003" in r.stdout and "alpha" in r.stdout and "CLAR-07-004" in r.stdout
    assert "line 0" in r.stdout and "line 150" not in r.stdout
    assert "tests-check.json" in r.stdout and "60 Archon bookkeeping files" in r.stdout


def test_run_id_prefix_is_enough(home):
    assert "Pick a name?" in run(home, "--run", "bbb").stdout


def test_unknown_project_names_what_exists(home):
    other = home["repo"].parent / "nothere"
    other.mkdir()
    r = run(home, "--repo", str(other))
    assert r.returncode == 2 and "proj" in r.stdout + r.stderr


def test_output_is_capped(home):
    assert len(run(home).stdout.splitlines()) <= 110
    assert len(run(home, "--run", "aaa").stdout.splitlines()) <= 110


def test_odd_state_shapes_do_not_crash(home):
    import json
    st = home["archon"] / "workspaces" / "_folder" / "proj" / "state" / "coding-loop" / "phase-07" / "state.json"
    st.write_text(json.dumps({"phase": "07", "state": "X", "failures": {"a": 1}, "suite_runs": {"count": 1, "log": "text"},
                              "findings": "none", "history": "h", "clarification": "a plain question?"}))
    r = run(home)
    assert r.returncode == 0 and "a plain question?" in r.stdout
    st.write_text("{not json")
    assert run(home).returncode == 0


def test_it_never_writes(home):
    before = sorted(p for p in home["archon"].rglob("*"))
    run(home)
    run(home, "--run", "aaa111")
    assert sorted(p for p in home["archon"].rglob("*")) == before
