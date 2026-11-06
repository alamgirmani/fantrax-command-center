"""kbp weekly: the ingest entry point. A refactor once broke it silently (it called helpers that had moved);
these run it end to end on a copy of the frozen state so that cannot happen again."""

import json
import shutil

import pytest

from kbp import weekly
from kbp.ingest import fantrax_api, state_io
from kbp.paths import API_DIR, STATE_PATH


@pytest.fixture
def state_copy(tmp_path):
    p = tmp_path / "state.json"
    shutil.copy(STATE_PATH, p)
    return p


def test_a_run_with_no_new_files_returns_the_computed_pages_and_leaves_state_valid(state_copy):
    state, computed = weekly.run_weekly_update("GW9", state_path=state_copy)
    assert {"wavierPace", "costPointsList", "waiverValueFinder"} <= set(computed)
    assert state_io.load_state(json_path=state_copy)["meta"]["elapsed_gw"] == state["meta"]["elapsed_gw"]


def test_rerunning_is_idempotent(state_copy):
    first, _ = weekly.run_weekly_update("GW9", state_path=state_copy)
    second, _ = weekly.run_weekly_update("GW9", state_path=state_copy)
    assert len(second["claim_pairs"]) == len(first["claim_pairs"])
    assert second["meta"]["weeks_loaded"] == first["meta"]["weeks_loaded"]


def test_api_rosters_become_the_starting_xi_and_a_report_per_manager(state_copy, lg):
    obj = json.loads((API_DIR / "rosters_gw10_2026-11-03.json").read_text())
    rosters = fantrax_api.parse_api_team_rosters(obj, lg.team_ids)
    state, computed = weekly.run_weekly_update("GW10", api_rosters=rosters, state_path=state_copy)
    assert set(computed["startingXiReports"]) == set(rosters)
    assert "GW10" in state["team_rosters"]
    assert "GW10" not in state["meta"]["weeks_loaded"]  # a roster lock alone is not a data week


def test_a_corrupt_state_file_is_refused_rather_than_overwritten(state_copy):
    state_copy.write_text("{}")
    with pytest.raises(Exception):  # noqa: B017 - any StateError/ValidationError is acceptable
        weekly.run_weekly_update("GW9", state_path=state_copy)
    assert state_copy.read_text() == "{}"


# ---- ingesting the raw exports themselves (GW9 files, from an empty state) ----

from kbp.paths import RAW_SEASON  # noqa: E402

GW9 = RAW_SEASON / "gw09"


@pytest.fixture
def ingested(tmp_path):
    path = tmp_path / "fresh.json"
    state, computed = weekly.run_weekly_update(
        "GW9",
        of_csv_path=GW9 / "outfield.csv",
        gk_csv_path=GW9 / "goalkeepers.csv",
        claims_csv_path=GW9 / "claims_cumulative.csv",
        standings_csv_path=GW9 / "standings_detailed.csv",
        matchups_csv_path=GW9 / "standings.csv",
        trades_csv_path=GW9 / "trades_cumulative.csv",
        state_path=path,
    )
    return state, computed, path


def test_the_gw9_exports_rebuild_the_stored_week_claims_and_standings(ingested, state):
    fresh, _, _ = ingested
    assert fresh["player_weeks"][-1]["stats"] == state["player_weeks"][-1]["stats"]
    key = lambda p: (p["manager"], p["addPlayer"], p["dropPlayer"], p["gw"])  # noqa: E731
    assert sorted(map(key, fresh["claim_pairs"])) == sorted(map(key, state["claim_pairs"]))
    assert fresh["standings_weeks"][-1]["standings"] == state["standings_weeks"][-1]["standings"]
    assert sorted((f["player"], f["manager"], f["dt"]) for f in fresh["failed_bids"]) == sorted(
        (f["player"], f["manager"], f["dt"]) for f in state["failed_bids"]
    )
    assert len(fresh["trade_events"]) == len(state["trade_events"])


def test_a_data_week_is_recorded_once_and_the_saved_state_validates(ingested):
    fresh, _, path = ingested
    assert fresh["meta"]["weeks_loaded"] == ["GW9"] and fresh["meta"]["elapsed_gw"] == 1
    assert state_io.load_state(json_path=path)["meta"] == fresh["meta"]


def test_matchup_csv_adds_the_gameweeks_it_carries(ingested, state):
    fresh, _, _ = ingested
    for gw in fresh["matchups"]:
        assert [(m["away"], m["home"]) for m in fresh["matchups"][gw]] == [
            (m["away"], m["home"]) for m in state["matchups"][gw]
        ]


def test_reingesting_the_same_gameweek_replaces_rather_than_duplicates(ingested):
    fresh, _, path = ingested
    again, _ = weekly.run_weekly_update(
        "GW9", of_csv_path=GW9 / "outfield.csv", gk_csv_path=GW9 / "goalkeepers.csv", state_path=path
    )
    assert [w["label"] for w in again["player_weeks"]] == ["GW9"]
    assert again["meta"]["weeks_loaded"] == ["GW9"]


def test_typed_starting_xi_matches_names_and_reports_the_ones_it_cannot(ingested, caplog):
    fresh, _, path = ingested
    real = next(iter(fresh["player_weeks"][-1]["stats"].values()))["name"]
    state, computed = weekly.run_weekly_update(
        "GW9", starting_xi={"Emperors United": [real, "Nobody Atall"]}, state_path=path
    )
    assert state["starting_xi_unmatched"]["GW9"]["Emperors United"] == ["Nobody Atall"]
    assert len(state["starting_xi"]["GW9"]["Emperors United"]) == 1
    assert "couldn't match" in caplog.text
    assert "Emperors United" in computed["startingXiReports"]


def test_team_roster_csv_becomes_the_starting_xi(ingested):
    from tests.test_parsers import ROSTER

    _, _, path = ingested
    roster = path.parent / "roster.csv"
    roster.write_text(ROSTER)
    state, computed = weekly.run_weekly_update("GW9", team_roster_paths={"Emperors United": roster}, state_path=path)
    assert "Emperors United" in state["team_rosters"]["GW9"] and "Emperors United" in computed["startingXiReports"]


def test_a_file_that_does_not_parse_warns_and_leaves_the_state_alone(ingested, caplog):
    fresh, _, path = ingested
    bad = path.parent / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    state, _ = weekly.run_weekly_update(
        "GW9", claims_csv_path=bad, trades_csv_path=bad, standings_csv_path=bad, state_path=path
    )
    assert [r.levelname for r in caplog.records].count("WARNING") == 3
    assert "claims file did not parse" in caplog.text
    assert len(state["claim_pairs"]) == len(fresh["claim_pairs"])
