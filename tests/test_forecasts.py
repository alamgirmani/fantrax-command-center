"""Forecast log and record: a week's games forecast before they are played, logged once, scored once played."""

import json

import pytest
from pydantic import ValidationError

from kbp.analytics import forecasts
from kbp.ingest import forecast_log
from kbp.records import GwLabel, Manager

A, B, C, D = (Manager(m) for m in "ABCD")


def _match(home, hp, away, ap):
    return {"home": home, "homeFPts": hp, "away": away, "awayFPts": ap}


def _week(gw, *games):
    return {"gw": gw, "through_gw": int(gw[2:]) - 1, "made_on": "2026-12-01", "games": list(games)}


def test_the_record_scores_what_is_settled():
    # a result is read from either side of the matchup
    matchups = {GwLabel("GW1"): [_match(A, 90.0, B, 80.0), _match(C, 70.0, D, 70.0)]}
    assert forecasts.result(matchups, GwLabel("GW1"), A, B) == 1.0
    assert forecasts.result(matchups, GwLabel("GW1"), B, A) == 0.0
    assert forecasts.result(matchups, GwLabel("GW1"), C, D) == 0.5
    assert forecasts.result(matchups, GwLabel("GW2"), A, B) is None

    # the record scores settled games and lists pending weeks
    log = [
        _week(
            "GW1", {"a": A, "b": B, "players": 0.8, "history": 0.5}, {"a": C, "b": D, "players": 0.3, "history": 0.6}
        ),
        _week("GW2", {"a": A, "b": C, "players": 0.6, "history": 0.4}),
    ]
    matchups = {GwLabel("GW1"): [_match(A, 90.0, B, 80.0), _match(C, 60.0, D, 70.0)]}
    rec = forecasts.score(log, matchups, A)
    assert rec["logged_weeks"] == ["GW1", "GW2"] and rec["pending_weeks"] == ["GW2"]
    assert rec["settled_games"] == 2
    players, history = rec["methods"]
    assert players == {"method": "players", "brier": round((0.2**2 + 0.3**2) / 2, 4), "called": 2, "right": 2}
    assert history == {"method": "history", "brier": round((0.5**2 + 0.6**2) / 2, 4), "called": 1, "right": 0}
    assert [g["gw"] for g in rec["mine"]] == ["GW1"]

    # a side told 45% is not the favourite, however close: its win is a call gone wrong
    close = forecasts.method_score([{"players": 0.45, "outcome": 1.0}, {"players": 0.45, "outcome": 0.0}], "players")
    assert (close["called"], close["right"]) == (2, 1)

    # an empty log scores nothing
    rec = forecasts.score([], {}, A)
    assert rec["settled_games"] == 0 and rec["methods"] == [] and rec["logged_weeks"] == []


def test_the_first_forecast_for_a_week_stands(tmp_path):
    path = tmp_path / "forecasts" / "2026-27.json"
    assert forecast_log.load(path) == []
    first = _week("GW13", {"a": "A", "b": "B", "players": 0.6, "history": 0.55})
    assert forecast_log.record(first, path) is True
    assert forecast_log.record({**first, "made_on": "2026-12-05"}, path) is False
    assert forecast_log.load(path) == [first]
    assert not list(path.parent.glob("*.tmp"))


def test_a_malformed_forecast_is_refused(tmp_path):
    path = tmp_path / "f.json"
    with pytest.raises(ValidationError):
        forecast_log.record(_week("GW13", {"a": "A", "b": "B", "players": 1.4, "history": 0.5}), path)
    path.write_text(json.dumps([{**_week("GW13"), "extra": 1}]), encoding="utf-8")
    with pytest.raises(ValidationError):
        forecast_log.load(path)


def test_the_frozen_week_forecasts_every_game_of_the_next_gameweek(season):
    week = forecasts.week_forecast(season)
    assert week is not None and week["gw"] == "GW10" and week["through_gw"] == 9
    assert len(week["games"]) == len(season.league.managers) // 2
    assert all(0 <= g[m] <= 1 for g in week["games"] for m in forecasts.METHODS)
    assert {g["a"] for g in week["games"]} | {g["b"] for g in week["games"]} == set(season.league.managers)
