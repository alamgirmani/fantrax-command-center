"""How much is skill: this season, past seasons read from Fantrax's saved responses, and the card."""

import importlib
import json

import pytest

from kbp.analytics import skill_history
from kbp.ingest import loaders
from kbp.render import jinja_env
from kbp.render.tabs import league_tables

TEAMS = ["A", "B", "C", "D"]
ROUND = [[("A", "B"), ("C", "D")], [("A", "C"), ("B", "D")], [("A", "D"), ("B", "C")]]


def _league(weeks, base=(120.0, 100.0, 90.0, 70.0), names=TEAMS):
    """A four-team league with clear skill and a little deterministic wobble, on a fixed three-week cycle."""
    out = {}
    for n in range(1, weeks + 1):
        scores = {t: base[i] + 9 * (((n * (i + 3)) % 7) - 3) for i, t in enumerate(names)}
        pairs = [(names[TEAMS.index(a)], names[TEAMS.index(b)]) for a, b in ROUND[(n - 1) % 3]]
        out[f"GW{n}"] = [
            {
                "gw": f"GW{n}",
                "away": a,
                "home": b,
                "awayFPts": scores[a],
                "homeFPts": scores[b],
                "awayResult": "W" if scores[a] > scores[b] else "L",
                "homeResult": "L" if scores[a] > scores[b] else "W",
            }
            for a, b in pairs
        ]
    return out


def test_skill_builds_up_and_is_compared_season_to_season():
    # the share trusted builds up week by week and never exceeds the central estimate
    path = skill_history.path(_league(12))
    assert [p["gw"] for p in path] == list(range(2, 13))
    assert all(0 <= p["weight"] <= p["central"] <= 1 for p in path)
    assert path[-1]["weight"] > path[0]["weight"]  # more weeks, more of the gap vouched for

    # a past season is measured and compared with the next
    past = {"2025-26": _league(12, base=(118.0, 101.0, 92.0, 69.0))}
    b = skill_history.board("2026-27", _league(9), past)
    assert b["season"] == "2026-27" and b["now"]["weeks"] == 9
    assert b["now"]["luck_sd"] == pytest.approx(b["now"]["noise_sd"] / 3, abs=0.01)
    (p,) = b["seasons"]
    assert p["season"] == "2025-26"
    assert b["carry"] == [
        {"from": "2025-26", "to": "2026-27", "teams": 4, "r": pytest.approx(1.0, abs=0.05), "tells": "fairly well"}
    ]  # same order
    assert [skill_history._tells(r) for r in (0.68, 0.5, 0.33, -0.4)] == ["fairly well", "partly", "barely", "barely"]

    # nothing until the season can be measured and no carry over without shared teams
    assert skill_history.board("2026-27", _league(1), {"2025-26": _league(12)}) is None
    renamed = {"2025-26": _league(12, names=["W", "X", "Y", "Z"])}
    assert skill_history.board("2026-27", _league(9), renamed)["carry"] == []


def _response(week):
    """A getMatchupScores response for one week of _league, as Fantrax sends it."""

    def side(t, s):
        return {"teamName": t, "teamId": f"id-{t}", "score": s}

    return {
        "matchups": [{"away": side(r["away"], r["awayFPts"]), "home": side(r["home"], r["homeFPts"])} for r in week]
    }


def test_past_seasons_are_read_from_fantraxs_saved_responses_leaving_out_the_current_one(tmp_path):
    league = _league(10)
    for season in ("2024-25", "2026-27"):
        api = tmp_path / season / "api"
        api.mkdir(parents=True)
        for gw, week in league.items():
            (api / f"matchups_{gw.lower()}.json").write_text(json.dumps(_response(week)), encoding="utf-8")
    (tmp_path / "2024-25" / "api" / "matchups_notes.json").write_text("{}", encoding="utf-8")  # not a week
    got = loaders.load_past_matchups(tmp_path, current="2026-27")
    assert list(got) == ["2024-25"] and list(got["2024-25"]) == [f"GW{n}" for n in range(1, 11)]
    assert got["2024-25"]["GW3"] == league["GW3"]  # teams named as they were, results worked out from the scores


def test_the_card_explains_the_skill_with_past_seasons_and_without(season, board_data):
    tab = importlib.import_module("kbp.render.tabs.league_tables")
    bare = tab.build_page(season, board_data)
    assert "How much of the gap between managers is skill?" in bare
    full = skill_history.board("2026-27", _league(9), {"2025-26": _league(12, base=(118.0, 101.0, 92.0, 69.0))})
    html = tab.build_page(season, {**board_data, "skill_history": json.loads(json.dumps(full))})
    assert "Does a season tell the next?" in html and "<polyline" in html
    assert "2026-27 (so far)" in html
    empty = tab.build_page(season, {**board_data, "skill_history": None})
    assert "Nothing to measure yet" in empty


def test_each_manager_is_told_their_place_and_what_the_fixtures_did():
    def row(m, place, by_scores):
        return {"manager": m, "h2h": {"rank": place}, "allplay": {"rank": by_scores}}

    lt = {"by_week": [{"rows": []}, {"rows": [row("A", 1, 3), row("B", 2, 2), row("C", 3, 1)]}]}
    ledger = [{"manager": m, "by_season": {"now": v, "then": 9.0}} for m, v in (("A", 6.3), ("B", 0.8), ("C", -7.1))]
    told = league_tables._standings(lt, {"current": "now", "ledger": ledger})
    assert told["A"] == {"place": 1, "by_scores": 3, "luck": 6.3, "most": True}
    assert told["B"]["most"] is False and told["C"]["most"] is True
    assert league_tables._standings(lt, None)["C"] == {"place": 3, "by_scores": 1, "luck": None, "most": False}
    assert [jinja_env.nth(n) for n in (1, 2, 3, 4, 11, 21)] == ["1st", "2nd", "3rd", "4th", "11th", "21st"]
