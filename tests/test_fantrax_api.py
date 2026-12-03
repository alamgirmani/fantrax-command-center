"""fxea API parsers against responses captured from the real API (these replaced the module's old self-test)."""

import json

import pytest

from kbp.ingest import fantrax_api as fx
from kbp.paths import API_DIR


def _load(name):
    return json.loads((API_DIR / name).read_text(encoding="utf-8"))


def test_matchups_with_unknown_teams_are_skipped(lg):
    assert (
        fx.parse_api_matchups({"matchups": [{"away": {"teamId": "x"}, "home": {"teamId": "y"}}]}, "GW1", lg.team_ids)
        == []
    )


def test_matchups_carry_scores_and_results(lg):
    rows = fx.parse_api_matchups(_load("getMatchupScores_period2_2026-09-05.json"), "GW2", lg.team_ids)
    eu = next(r for r in rows if "Emperors United" in (r["away"], r["home"]))
    assert (eu["home"], eu["homeFPts"], eu["away"], eu["awayFPts"]) == ("Emperors United", 83.25, "Masters xi", 93.0)
    assert (eu["homeResult"], eu["awayResult"]) == ("L", "W")
    assert {r["gw"] for r in rows} == {"GW2"}


def test_a_tied_matchup_is_a_draw(lg):
    obj = {
        "matchups": [
            {
                "away": {"teamId": next(iter(lg.team_ids)), "score": "50"},
                "home": {"teamId": list(lg.team_ids)[1], "score": 50},
            }
        ]
    }
    row = fx.parse_api_matchups(obj, "GW1", lg.team_ids)[0]
    assert (row["awayResult"], row["homeResult"]) == ("D", "D")


def test_draft_results_are_the_full_auction_in_pick_order(lg):
    d = fx.parse_api_draft_results(_load("getDraftResults_2026-09-05.json"), lg.team_ids)
    assert len(d) == 180
    assert [r["pick"] for r in d] == sorted(r["pick"] for r in d)
    assert (d[0]["manager"], d[0]["bid"], d[0]["playerId"]) == ("TrustTheProcessFC", 476.0, "05gcr")


def test_rosters_map_every_manager_with_a_status_per_player(lg):
    r = fx.parse_api_team_rosters(_load("rosters_gw10_2026-11-03.json"), lg.team_ids)
    assert set(r) == set(lg.team_ids.values())
    assert {item["status"] for items in r.values() for item in items} <= {"ACTIVE", "RESERVE"}


@pytest.mark.parametrize("bad", [None, "x"])
def testto_float_defaults(bad):
    assert fx.to_float(bad) == 0.0 and fx.to_float(bad, None) is None
