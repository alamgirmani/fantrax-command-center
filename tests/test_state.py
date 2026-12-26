import copy
import json
import os

import pytest

from kbp.ingest import csv_parsers, state_io
from kbp.ingest.schema import StateError, validate_state
from kbp.ingest.state_io import build_empty_state, load_state, save_state


def test_the_real_and_the_empty_state_are_valid(state):
    # real state validates
    validate_state(state)

    # empty state validates
    validate_state(build_empty_state())

    # load from text and with no source
    assert load_state(json_text=json.dumps(state))["meta"] == state["meta"]
    assert load_state()["player_weeks"] == []  # nothing given: a fresh, empty season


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
    p.write_text('{"meta": ', encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        load_state(json_path=p)


def test_current_index_leaves_the_draft_day_index_untouched(lg, state):
    import copy

    from kbp.domain import players as dplayers
    from kbp.ingest import state_io

    draft = state_io.build_players_index(lg)
    before = copy.deepcopy(draft)
    now = dplayers.current_index(draft, state)
    assert draft == before  # the original drafter and bid stay recoverable
    assert now is not draft and now != draft  # and the season's claims did change the current one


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


def test_matchup_scores_follow_the_standings_when_the_two_disagree(mutable_state):
    row = mutable_state["matchups"]["GW4"][0]
    truth = (row["awayFPts"], row["homeFPts"])
    row["awayFPts"], row["homeFPts"] = truth[0] + 2.5, truth[1] - 1.0
    notes = state_io.reconcile_matchups_with_standings(mutable_state)
    assert len(notes) == 2 and all(n.startswith("GW4 ") for n in notes)
    assert (row["awayFPts"], row["homeFPts"]) == truth
    assert state_io.reconcile_matchups_with_standings(mutable_state) == []  # idempotent


def test_fantraxs_final_record_stands_against_the_standings(mutable_state):
    """GW4 has a snapshot on either side, so the standings would correct it: only its final record stops them (ADR
    0013)."""
    row = mutable_state["matchups"]["GW4"][0]
    row["awayFPts"] += 1.0
    official = copy.deepcopy(mutable_state["matchups"]["GW4"])
    mutable_state["provenance"]["matchups"]["GW4"] = {"kind": "api_final", "file": "final_matchups_gw4.json"}
    assert state_io.reconcile_matchups_with_standings(mutable_state) == []
    assert mutable_state["matchups"]["GW4"] == official
    mutable_state["provenance"]["matchups"]["GW4"]["kind"] = "api_pull"
    assert state_io.reconcile_matchups_with_standings(mutable_state) != []


def test_a_changed_score_recomputes_the_result(mutable_state):
    row = mutable_state["matchups"]["GW4"][0]
    row["awayFPts"], row["homeFPts"] = 0.0, 999.0
    row["awayResult"] = row["homeResult"] = "D"
    state_io.reconcile_matchups_with_standings(mutable_state)
    assert (row["awayResult"], row["homeResult"]) == csv_parsers.matchup_results(row["awayFPts"], row["homeFPts"])


def test_weeks_without_a_pair_of_snapshots_are_left_alone(mutable_state):
    mutable_state["standings_weeks"] = [w for w in mutable_state["standings_weeks"] if w["label"] != "GW3"]
    mutable_state["matchups"]["GW4"][0]["awayFPts"] += 7
    mutable_state["matchups"]["GW3"][0]["awayFPts"] += 7
    assert state_io.reconcile_matchups_with_standings(mutable_state) == []


def test_rebuilt_lineups_are_stored_sorted_per_manager(mutable_state):
    state_io.ingest_rebuilt_lineups(mutable_state, "GW3", {"Emperors United": ({"b", "a", "c"}, ["c", "a"])})
    assert mutable_state["team_rosters"]["GW3"]["Emperors United"] == ["a", "b", "c"]
    assert mutable_state["starting_xi"]["GW3"]["Emperors United"] == ["a", "c"]
    assert mutable_state["starting_xi_unmatched"]["GW3"]["Emperors United"] == []
