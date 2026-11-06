import json
import os

import pytest

from kbp.ingest.schema import StateError, validate_state
from kbp.ingest.state_io import build_empty_state, load_state, save_state


def test_real_state_validates(state):
    validate_state(state)


def test_empty_state_validates():
    validate_state(build_empty_state())


def test_bad_pool_is_rejected(mutable_state):
    mutable_state["claim_pairs"][0]["pool"] = "free"
    with pytest.raises(StateError, match="pool"):
        validate_state(mutable_state)


def test_elapsed_gw_must_match_standings(mutable_state):
    mutable_state["meta"]["elapsed_gw"] -= 1
    with pytest.raises(StateError, match="elapsed_gw"):
        validate_state(mutable_state)


def test_save_is_atomic_and_keeps_previous(tmp_path, state):
    p = tmp_path / "s.json"
    save_state(state, p)
    save_state(state, p)
    assert (tmp_path / "s.json.prev").exists()
    assert load_state(json_path=p)["meta"]["elapsed_gw"] == state["meta"]["elapsed_gw"]


def test_bad_state_never_replaces_a_good_file(tmp_path, state, mutable_state):
    p = tmp_path / "s.json"
    save_state(state, p)
    before = p.read_bytes()
    mutable_state["claim_pairs"][0]["pool"] = "nope"
    with pytest.raises(StateError):
        save_state(mutable_state, p)
    assert p.read_bytes() == before
    assert [f for f in os.listdir(tmp_path) if f.endswith(".tmp")] == []


def test_corrupt_json_fails_to_load(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"meta": ')
    with pytest.raises(json.JSONDecodeError):
        load_state(json_path=p)


def test_current_index_leaves_the_draft_day_index_untouched(state):
    import copy

    from kbp.domain import players as dplayers
    from kbp.ingest import state_io

    draft = state_io.build_players_index()
    before = copy.deepcopy(draft)
    now = dplayers.current_index(draft, state)
    assert draft == before  # the original drafter and bid stay recoverable
    assert now is not draft and now != draft  # and the season's claims did change the current one


def test_load_from_text_and_with_no_source(state):
    assert load_state(json_text=json.dumps(state))["meta"] == state["meta"]
    assert load_state()["player_weeks"] == []  # nothing given: a fresh, empty season


def test_a_failed_write_cleans_up_its_temp_file(tmp_path, state, monkeypatch):
    def boom(*_):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        save_state(state, tmp_path / "s.json")
    assert os.listdir(tmp_path) == []


def test_duplicate_or_malformed_week_labels_are_rejected(mutable_state):
    import copy

    dup = copy.deepcopy(mutable_state)
    dup["player_weeks"].append(copy.deepcopy(dup["player_weeks"][0]))
    with pytest.raises(StateError, match="duplicate labels"):
        validate_state(dup)
    bad = copy.deepcopy(mutable_state)
    bad["player_weeks"][0]["label"] = "week one"
    with pytest.raises(StateError):
        validate_state(bad)
    skew = copy.deepcopy(mutable_state)
    skew["meta"]["weeks_loaded"] = skew["meta"]["weeks_loaded"][:-1]
    with pytest.raises(StateError, match="weeks_loaded"):
        validate_state(skew)
