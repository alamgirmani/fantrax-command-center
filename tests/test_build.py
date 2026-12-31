import json
import os
import re
import sys
from pathlib import Path

import pytest

from kbp import build
from kbp.paths import ROOT
from kbp.render import command_center


def test_the_targets_are_listed_in_dependency_order_with_their_inputs():
    # module closure follows imports
    names = {p.name for p in build.module_closure("kbp.analytics.behaviour_board")}
    assert {
        "behaviour_board.py",
        "science.py",
        "history_science.py",
        "waivers.py",
        "claims.py",
        "season.py",
        "league.py",
    } <= names
    assert "wire_board.py" not in names  # another board's code is not an input here

    # a tab depends on its boards not their code
    tab = next(t for t in build.targets() if t.name == "tab:swot_behavior")
    assert tab.after == ["data:scorecard", "data:edge_lab", "data:edge_form", "data:player_science"]
    names = {p.name for p in build.module_closure(tab.module)}
    assert "swot_behavior.py" in names and not {"edge_lab.py", "behaviour_board.py"} & names

    # every tab target declares state as input
    for t in build.targets():
        if t.name.startswith("tab:") or t.name.startswith("data:"):
            assert build.STATE_REL in t.data and "requirements.lock" in t.data
        if t.name.startswith("data:"):  # and the code that picks a board's inputs and loads them
            assert {"boards.py", "loaders.py", "season.py"} <= {p.name for p in build.code_files(t)}, t.name

    # the target graph is acyclic and listed in dependency order
    seen = set()
    for t in build.targets():
        assert set(t.after) <= seen, f"{t.name} consumes {set(t.after) - seen}, which is not built before it"
        seen.add(t.name)


def test_a_changed_file_changes_the_hash(tmp_path, monkeypatch):
    f = ROOT / "config" / "league.yaml"
    before = build.hash_inputs([f])
    assert build.hash_inputs([f]) == before  # stable
    monkeypatch.setattr(build, "sha256_file", lambda p: "different")
    assert build.hash_inputs([f]) != before


def test_a_file_is_read_again_once_it_has_changed(tmp_path):
    """Its digest and its imports are kept for each version; one just written is not yet trusted to be the last."""
    f, old = tmp_path / "m.py", 1_700_000_000
    told = []
    for text, at in (
        ("import kbp.cli", old),
        ("import kbp.cli", old),
        ("import kbp.dem", old + 1),
        ("import kbp.sim", None),
    ):
        f.write_text(text, encoding="utf-8")
        if at:
            os.utime(f, (at, at))
        told.append((build.sha256_file(f), build._imports_of(f)))
    assert told[0] == told[1] and [names for _, names in told[1:]] == [("kbp.cli",), ("kbp.dem",), ("kbp.sim",)]
    assert [digest for digest, _ in told] == [build.hashlib.sha256(f"import kbp.{m}".encode()).hexdigest()
                                              for m in ("cli", "cli", "dem", "sim")]  # fmt: skip
    for text in ("import kbp.one", "import kbp.two"):  # as long as each other, one right after the other
        f.write_text(text, encoding="utf-8")
        assert build._imports_of(f) == (text.removeprefix("import "),)
        assert build.sha256_file(f) == build.hashlib.sha256(text.encode()).hexdigest()


def test_write_atomic_leaves_no_temp_file(tmp_path):
    build.write_atomic(tmp_path / "a" / "x.json", "{}")
    assert [p.name for p in (tmp_path / "a").iterdir()] == ["x.json"]


# ---- the full build itself, run on the frozen season in a temp root ----


def _quiet(*_):
    return None


def _code_run(work):
    """The kbp files whose functions run while `work` does."""
    seen, watch = set(), sys.monitoring
    tool = next(i for i in range(6) if watch.get_tool(i) is None)

    def started(code, _offset):
        if code.co_name != "<module>":
            seen.add(Path(code.co_filename))
        return watch.DISABLE  # once is enough

    watch.use_tool_id(tool, "kbp-code-run")
    watch.register_callback(tool, watch.events.PY_START, started)
    watch.set_events(tool, watch.events.PY_START)
    watch.restart_events()  # what an earlier card switched off counts again
    try:
        work()
    finally:
        watch.set_events(tool, 0)
        watch.free_tool_id(tool)
    return {p for p in seen if p.suffix == ".py" and build.SRC in p.parents}


def test_no_card_runs_code_it_does_not_watch(monkeypatch):
    """What it runs and does not watch could change without the card being rebuilt. Builds every card, for the tests
    below too."""
    real, unwatched = build._build_one, {}
    around = {build.SRC / "kbp" / name for name in ("build.py", "read_guard.py")}  # they run the cards

    def recorded(t, consumed):
        ran = _code_run(lambda: real(t, consumed))
        assert ran > around, t.name
        if missed := ran - around - set(build.code_files(t)):
            unwatched[t.name] = sorted(p.name for p in missed)

    monkeypatch.setattr(build, "_build_one", recorded)
    assert "built" in build.build_targets(log=_quiet, force=True).values() and unwatched == {}


def test_a_board_watches_what_its_function_uses_and_no_more(monkeypatch):
    changed, boards = build.SRC / "kbp" / "analytics" / "auction_base.py", build.targets()[: len(build.BOARDS)]
    watching = {t.name.removeprefix("data:") for t in boards if changed in build.code_files(t)}
    assert watching == {"auction_why", "auction_prices", "auction_reports", "auction_sim"}
    # which is through a helper of kbp.boards alone for auction_why: a change there has it built again
    why, real = next(t for t in boards if t.name == "data:auction_why"), build.sha256_file
    assert changed not in build.module_closure(why.module)
    before = build.target_hash(why, {})
    monkeypatch.setattr(build, "sha256_file", lambda p: "changed" if p == changed else real(p))
    assert build.target_hash(why, {}) != before


def test_an_unchanged_card_is_skipped_and_force_rebuilds_every_one(monkeypatch):
    build.build_targets(log=_quiet)
    assert set(build.build_targets(log=_quiet).values()) == {"skipped"}
    ts = build.targets()
    for t in ts:
        t.fn = lambda out=t.out: out.read_text(encoding="utf-8")  # what it built before: only the choice is tested here
    monkeypatch.setattr(build, "targets", lambda: ts)
    assert set(build.build_targets(log=_quiet, force=True).values()) == {"built"}


def test_the_built_shell_is_whole_stamped_and_passes_the_guards():
    from kbp.guards import _waiting, check_guards

    build.build_targets(log=_quiet)
    for t in build.targets():
        assert t.out.exists(), t.name
    manifest = build.stamp_shell()
    html = build.SHELL_PATH.read_text(encoding="utf-8")
    assert build.BUILD_STAMP_TOKEN not in html and check_guards(html, waits=True)
    assert _waiting(html) == {"This week’s five ties"}  # the frozen inputs have no finished gameweek's lineups
    assert manifest["through_gw"] in range(1, 40) and f"data through GW{manifest['through_gw']}" in html
    assert build.MANIFEST.exists() and build.stamp_shell()["built_at"] == manifest["built_at"]  # nothing changed since


def test_the_built_page_is_accessible_and_has_no_dead_hooks():
    page = build.SHELL_PATH.read_text(encoding="utf-8")  # the one the test above built
    # tabs follow the aria tab pattern
    buttons = re.findall(r'<button class="main-tab-btn"[^>]*>', page)
    assert len(buttons) == len(command_center.NAV_TABS)
    assert 'role="tablist"' in page
    for b in buttons:
        key = re.search(r'data-tab="(\w+)"', b).group(1)
        assert 'role="tab"' in b and f'id="tabbtn-{key}"' in b and f'aria-controls="tab-{key}"' in b
        assert 'aria-selected="false"' in b  # the script selects the landing tab
        panel = re.search(rf'<section id="tab-{key}"[^>]*>', page).group(0)
        assert 'role="tabpanel"' in panel and f'aria-labelledby="tabbtn-{key}"' in panel

    # tabs are keyboard navigable
    for key in ("ArrowRight", "ArrowLeft", "Home", "End"):
        assert f"'{key}'" in page

    # theme button names the mode it switches to from the real theme
    assert '<button class="btn" id="ccThemeToggle" type="button" aria-pressed="false"></button>' in page
    assert "prefers-color-scheme: dark" in page  # the label follows the system theme, not a fixed string
    assert "syncToggle()" in page

    # no empty tab init hooks remain
    assert "initTab_" not in page and "INIT_FN" not in page


def test_only_what_changed_is_rebuilt_and_leftovers_go():
    build.build_targets(log=_quiet)
    extra = ROOT / "data" / "forecasts" / "a_new_week.json"
    extra.parent.mkdir(parents=True, exist_ok=True)
    extra.write_text("{}", encoding="utf-8")
    try:
        result = build.build_targets(log=_quiet)
    finally:
        extra.unlink()
    assert {n for n, v in result.items() if v == "built"} == {
        "data:forecast_record",
        "data:scorecard",
        "tab:next_opponent",
        "tab:swot_behavior",
        "shell",
    }
    (build.DATA_OUT / "edge_lab.json").unlink()  # lost, though its stamp still matches
    leftover, stamp = build.DATA_OUT / "a_card_no_longer_built.json", build.STAMPS / "data_gone.sha"
    build.write_atomic(leftover, "{}")
    build.write_atomic(stamp, "x")
    lines: list[str] = []
    assert build.build_targets(log=lines.append)["data:edge_lab"] == "built"
    assert not leftover.exists() and not stamp.exists()
    assert "  removed data/a_card_no_longer_built.json: no current card produces it" in lines


def test_a_card_that_reads_an_undeclared_file_fails_the_build_and_leaves_no_stamp(monkeypatch):
    from kbp import read_guard

    build.build_targets(log=_quiet)
    real, sneaky = build.targets, ROOT / "data" / "undeclared.csv"
    sneaky.write_text("x", encoding="utf-8")

    def with_a_sneaky_board():
        ts = real()
        t = next(t for t in ts if t.name == "data:edge_lab")
        t.fn = lambda: sneaky.read_text(encoding="utf-8") and "{}"
        return ts

    monkeypatch.setattr(build, "targets", with_a_sneaky_board)
    (build.DATA_OUT / "edge_lab.json").unlink()  # so that it is built again
    with pytest.raises(read_guard.UndeclaredRead):
        build.build_targets(log=_quiet)
    assert not (build.STAMPS / "data_edge_lab.sha").exists()
    monkeypatch.setattr(build, "_fresh_state", lambda log, force=False: True)
    lines: list[str] = []
    assert build.run(tests=False, verify_browser=False, log=lines.append) is False
    sneaky.unlink()
    assert any("build FAILED: data:edge_lab read files it does not declare: data/undeclared.csv" in x for x in lines)


def test_a_finished_gameweek_without_stat_exports_is_a_problem(tmp_path):
    assert build.finished_gw(tmp_path) is None
    for n in (1, 9, 10):
        (tmp_path / f"final_matchups_gw{n}_2026-12-04.json").write_text("{}", encoding="utf-8")
    assert build.finished_gw(tmp_path) == 10
    assert build.missing_week_problem(10, 10) is None and build.missing_week_problem(10, None) is None
    problem = build.missing_week_problem(9, 10)
    assert problem is not None and "GW10 is finished" in problem and "data/raw/2026-27/gw10/" in problem


def test_freshness_names_a_finished_week_and_a_played_lock(monkeypatch):
    monkeypatch.setattr(build, "finished_gw", lambda: 10)
    monkeypatch.setattr(build.loaders, "roster_lock_gw", lambda: 9)
    problems = build.freshness_problems(9)
    assert len(problems) == 2 and "GW10 is finished" in problems[0] and "rosters_gw10" in problems[1]
    monkeypatch.setattr(build, "finished_gw", lambda: 9)
    monkeypatch.setattr(build.loaders, "roster_lock_gw", lambda: 10)
    assert build.freshness_problems(9) == []


def test_the_state_is_folded_from_checkpoints_and_force_drops_them(monkeypatch, state):
    import copy

    from kbp import replay
    from kbp.ingest.state_io import load_state

    replayed = copy.deepcopy(state)
    replayed["meta"]["last_updated"] = "replayed"  # mark it, to see that the replay is what gets saved
    frozen = build.STATE_PATH.read_bytes()
    asked = []

    def fake(lg, **kw):
        asked.append(kw)
        return replay.Replay(replayed, replayed=["GW8", "GW9"], resumed_from="GW8", folded=["GW9"])

    monkeypatch.setattr(replay, "replay", fake)
    lines: list[str] = []
    assert build.rebuild_state(log=lines.append) == state["meta"]["elapsed_gw"]
    assert asked[0]["checkpoints"] == build.CHECKPOINTS and asked[0]["seed"] == build.fold_seed()
    assert lines == ["  state: 2 week(s), from the GW8 checkpoint; folded GW9"]
    assert load_state(json_path=build.STATE_PATH)["meta"]["last_updated"] == "replayed"
    build.CHECKPOINTS.mkdir(parents=True, exist_ok=True)
    build.rebuild_state(log=_quiet, force=True)
    assert not build.CHECKPOINTS.exists()
    build.STATE_PATH.write_bytes(frozen)  # to the byte: every card watches it, and the tests below reuse the cards


def test_verify_passes_the_built_shell_and_reports_each_failure(tmp_path):
    from kbp import verify

    page = tmp_path / "good.html"
    page.write_text(
        "<html><body>" + "<button role=tab>t</button>" * verify.MIN_TABS + "</body></html>", encoding="utf-8"
    )
    lines: list[str] = []
    assert verify.verify(page, log=lines.append)
    assert f"PASS: {verify.MIN_TABS} tabs" in lines[-1]

    # what only goes wrong for one manager is found too
    page = tmp_path / "one.html"
    choose = '<select id="ccViewer"><option value="">Choose</option><option>A</option><option>B</option></select>'
    only_b = "<script>ccViewer.onchange = () => { if (ccViewer.value === 'B') throw new Error('not for B'); }</script>"
    page.write_text(
        f"<html><body>{choose}{'<button role=tab>t</button>' * verify.MIN_TABS}{only_b}</body></html>", encoding="utf-8"
    )
    assert not verify.verify(page, log=lines.append)
    assert any("not for B" in line for line in lines)

    page = tmp_path / "broken.html"
    page.write_text(
        "<html><body><button role=tab>one</button><script>throw new Error('boom')</script></body></html>",
        encoding="utf-8",
    )
    lines.clear()
    assert not verify.verify(page, log=lines.append)
    assert f"expected {verify.MIN_TABS} nav tabs, found 1" in lines[0]

    page.write_text(
        "<html><body>"
        + "<button role=tab>t</button>" * verify.MIN_TABS
        + "<script>throw new Error('boom')</script></body></html>",
        encoding="utf-8",
    )
    lines.clear()
    assert not verify.verify(page, log=lines.append)
    assert any("boom" in line for line in lines)

    # and what goes wrong a little after the last click
    late = "<script>onclick = () => setTimeout(() => { throw new Error('too late'); }, 150)</script>"
    page.write_text(
        f"<html><body>{'<button role=tab>t</button>' * verify.MIN_TABS}{late}</body></html>", encoding="utf-8"
    )
    assert not verify.verify(page, log=lines.append)
    assert any("too late" in line for line in lines)


def _fast_run(log=print):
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
    monkeypatch.setattr(build, "working_tree_changes", list)
    monkeypatch.setattr(build, "run", _fast_run)
    assert build.release(log=lambda *_: None) is True
    html = build.RELEASE_PATH.read_text(encoding="utf-8")
    assert html.startswith("<title>Season Command Center</title>")
    assert "<html" not in html and "<body" not in html and "<!DOCTYPE" not in html


def test_release_refuses_when_the_manifest_reports_a_dirty_tree(monkeypatch):
    monkeypatch.setattr(build, "working_tree_changes", list)

    def dirty_run(log=print):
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


def test_run_checks_the_browser_on_every_build(monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(build, "_fresh_state", lambda log, force=False: True)
    monkeypatch.setattr(build, "build_targets", lambda **_: {})
    monkeypatch.setattr(build, "stamp_shell", lambda: MANIFEST)
    monkeypatch.setattr(build, "check_guards", lambda html, log=print, waits=False: True)
    monkeypatch.setattr(build, "verify", lambda path: seen.append("browser") or True)
    build.write_atomic(build.SHELL_PATH, "<html></html>")
    assert build.run(tests=False, log=lambda *_: None) is True
    assert build.run(tests=False, log=lambda *_: None) is True
    assert seen == ["browser", "browser"]
    monkeypatch.setattr(build, "verify", lambda path: False)
    lines: list[str] = []
    assert build.run(force=True, tests=False, log=lines.append) is False
    assert lines[-1].startswith("=== build FAILED verification")


def test_a_missing_or_old_lineup_is_flagged():
    # a roster lock for a played gameweek is flagged
    assert build.stale_lock_warning(None, 12) is None
    assert build.stale_lock_warning(13, 12) is None  # the lock for the coming week: current
    warning = build.stale_lock_warning(10, 12)
    assert warning is not None and "GW10" in warning and "rosters_gw13" in warning

    # a lineup log short of the last gameweek played warns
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


def test_a_replay_gap_or_stale_input_refuses_the_build_and_deletes_old_cards(monkeypatch):
    from kbp import replay

    build.build_targets(log=lambda *_: None)
    real = replay.replay

    def gap(lg, **kw):
        r = real(lg, through=1)
        r.stopped_at, r.reason = "GW2", "no raw folder"
        return r

    monkeypatch.setattr(replay, "replay", gap)
    monkeypatch.setattr(build, "build_targets", lambda **_: pytest.fail("must not build on stale inputs"))
    lines: list[str] = []
    assert build.run(tests=False, verify_browser=False, log=lines.append) is False
    assert any("REFUSED: stale or broken inputs" in line for line in lines) and any(
        "stopped at GW2" in line for line in lines
    )
    assert not build.DATA_OUT.exists() and not build.SHELL_PATH.exists()
    monkeypatch.setattr(build, "rebuild_state", lambda log=print, force=False: 9)
    monkeypatch.setattr(build, "freshness_problems", lambda through: ["GW10 is finished"])
    lines.clear()
    assert build.run(tests=False, verify_browser=False, log=lines.append) is False
    assert "    GW10 is finished" in lines


def test_a_state_that_does_not_add_up_refuses_the_build_and_is_not_stored(monkeypatch, mutable_state, state):
    from kbp import replay

    assert build.broken_checks(state) == []
    mutable_state["claim_pairs"][0]["addPid"] = None
    monkeypatch.setattr(replay, "replay", lambda lg, **_: replay.Replay(mutable_state))
    monkeypatch.setattr(build, "clean_outputs", lambda: None)
    monkeypatch.setattr(
        build, "build_targets", lambda **_: pytest.fail("must not build on a state that does not add up")
    )
    stored, lines = build.STATE_PATH.read_bytes(), []
    assert build.run(tests=False, verify_browser=False, log=lines.append) is False
    assert any(line.startswith("    every_logged_player_resolves_to_an_id: ") for line in lines)
    assert build.STATE_PATH.read_bytes() == stored
