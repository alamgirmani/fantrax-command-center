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


def test_api_rosters_become_the_starting_xi_and_a_report_per_manager(state_copy):
    obj = json.loads((API_DIR / "rosters_gw10_2026-11-03.json").read_text())
    rosters = fantrax_api.parse_api_team_rosters(obj)
    state, computed = weekly.run_weekly_update("GW10", api_rosters=rosters, state_path=state_copy)
    assert set(computed["startingXiReports"]) == set(rosters)
    assert "GW10" in state["team_rosters"]
    assert "GW10" not in state["meta"]["weeks_loaded"]  # a roster lock alone is not a data week


def test_a_corrupt_state_file_is_refused_rather_than_overwritten(state_copy):
    state_copy.write_text("{}")
    with pytest.raises(Exception):  # noqa: B017 - any StateError/ValidationError is acceptable
        weekly.run_weekly_update("GW9", state_path=state_copy)
    assert state_copy.read_text() == "{}"
