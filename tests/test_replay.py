"""Replay: rebuild the state from raw exports, stop honestly at gaps, and say what differs from the live state."""

import copy
import shutil

import pytest

from kbp import replay
from kbp.ingest import loaders
from kbp.paths import RAW_SEASON


@pytest.fixture
def raw(tmp_path):
    """A raw folder whose only week is the fixture's GW9 export, presented as GW1 so the replay can start."""
    d = tmp_path / "raw"
    shutil.copytree(RAW_SEASON / "gw09", d / "gw01")
    return d


def test_week_inputs_uses_the_files_that_exist_and_drops_the_rest(lg):
    kw = replay.week_inputs(9, lg.team_ids)
    assert {"of_csv_path", "gk_csv_path", "claims_csv_path", "standings_csv_path"} <= set(kw)
    assert "api_rosters" not in kw  # no pull for this week: dropped, not None
    assert kw["matchups_csv_path"].endswith("standings.csv")  # the plain export beside the detailed one
    assert all(isinstance(v, str) or not hasattr(v, "exists") for v in kw.values())
    assert replay.week_inputs(99, lg.team_ids) == {}


def test_a_week_is_replayable_only_with_both_player_stats_exports(raw):
    assert replay.missing_required(1, raw) == []
    (raw / "gw01" / "goalkeepers.csv").unlink()
    assert replay.missing_required(1, raw) == ["goalkeepers.csv"]
    assert replay.available_weeks(raw) == [1]


def test_replay_of_the_real_raw_folder_stops_at_the_first_gap(lg):
    result = replay.replay(lg)  # GW1 and GW2 lack a complete set in the frozen fixture, or some later week does
    assert result.stopped_at is not None and result.reason
    assert result.replayed == [f"GW{n}" for n in range(1, len(result.replayed) + 1)]  # no holes before the stop


def test_replay_folds_a_week_and_is_deterministic(raw, lg):
    first = replay.replay(lg, raw_dir=raw, api_dir=raw / "no_api")
    second = replay.replay(lg, raw_dir=raw, api_dir=raw / "no_api")
    assert first.replayed == ["GW1"] and first.stopped_at is None
    assert first.state["player_weeks"] and first.state["standings_weeks"][0]["label"] == "GW1"
    assert replay.compare(first.state, second.state, first.replayed) == []


def test_a_missing_folder_is_reported_as_the_stopping_point(raw, lg):
    result = replay.replay(lg, raw_dir=raw, api_dir=raw / "no_api", through=3)
    assert result.replayed == ["GW1"] and result.stopped_at == "GW2" and result.reason == "no raw folder"


def test_compare_names_what_differs(state):
    other = copy.deepcopy(state)
    other["player_weeks"][0]["stats"] = {}
    other["claim_pairs"].pop()
    other["matchups"].pop("GW2")
    diffs = replay.compare(state, other, ["GW1", "GW2", "GW9"])
    assert "player_weeks GW1: differs" in diffs
    assert "matchups GW2: differs" in diffs
    assert any(d.startswith("claim_pairs: only in replay") for d in diffs)
    assert replay.compare(state, state, ["GW1", "GW2", "GW9"]) == []


def test_latest_api_prefers_the_highest_dated_pull(tmp_path):
    for name in ("rosters_gw9_2026-10-25.json", "rosters_gw9_2026-10-29.json", "rosters_gw10_2026-11-03.json"):
        (tmp_path / name).write_text("{}")
    assert loaders.latest_api(tmp_path, "rosters_gw9*.json").name == "rosters_gw9_2026-10-29.json"
    assert loaders.latest_api(tmp_path, "rosters_gw1*.json").name == "rosters_gw10_2026-11-03.json"


def test_compare_tolerates_keys_a_young_state_does_not_have_yet(state):
    young = {k: v for k, v in state.items() if k != "matchups"}
    assert "matchups GW2: differs" in replay.compare(young, state, ["GW2"])


def test_compare_ignores_the_season_total_stamped_on_a_claim_when_it_was_stored(state):
    other = copy.deepcopy(state)
    other["claim_pairs"][0]["addFPts"] = 999.0
    assert replay.compare(state, other, [f"GW{state['claim_pairs'][0]['gw']}"]) == []
    other["claim_pairs"][0]["bid"] = 123.0
    assert any("differs" in d for d in replay.compare(state, other, [f"GW{state['claim_pairs'][0]['gw']}"]))
