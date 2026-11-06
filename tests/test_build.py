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
    original = wire.read_text()
    try:
        wire.write_text(original + " ")
        rebuilt = set(_status(build.build_targets(log=quiet)))
    finally:
        wire.write_text(original)
    assert rebuilt == {"data:wire_board", "tab:fairvalue_efficiency", "shell"}


def test_every_target_writes_its_output():
    build.build_targets(log=lambda *_: None)
    for t in build.targets():
        assert t.out.exists(), t.name


def test_stamp_shell_writes_a_footer_and_a_manifest_and_leaves_no_token():
    build.build_targets(log=lambda *_: None)
    manifest = build.stamp_shell()
    html = build.SHELL_PATH.read_text()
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
    assert check_guards(build.SHELL_PATH.read_text())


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
    html = build.RELEASE_PATH.read_text()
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
