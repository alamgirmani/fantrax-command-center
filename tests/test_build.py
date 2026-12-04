import json

import pytest

from kbp import build
from kbp.paths import ROOT


def test_module_closure_follows_imports():
    names = {p.name for p in build.module_closure("kbp.analytics.bias_board")}
    assert {
        "bias_board.py",
        "timeline.py",
        "flips.py",
        "waivers.py",
        "season.py",
        "league.py",
        "edge_lab.py",
        "edge_core.py",
    } <= names
    assert "wire_board.py" not in names  # another board's code is not an input here


def test_a_tab_depends_on_its_boards_not_their_code():
    tab = next(t for t in build.targets() if t.name == "tab:swot_behavior")
    assert tab.after == ["data:edge_lab", "data:edge_form"]
    names = {p.name for p in build.module_closure(tab.module)}
    assert "swot_behavior.py" in names and "edge_lab.py" in names  # imported for its wording note
    assert "bias_board.py" not in names


def test_a_changed_file_changes_the_hash(tmp_path, monkeypatch):
    f = ROOT / "config" / "league.yaml"
    before = build.hash_inputs([f])
    assert build.hash_inputs([f]) == before  # stable
    monkeypatch.setattr(build, "sha256_file", lambda p: "different")
    assert build.hash_inputs([f]) != before


def test_every_tab_target_declares_state_as_input():
    for t in build.targets():
        if t.name.startswith("tab:") or t.name.startswith("data:"):
            assert build.STATE_REL in t.data


def test_write_atomic_leaves_no_temp_file(tmp_path):
    build.write_atomic(tmp_path / "a" / "x.json", "{}")
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["x.json"]


# ---- the incremental build itself, run on the frozen season in a temp root ----


def _status(result):
    return {k: v for k, v in result.items() if v == "built"}


def test_second_build_rebuilds_nothing_and_a_wire_change_rebuilds_only_its_dependents():
    quiet = lambda *_: None  # noqa: E731
    first = build.build_targets(force=True, log=quiet)
    assert set(first.values()) == {"built"}
    assert set(build.build_targets(log=quiet).values()) == {"up to date"}

    wire = build.ROOT / "data/raw/2026-27/api/wire_status_2026-11-03.json"
    original = wire.read_text(encoding="utf-8")
    try:
        wire.write_text(original + " ", encoding="utf-8")
        rebuilt = set(_status(build.build_targets(log=quiet)))
    finally:
        wire.write_text(original, encoding="utf-8")
    assert rebuilt == {  # the wire pull feeds the wire board and the next-opponent report, and the tabs that show them
        "data:wire_board",
        "tab:fairvalue_efficiency",
        "data:next_opponent",
        "tab:next_opponent",
        "shell",
    }


def test_every_target_writes_its_output():
    build.build_targets(log=lambda *_: None)
    for t in build.targets():
        assert t.out.exists(), t.name


def test_stamp_shell_writes_a_footer_and_a_manifest_and_leaves_no_token():
    build.build_targets(log=lambda *_: None)
    manifest = build.stamp_shell()
    html = build.SHELL_PATH.read_text(encoding="utf-8")
    assert build.BUILD_STAMP_TOKEN not in html
    assert manifest["through_gw"] in range(1, 40) and f"data through GW{manifest['through_gw']}" in html
    assert build.MANIFEST.exists()


def test_manifest_keeps_its_build_time_when_nothing_changed():
    build.build_targets(log=lambda *_: None)
    first = build.stamp_shell()
    assert build.stamp_shell()["built_at"] == first["built_at"]


def test_the_built_shell_passes_the_guards():
    from kbp.guards import check_guards

    build.build_targets(log=lambda *_: None)
    build.stamp_shell()
    assert check_guards(build.SHELL_PATH.read_text(encoding="utf-8"))


def _fast_run(force=False, log=print):
    build.build_targets(log=log)
    build.stamp_shell()
    return True


def test_release_is_refused_while_anything_is_uncommitted(monkeypatch):
    monkeypatch.setattr(build, "working_tree_changes", lambda: [" M src/kbp/analytics/edge_lab.py", "?? new.py"])
    monkeypatch.setattr(build, "run", lambda **_: pytest.fail("must not build a page it will not release"))
    lines = []
    assert build.release(log=lines.append) is False
    assert any("REFUSED" in line for line in lines) and any("edge_lab.py" in line for line in lines)


def test_release_from_a_clean_tree_writes_the_publishable_fragment(monkeypatch):
    monkeypatch.setattr(build, "working_tree_changes", lambda: [])
    monkeypatch.setattr(build, "run", _fast_run)
    assert build.release(log=lambda *_: None) is True
    html = build.RELEASE_PATH.read_text(encoding="utf-8")
    assert html.startswith("<title>Season Command Center</title>")
    assert "<html" not in html and "<body" not in html and "<!DOCTYPE" not in html


def test_release_refuses_when_the_manifest_reports_a_dirty_tree(monkeypatch):
    monkeypatch.setattr(build, "working_tree_changes", lambda: [])

    def dirty_run(force=False, log=print):
        build.build_targets(log=log)
        m = build.stamp_shell()
        m["git_dirty"] = True
        build.write_atomic(build.MANIFEST, json.dumps(m))
        return True

    monkeypatch.setattr(build, "run", dirty_run)
    assert build.release(log=lambda *_: None) is False


def test_the_footer_says_so_when_the_tree_was_dirty():
    m = {"built_at": "2026-11-05T00:00:00Z", "git_commit": "abc1234", "git_dirty": True, "through_gw": 9, "inputs": {}}
    assert "(uncommitted changes)" in build.footer_line(m)
    assert "(uncommitted changes)" not in build.footer_line({**m, "git_dirty": False})


def test_the_target_graph_is_acyclic_and_listed_in_dependency_order():
    seen = set()
    for t in build.targets():
        assert set(t.after) <= seen, f"{t.name} consumes {set(t.after) - seen}, which is not built before it"
        seen.add(t.name)


MANIFEST: build.Manifest = {
    "git_commit": "abc1234",
    "git_dirty": False,
    "through_gw": 9,
    "inputs": {},
    "config_hash": "",
    "built_at": "2026-11-06T00:00:00Z",
}


def test_a_failed_write_leaves_neither_the_target_nor_a_temp_file(tmp_path, monkeypatch):
    def boom(*_):
        raise OSError("disk full")

    monkeypatch.setattr(build.os, "replace", boom)
    with pytest.raises(OSError):
        build.write_atomic(tmp_path / "out.txt", "text")
    assert list(tmp_path.iterdir()) == []


def test_git_failures_read_as_unknown_not_as_a_clean_tree(monkeypatch):
    def no_git(*_, **__):
        raise OSError("git not installed")

    monkeypatch.setattr(build.subprocess, "check_output", no_git)
    assert build._git("status") is None
    with pytest.raises(RuntimeError, match="refusing to guess"):
        build.working_tree_changes()


def test_run_tests_reports_the_test_suite_exit_status(monkeypatch, tmp_path):
    (tmp_path / "tests").mkdir()
    monkeypatch.setattr(build, "ROOT", tmp_path)

    class Done:
        def __init__(self, code):
            self.returncode = code

    lines: list[str] = []
    monkeypatch.setattr(build.subprocess, "run", lambda *a, **k: Done(0))
    assert build.run_tests(lines.append) is True
    monkeypatch.setattr(build.subprocess, "run", lambda *a, **k: Done(1))
    (tmp_path / "tests" / "test_new.py").write_text("def test_x(): pass\n", encoding="utf-8")  # the tests changed
    assert build.run_tests(lines.append) is False
    assert lines == ["  pytest", "  pytest"]


def test_a_passing_suite_is_not_rerun_until_code_tests_or_dependencies_change(monkeypatch, tmp_path):
    (tmp_path / "tests").mkdir()
    monkeypatch.setattr(build, "ROOT", tmp_path)
    runs: list[int] = []

    class Done:
        returncode = 0

    monkeypatch.setattr(build.subprocess, "run", lambda *a, **k: runs.append(1) or Done())
    lines: list[str] = []
    assert build.run_tests(lines.append) and build.run_tests(lines.append)
    assert len(runs) == 1 and "skipped" in lines[-1]
    assert build.run_tests(lines.append, force=True) and len(runs) == 2  # --force always runs them
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    assert build.run_tests(lines.append) and len(runs) == 3  # a dependency change invalidates the pass


def test_a_failing_test_suite_stops_the_build_before_anything_is_built(monkeypatch):
    monkeypatch.setattr(build, "run_tests", lambda log=print, force=False: False)
    monkeypatch.setattr(build, "build_targets", lambda **_: pytest.fail("must not build after failing tests"))
    lines: list[str] = []
    assert build.run(log=lines.append) is False
    assert "=== tests FAILED; nothing built ===" in lines


def test_run_checks_the_browser_only_when_the_page_changed_or_was_forced(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(build, "build_targets", lambda **_: {})
    monkeypatch.setattr(build, "stamp_shell", lambda: MANIFEST)
    monkeypatch.setattr(build, "check_guards", lambda html, log=print: True)
    monkeypatch.setattr(build, "verify", lambda path: seen.append("browser") or True)
    build.write_atomic(build.SHELL_PATH, "<html></html>")
    assert build.run(tests=False, log=lambda *_: None) is True
    assert seen == []  # nothing changed on disk: no browser launch
    assert build.run(force=True, tests=False, log=lambda *_: None) is True
    assert seen == ["browser"]
    monkeypatch.setattr(build, "verify", lambda path: False)
    lines: list[str] = []
    assert build.run(force=True, tests=False, log=lines.append) is False
    assert lines[-1].startswith("=== build FAILED verification")


def test_a_roster_lock_for_a_played_gameweek_is_flagged():
    assert build.stale_lock_warning(None, 12) is None
    assert build.stale_lock_warning(13, 12) is None  # the lock for the coming week: current
    warning = build.stale_lock_warning(10, 12)
    assert warning is not None and "GW10" in warning and "rosters_gw13" in warning


def test_a_lineup_log_short_of_the_last_gameweek_played_warns():
    assert build.stale_lineup_log_warning(13, 13) is None
    assert build.stale_lineup_log_warning(14, 13) is None  # edits for the coming week are already in
    short = build.stale_lineup_log_warning(11, 13)
    assert short is not None and "only reaches GW11" in short and "gw13/lineup_log_cumulative.csv" in short
    missing = build.stale_lineup_log_warning(None, 13)
    assert missing is not None and "is missing" in missing


def test_the_lineup_log_reach_is_its_newest_gameweek(tmp_path, monkeypatch):
    from kbp import replay

    log = tmp_path / "gw09" / "lineup_log_cumulative.csv"
    log.parent.mkdir()
    log.write_text(
        '"Player","Team","Position","Team","From","To","Date (CET)","Gameweek"\n'
        '"A","ARS","M","Emperors United","Bench","Active","Mon Sep 14, 2026, 9:00AM","7"\n'
        '"B","ARS","M","Emperors United","Active","Bench","Mon Sep 21, 2026, 9:00AM","8"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(replay, "find_lineup_log", lambda: log)
    assert build.lineup_log_reach() == 8
    monkeypatch.setattr(replay, "find_lineup_log", lambda: None)
    assert build.lineup_log_reach() is None
