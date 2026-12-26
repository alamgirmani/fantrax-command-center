"""How much is skill: this season, past seasons read from Fantrax's saved responses, their test, and the card."""

import importlib
import json

import pytest

from kbp.analytics import skill_history, table_backtest
from kbp.ingest import loaders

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


@pytest.fixture(autouse=True)
def _small(monkeypatch):
    from kbp.analytics import season_projection

    monkeypatch.setattr(season_projection, "SIMS", 200)


def test_skill_builds_up_and_is_compared_season_to_season():
    # the share trusted builds up week by week and never exceeds the central estimate
    path = skill_history.path(_league(12))
    assert [p["gw"] for p in path] == list(range(2, 13))
    assert all(0 <= p["weight"] <= p["central"] <= 1 for p in path)
    assert path[-1]["weight"] > path[0]["weight"]  # more weeks, more of the gap vouched for

    # a past season is measured tested and compared with the next
    past = {"2025-26": _league(12, base=(118.0, 101.0, 92.0, 69.0))}
    b = skill_history.board("2026-27", _league(9), past)
    assert b["season"] == "2026-27" and b["now"]["weeks"] == 9
    assert b["now"]["luck_sd"] == pytest.approx(b["now"]["noise_sd"] / 3, abs=0.01)
    (p,) = b["seasons"]
    assert p["season"] == "2025-26" and p["tested"]["through"] == "GW12"
    assert set(p["tested"]["table"]) == set(p["tested"]["odds"]) == set(table_backtest.VARIANTS)
    assert p["tested"]["odds"]["even"] == 0.25  # an even game is always a coin flip
    assert p["tested"]["odds"]["measured"] < 0.25  # real skill: trusting it beats the coin
    assert b["carry"] == [
        {"from": "2025-26", "to": "2026-27", "teams": 4, "r": pytest.approx(1.0, abs=0.05)}
    ]  # same order

    # nothing until the season can be measured and no carry over without shared teams
    assert skill_history.board("2026-27", _league(1), {"2025-26": _league(12)}) is None
    renamed = {"2025-26": _league(12, names=["W", "X", "Y", "Z"])}
    assert skill_history.board("2026-27", _league(9), renamed)["carry"] == []
    assert skill_history.tested(_league(2)) is None  # no full round: nothing to test


def _response(week):
    """A getMatchupScores response for one week of _league, as Fantrax sends it."""
    side = lambda t, s: {"teamName": t, "teamId": f"id-{t}", "score": s}  # noqa: E731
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
    assert "How much of the gap between managers is skill?" in bare and "Why the lower bound" not in bare
    full = skill_history.board("2026-27", _league(9), {"2025-26": _league(12, base=(118.0, 101.0, 92.0, 69.0))})
    html = tab.build_page(season, {**board_data, "skill_history": json.loads(json.dumps(full))})
    assert "Why the lower bound" in html and "Does it carry over?" in html and "<polyline" in html
    assert "2026-27 (so far)" in html
    empty = tab.build_page(season, {**board_data, "skill_history": None})
    assert "Nothing to measure yet" in empty
