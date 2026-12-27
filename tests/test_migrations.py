"""Schema versions and provenance: an old file is upgraded on load, a newer one refused, and every ingest path
records where the values it stored came from."""

import copy
import json

import pytest

from kbp import weekly
from kbp.ingest import migrations, provenance, state_io
from kbp.ingest.schema import SCHEMA_VERSION, StateError, validate_state
from kbp.paths import RAW_SEASON

GW9 = RAW_SEASON / "gw09"


def _v1(state) -> dict:
    """The stored state as it was written before provenance existed."""
    old = copy.deepcopy(state)
    del old["provenance"]
    old["meta"]["schema_version"] = 1
    return old


def test_a_file_is_upgraded_from_any_older_version_and_no_newer_one(state, mutable_state):
    # a v1 file is upgraded and every stored value is marked unrecorded
    upgraded = migrations.migrate(_v1(state))
    assert upgraded["meta"]["schema_version"] == SCHEMA_VERSION
    assert set(upgraded["provenance"]["matchups"]) == set(state["matchups"])
    assert set(upgraded["provenance"]["lineups"]) >= set(state["team_rosters"]) | set(state["starting_xi"])
    kinds = {s["kind"] for by_mgr in upgraded["provenance"]["lineups"].values() for s in by_mgr.values()}
    assert kinds == {"unrecorded"}
    validate_state(upgraded)

    # a file with no schema version is treated as v1
    old = _v1(state)
    del old["meta"]["schema_version"]
    assert migrations.migrate(old)["meta"]["schema_version"] == SCHEMA_VERSION

    # a file from a newer version is refused rather than guessed at
    mutable_state["meta"]["schema_version"] = SCHEMA_VERSION + 1
    with pytest.raises(StateError, match="newer than this code understands"):
        migrations.migrate(mutable_state)

    # an empty object fails validation after migration not with a key error
    with pytest.raises(StateError):
        state_io.load_state(json_text="{}")

    # every registered migration starts at a version below the current one
    assert set(migrations.MIGRATIONS) == set(range(1, SCHEMA_VERSION))


def test_a_current_file_is_left_untouched(mutable_state):
    before = json.dumps(mutable_state, sort_keys=True)
    assert json.dumps(migrations.migrate(mutable_state), sort_keys=True) == before


def test_load_state_upgrades_a_v1_file_without_writing_it_back(tmp_path, state):
    path = tmp_path / "old.json"
    path.write_text(json.dumps(_v1(state)), encoding="utf-8")
    assert state_io.load_state(json_path=path)["meta"]["schema_version"] == SCHEMA_VERSION
    assert (
        json.loads(path.read_text(encoding="utf-8"))["meta"]["schema_version"] == 1
    )  # only a save writes the new shape


def test_unknown_provenance_fields_are_rejected(mutable_state):
    mutable_state["provenance"]["matchups"]["GW1"]["colour"] = "red"
    with pytest.raises(StateError):
        validate_state(mutable_state)


# ---- recording ----


def _fresh(tmp_path, **inputs):
    path = tmp_path / "s.json"
    base = {
        "of_csv": GW9 / "outfield.csv",
        "gk_csv": GW9 / "goalkeepers.csv",
        "standings_csv": GW9 / "standings_detailed.csv",
    }
    state, _ = weekly.run_weekly_update("GW9", weekly.WeekInputs(**{**base, **inputs}), state_path=path)
    return state, path


def test_a_matchup_csv_is_recorded_as_the_source_of_every_week_it_filled(tmp_path):
    state, _ = _fresh(tmp_path, matchups_csv=GW9 / "standings.csv")
    sources = state["provenance"]["matchups"]
    assert set(sources) == set(state["matchups"])
    assert {s["kind"] for s in sources.values()} == {"matchups_csv"}
    assert {s["file"] for s in sources.values()} == {"standings.csv"}


def test_a_typed_lineup_is_recorded_as_typed_with_no_file(tmp_path):
    state, path = _fresh(tmp_path)
    name = next(iter(state["player_weeks"][-1]["stats"].values()))["name"]
    state, _ = weekly.run_weekly_update(
        "GW9", weekly.WeekInputs(starting_xi={"Emperors United": [name]}), state_path=path
    )
    assert state["provenance"]["lineups"]["GW9"]["Emperors United"] == {"kind": "typed", "file": None}


def test_a_roster_export_is_recorded_with_its_file_name(tmp_path):
    from tests.test_parsers import ROSTER

    roster = tmp_path / "team.csv"
    roster.write_text(ROSTER, encoding="utf-8")
    state, _ = _fresh(tmp_path, team_roster_paths={"Emperors United": roster})
    assert state["provenance"]["lineups"]["GW9"]["Emperors United"] == {"kind": "roster_csv", "file": "team.csv"}


def test_an_api_pull_is_recorded_with_the_pull_it_came_from(tmp_path, lg):
    from kbp.ingest import fantrax_api
    from kbp.paths import API_DIR

    pull = next(API_DIR.glob("rosters_gw10*.json"))
    rosters = fantrax_api.parse_api_team_rosters(json.loads(pull.read_text(encoding="utf-8")), lg.team_ids)
    state, _ = _fresh(tmp_path, api_rosters=rosters, api_rosters_file=pull.name)
    sources = state["provenance"]["lineups"]["GW9"]
    assert set(sources) == set(rosters)
    assert {(s["kind"], s["file"]) for s in sources.values()} == {("api_pull", pull.name)}


def test_a_rebuilt_lineup_is_recorded_with_the_log_it_came_from(mutable_state):
    state_io.ingest_rebuilt_lineups(mutable_state, "GW3", {"Emperors United": ({"a"}, ["a"])}, "log.csv")
    assert mutable_state["provenance"]["lineups"]["GW3"]["Emperors United"] == {"kind": "lineup_log", "file": "log.csv"}


def test_recording_one_manager_does_not_alias_another_managers_entry(mutable_state):
    provenance.record_lineups(mutable_state, "GW3", ["A", "B"], {"kind": "typed", "file": None})
    mutable_state["provenance"]["lineups"]["GW3"]["A"]["file"] = "changed"
    assert mutable_state["provenance"]["lineups"]["GW3"]["B"]["file"] is None


def test_scores_overridden_by_the_standings_are_counted_against_that_weeks_matchups(mutable_state):
    mutable_state["matchups"]["GW4"][0]["awayFPts"] += 3
    mutable_state["matchups"]["GW4"][0]["homeFPts"] += 2
    state_io.reconcile_matchups_with_standings(mutable_state)
    assert mutable_state["provenance"]["matchups"]["GW4"]["adjusted"] == 2
    assert "adjusted" not in mutable_state["provenance"]["matchups"]["GW5"]


def test_a_v2_file_loses_the_parse_order_helper_that_had_leaked_into_its_failed_bids(state):
    old = copy.deepcopy(state)
    old["meta"]["schema_version"] = 2
    for i, bid in enumerate(old["failed_bids"]):
        bid["__i"] = i
    assert old["failed_bids"], "the fixture has failed bids to carry the helper"
    upgraded = migrations.migrate(old)
    assert all("__i" not in bid for bid in upgraded["failed_bids"])
    assert upgraded["meta"]["schema_version"] == SCHEMA_VERSION
    validate_state(upgraded)


def test_the_state_validator_refuses_a_key_nobody_declared(state):
    stray = copy.deepcopy(state)
    stray["failed_bids"][0]["__i"] = 0
    with pytest.raises(StateError, match=r"failed_bids\.0\.__i"):
        validate_state(stray)
    stray = copy.deepcopy(state)
    stray["meta"]["colour"] = "teal"
    with pytest.raises(StateError, match=r"meta\.colour"):
        validate_state(stray)
