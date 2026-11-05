from kbp import build
from kbp.paths import ROOT


def test_module_closure_follows_imports():
    names = {p.name for p in build.module_closure("kbp.analytics.bias_board")}
    assert {"bias_board.py", "movement.py", "waivers.py", "season.py", "league.py", "edge_lab.py"} <= names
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
