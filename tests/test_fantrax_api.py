"""fxea API parsers against responses captured from the real API (these replaced the module's old self-test)."""

import json

import pytest

from kbp.ingest import fantrax_api as fx
from kbp.paths import API_DIR


def _load(name):
    return json.loads((API_DIR / name).read_text())


def test_matchups_with_unknown_teams_are_skipped():
    assert fx.parse_api_matchups({"matchups": [{"away": {"teamId": "x"}, "home": {"teamId": "y"}}]}, "GW1") == []


def test_matchups_carry_scores_and_results():
    rows = fx.parse_api_matchups(_load("getMatchupScores_period2_2026-09-05.json"), "GW2")
    eu = next(r for r in rows if "Emperors United" in (r["away"], r["home"]))
    assert (eu["home"], eu["homeFPts"], eu["away"], eu["awayFPts"]) == ("Emperors United", 83.25, "Masters xi", 93.0)
    assert (eu["homeResult"], eu["awayResult"]) == ("L", "W")
    assert {r["gw"] for r in rows} == {"GW2"}


def test_a_tied_matchup_is_a_draw():
    obj = {
        "matchups": [
            {
                "away": {"teamId": next(iter(fx.TEAM_ID_TO_MGR)), "score": "50"},
                "home": {"teamId": list(fx.TEAM_ID_TO_MGR)[1], "score": 50},
            }
        ]
    }
    row = fx.parse_api_matchups(obj, "GW1")[0]
    assert (row["awayResult"], row["homeResult"]) == ("D", "D")


def test_draft_results_are_the_full_auction_in_pick_order():
    d = fx.parse_api_draft_results(_load("getDraftResults_2026-09-05.json"))
    assert len(d) == 180
    assert [r["pick"] for r in d] == sorted(r["pick"] for r in d)
    assert (d[0]["manager"], d[0]["bid"], d[0]["playerId"]) == ("TrustTheProcessFC", 476.0, "05gcr")


def test_rosters_map_every_manager_with_a_status_per_player():
    r = fx.parse_api_team_rosters(_load("rosters_gw10_2026-11-03.json"))
    assert set(r) == set(fx.TEAM_ID_TO_MGR.values())
    assert {item["status"] for items in r.values() for item in items} <= {"ACTIVE", "RESERVE"}


@pytest.mark.parametrize("bad", [None, "x"])
def test_to_float_defaults(bad):
    assert fx._to_float(bad) == 0.0 and fx._to_float(bad, None) is None
