"""The scorecard: every forecast saved before its gameweek begins, and scored against a simple guess once it is played
(kbp.analytics.scorecard)."""

from datetime import datetime, timedelta

import pytest

from kbp.analytics import before_lock, scorecard
from kbp.ingest import forecast_log
from kbp.render.jinja_env import ENV
from tests.page_text import flowing

GAME = {"a": "A", "b": "B", "players": 0.8, "history": 0.5}
NOW = scorecard.Came(
    scores={"GW19": {"A": 100.0, "B": 80.0}},
    points={"GW19": {"p1": 7.0, "p2": 0.0}},
    results={"GW19": {("ARS", "CHE"): 0}},
    matchups={"GW19": [{"home": "A", "homeFPts": 100.0, "away": "B", "awayFPts": 80.0}]},
)


def _side(manager, exact, low=60.0, high=95.0):
    return {"manager": manager, "exact": exact, "low": low, "high": high, "usual": 85.0}


def _week(gw="GW19", **parts):
    return {
        "gw": gw,
        "through_gw": int(gw[2:]) - 1,
        "made_on": "2027-01-02",
        "games": [GAME],
        "finals": [_side("A", 90.0), _side("B", 90.0)],
        "players": {"p1": [5.0, 4.0], "p2": [3.0, 4.0], "hurt": [9.0, 4.0]},
        "premier": [
            {"home": "ARS", "away": "CHE", "said": [1.0, 0.0, 0.0], "usual": [0.4, 0.3, 0.3]},
            {"home": "LIV", "away": "EVE", "said": [0.0, 0.0, 1.0], "usual": [0.4, 0.3, 0.3]},
        ],
        **parts,
    }


def _old(gw):
    return _week(gw, finals=None, players=None, premier=None)


def test_each_forecast_is_set_against_its_guess_and_only_what_was_played_counts():
    rows = {k.key: scorecard._row(k, [_week(), _week("GW20")], NOW) for k in scorecard.KINDS}
    assert all(r["weeks"] == ["GW19"] and r["verdict"] == "early" for r in rows.values())
    assert (rows["finals"]["off"], rows["finals"]["guess"]) == (10, 10)
    # 5 told and 7 came, 3 told and 0 came; who did not play is not judged
    assert rows["players"]["told"] == 2
    assert rows["players"]["off"] == pytest.approx(((4 + 9) / 2) ** 0.5)
    assert rows["players"]["guess"] == pytest.approx(((9 + 16) / 2) ** 0.5)
    assert (rows["games"]["off"], rows["games"]["guess"]) == (pytest.approx(0.04), 0.25)
    assert rows["premier"]["told"] == 1 and rows["premier"]["off"] == 0  # a game put off is not judged
    assert rows["premier"]["guess"] == pytest.approx((0.6**2 + 0.3**2) / 2)
    assert scorecard._held([_week()], NOW) == {"inside": 1, "of": 2, "share": 0.8}


def test_a_week_with_only_the_win_chances_counts_for_them_alone():
    rows = {k.key: scorecard._row(k, [_old("GW19")], NOW) for k in scorecard.KINDS}
    assert rows["games"]["weeks"] == ["GW19"]
    assert all(rows[k]["verdict"] == "waiting" and rows[k]["off"] is None for k in ("finals", "players", "premier"))
    assert scorecard._held([_old("GW19")], NOW) is None


def test_better_or_worse_is_said_only_past_luck():
    assert scorecard.verdict([2.0]) == "early"
    assert scorecard.verdict([1.0, -0.8, 1.2]) == "early"
    assert scorecard.verdict([1.0, 1.2, 0.9, 1.1]) == "better"
    assert scorecard.verdict([-1.0, -1.2, -0.9, -1.1]) == "worse"


def test_every_forecast_is_made_before_the_first_kick_off_and_none_after(season, monkeypatch, page_boards):
    gw = season.state["meta"]["elapsed_gw"] + 1
    start = datetime(2026, 11, 7, 13, 25, tzinfo=before_lock.LEAGUE_TZ)
    monkeypatch.setattr(before_lock, "locks_of", lambda state, week: {"p1": start, "p2": start + timedelta(days=1)})
    monkeypatch.setattr(scorecard.ties, "board", lambda season: page_boards["ties"])  # the frozen weeks are too few
    made = scorecard.week(season, start - timedelta(minutes=1))
    assert made["gw"] == f"GW{gw}" and made["players"]
    assert all(len(told) == 2 for told in made["players"].values())
    assert {s["manager"] for s in made["finals"]} == {
        s["manager"] for t in page_boards["ties"]["ties"] for s in t["sides"]
    }
    assert len(made["premier"]) == 10
    assert all(sum(g[k]) == pytest.approx(1, abs=0.001) for g in made["premier"] for k in ("said", "usual"))
    assert scorecard.week(season, start) is None


def test_a_part_is_added_once_and_never_replaced(tmp_path):
    path = tmp_path / "log.json"
    assert forecast_log.record(_old("GW19"), path)
    assert forecast_log.record(_week(games=[{**GAME, "players": 0.1}]), path)
    [kept] = forecast_log.load(path)
    assert kept["games"] == [GAME] and kept["finals"][0]["exact"] == 90 and len(kept["players"]) == 3
    assert not forecast_log.record(_week(finals=[_side("A", 1.0)]), path)
    assert forecast_log.load(path) == [kept]
    assert len(path.read_text(encoding="utf-8").splitlines()) < 15  # a line for each part


def test_the_card_says_what_is_saved_and_what_held(state):
    assert scorecard.board(state, []) is None
    card = ENV.get_template("scorecard.html.j2")
    assert "No forecast is saved yet" in flowing(card.render(card=None))
    log = [_old("GW18"), _week()]
    told = {
        "rows": [scorecard._row(k, log, NOW) for k in scorecard.KINDS],
        "held": scorecard._held(log, NOW),
        "pending": ["GW20"],
        "whole": "GW19",
        "sure": 0.05,
    }
    text = flowing(card.render(card=told))
    assert "All four are saved since GW19" in text and "Saved and still to be played: GW20" in text
    assert "1 of 2 final scores landed in the range told, which should hold 80%" in text
    assert text.count("No clear gap yet") == 4


def test_the_log_on_file_is_scored_from_the_season(state, season):
    done = f"GW{state['meta']['elapsed_gw']}"
    match = state["matchups"][done][0]
    game = {"a": match["home"], "b": match["away"], "players": 0.5, "history": 0.5}
    side = {**_side(match["home"], match["homeFPts"]), "usual": 0.0}
    told = scorecard.board(state, [_week(done, games=[game], finals=[side], players={}, premier=[])])
    rows = {r["key"]: r for r in told["rows"]}
    assert rows["finals"]["off"] == 0 and rows["games"]["off"] <= 0.25 and told["pending"] == []
