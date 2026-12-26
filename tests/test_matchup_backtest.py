"""Teammates linked through their club in the matchup simulation, the odds scaled by the skill the scores show, and
both tested on the weeks already played."""

import json

import numpy as np
import pandas as pd
import pytest

from kbp.analytics import forecasts, form_model, next_opponent, skill
from kbp.analytics import matchup_backtest as mb
from kbp.analytics import matchup_sim as ms
from kbp.ingest import loaders


def P(pos, club, rho, mean=5.0, sd=3.0):
    return {"pos": pos, "club": club, "rho": rho, "mean": mean, "sd": sd, "p_play": 1.0, "name": f"{club}{pos}"}


# ---- the club link -------------------------------------------------------------------------------------------


def test_teammates_move_together_and_nobody_else():
    # without a link the draws are exactly the independent ones
    side = [P("D", "ARS", 0.0), P("G", "ARS", 0.0)]
    assert ms.club_shocks([side, side], 100, np.random.default_rng(1)) is None
    old = ms.draw_points(side, 100, np.random.default_rng(1))
    mine, _ = ms.draw_game(side, side, 100, np.random.default_rng(1))
    assert np.array_equal(old, mine)  # no club draw is taken, so the random stream is unchanged

    # teammates move together on either side of the game and strangers do not
    mine = [P("D", "ARS", 0.4), P("M", "ARS", 0.4)]
    theirs = [P("G", "ARS", 0.4), P("D", "CHE", 0.4)]
    a, b = ms.draw_game(mine, theirs, 40000, np.random.default_rng(3))
    r = np.corrcoef(np.column_stack([a, b]).T)
    assert r[0, 2] == pytest.approx(0.4, abs=0.02)  # Arsenal's defender and keeper, on opposite sides
    assert abs(r[0, 1]) < 0.02  # a midfielder shares no clean sheet: his own line
    assert abs(r[0, 3]) < 0.02  # another club
    assert a[:, 0].std() == pytest.approx(3.0, rel=0.02)  # the link moves points together, not further apart

    # the link is measured on teammates deviations and kept in bounds
    # two keeper/defender pairs whose weeks move exactly together, and one lone midfielder
    rows = [
        (p, t, "D", gw, base + swing, 1)
        for p, t, base in (("a", "X", 5), ("b", "X", 8), ("c", "Y", 4), ("d", "Y", 6))
        for gw, swing in enumerate((3, -3, 3, -3, 1, -1), 1)
    ]
    rows += [("m", "X", "M", gw, 5 + gw % 2, 1) for gw in range(1, 7)]
    link = ms.club_link(_weekly(rows))
    assert link["D+G"] == ms.MAX_LINK  # a perfect correlation is a thin sample, capped
    assert link["M+F"] == 0.0  # no teammate to pair with
    assert form_model.pair_corr(_weekly([]).assign(res=[]), "team") == 0.0


def _weekly(rows):
    return pd.DataFrame(rows, columns=["pid", "team", "pos", "gw", "fp", "played"])


# ---- the skill the scores show ------------------------------------------------------------------------------


def _scores(rows):
    """{GWn: {manager: score}} from one list of weekly scores per manager."""
    weeks = len(next(iter(rows.values())))
    return {f"GW{w + 1}": {m: s[w] for m, s in rows.items()} for w in range(weeks)}


def test_only_proven_skill_moves_the_odds():
    # skill is what the spread of averages leaves after luck
    luck = skill.measure(_scores({"A": [90, 110, 90, 110], "B": [110, 90, 110, 90]}))
    assert luck["skill_sd"] == 0.0 and luck["weight"] == 0.0  # equal averages: nothing to trust
    steady = skill.measure(_scores({"A": [120, 121, 119, 120], "B": [80, 79, 81, 80]}))
    assert steady["weight"] > 0.99 and steady["between_sd"] == pytest.approx(28.28, abs=0.01)
    assert skill.measure(_scores({"A": [90], "B": [80]})) is None and skill.weight({}) == 0.0

    # the chance of luck alone: tiny for clear gaps, and not moved by a week that was high for everybody
    close = {"A": [90, 104, 95, 108], "B": [97, 92, 101, 96], "C": [99, 95, 110, 91]}
    lifted = {m: [v + up for v, up in zip(s, (0, 30, -20, 5), strict=True)] for m, s in close.items()}
    assert skill.gap_chance(_scores({"A": [120, 121, 119, 120], "B": [80, 79, 81, 80]})) < 0.001
    luck = skill.gap_chance(_scores(close))
    assert 0.5 < luck < 1 and skill.gap_chance(_scores(lifted)) == pytest.approx(luck)

    # only the skill the scores can vouch for is trusted
    assert skill.chi2_quantile(9) == pytest.approx(14.684, abs=0.05)  # ten managers
    assert skill.chi2_quantile(1) == pytest.approx(2.706, abs=0.1)
    # ten managers, levels 4 points apart: some spread, but not one that ten managers can vouch for after 6 weeks
    rows = {
        m: [100 + 4 * (i - 4.5) + 20 * ((w * (i + 2)) % 5 - 2) for w in range(6)] for i, m in enumerate("ABCDEFGHIJ")
    }
    m = skill.measure(_scores(rows))
    assert m["skill_low"] < m["skill_sd"] and m["weight"] < m["central_weight"]
    assert skill.weight(_scores(rows)) == m["weight"]

    # a gap with no skill behind it is an even game
    strong = [{"pos": "M", "mean": 9.0, "sd": 3.0, "p_play": 1.0}] * 11
    weak = [{"pos": "M", "mean": 6.0, "sd": 3.0, "p_play": 1.0}] * 11
    assert ms.win_chance(strong, range(11), weak) > 0.95
    assert ms.win_chance(strong, range(11), weak, 0.0) == pytest.approx(0.5, abs=0.01)
    assert ms.skill_shift(strong, weak, 0.25) == pytest.approx(-0.75 * 33.0)
    sides = {"average": 100.0, "spread": 10.0}, {"average": 90.0, "spread": 10.0}
    assert next_opponent.history_odds(*sides) > 0.7 and next_opponent.history_odds(*sides, 0.0) == 0.5


# ---- the backtest --------------------------------------------------------------------------------------------


def test_rewinding_keeps_only_what_was_known_that_week(state):
    before = mb.as_of(state, 6)
    assert before["meta"]["elapsed_gw"] == 6 and before["meta"]["weeks_loaded"][-1] == "GW6"
    assert [w["label"] for w in before["player_weeks"]][-1] == "GW6"
    assert set(before["matchups"]) == {f"GW{n}" for n in range(1, 7)}
    assert state["meta"]["elapsed_gw"] > 6  # the season itself is untouched


def _game(p, outcome, method="players"):
    return {method: p, "outcome": outcome}


def test_a_method_is_judged_from_the_favourites_side():
    # calibration reads each game from the favourites side
    games = [_game(0.6, 1.0), _game(0.4, 1.0), _game(0.7, 0.0), _game(0.52, 0.5)]
    bands = {b["lo"]: b for b in mb.calibration(games, "players")}
    assert bands[0.55]["games"] == 2 and bands[0.55]["won"] == 0.5  # 60% won; the 60% favourite (b) lost
    assert bands[0.65]["won"] == 0.0 and bands[0.5]["won"] == 0.5  # a draw is half a win for either side

    # a method that calls every game right beats the coin by more than luck
    games = [_game(0.9, 1.0), _game(0.1, 0.0)] * 10
    row = mb._method(games, "players")
    assert row["gap"] == pytest.approx(0.01 - 0.25) and row["gap_hi"] < 0
    assert (row["right"], row["called"]) == (20, 20)


def test_final_rosters_are_read_per_week_newest_pull_last(tmp_path):
    for name, team in (("final_rosters_gw2_2026-09-01.json", "Old"), ("final_rosters_gw2_2026-09-03.json", "New")):
        body = {"period": 2, "rosters": {"t1": {"teamName": team, "rosterItems": []}}}
        (tmp_path / name).write_text(json.dumps(body), encoding="utf-8")
    (tmp_path / "rosters_gw3.json").write_text("{}", encoding="utf-8")  # a live lock, not the final record
    got = loaders.load_final_rosters(tmp_path)
    assert list(got) == [2] and got[2]["rosters"]["t1"]["teamName"] == "New" and got[2]["ww"] == set()


def test_a_past_week_is_forecast_from_the_week_before_with_its_locked_squads(state, lg):
    locked = loaders.load_wire_snapshot()  # the frozen inputs predate Fantrax's final record: their own lock stands in
    assert locked is not None
    games, measured = mb.week_games(state, 9, locked, lg)
    assert measured is not None and 0 <= measured["weight"] <= 1
    assert {g["gw"] for g in games} == {"GW9"} and len(games) == len(state["matchups"]["GW9"])
    for g in games:
        assert all(0 <= g[m] <= 1 for m in mb.METHODS)
        assert g["outcome"] == forecasts.result(state["matchups"], "GW9", g["a"], g["b"])
    b = mb.board(state, lg, {9: locked})
    assert (
        b["weeks"] == ["GW9"] and b["games"] == len(games) and [m["method"] for m in b["methods"]] == list(mb.METHODS)
    )
    assert [c["method"] for c in b["calibration"]] == ["players", "history"]
    assert [w["gw"] for w in b["skill"]] == ["GW9"] and b["skill"][0]["weight"] == measured["weight"]
    assert mb.board(state, lg, {}) is None  # no locked rosters, nothing to test


def test_a_past_week_is_forecast_without_a_look_at_it_or_anything_after(mutable_state, state, lg):
    """Rewrite what happened in GW8 and GW9: GW8's forecast must not move, only how it turned out."""
    locked = loaders.load_wire_snapshot()
    honest, measured = mb.week_games(state, 8, locked, lg)
    for week in mutable_state["player_weeks"][-2:]:
        for i, line in enumerate(week["stats"].values()):
            line["FPts"] += 40.0 * (i % 5)
    for gw in ("GW8", "GW9"):
        for m in mutable_state["matchups"][gw]:
            m["awayFPts"], m["homeFPts"] = m["homeFPts"] * 3, m["awayFPts"]
    changed, measured_again = mb.week_games(mutable_state, 8, locked, lg)
    assert measured_again == measured
    assert [{k: g[k] for k in ("a", "b", *mb.METHODS)} for g in changed] == [
        {k: g[k] for k in ("a", "b", *mb.METHODS)} for g in honest
    ]
    assert [g["outcome"] for g in changed] != [g["outcome"] for g in honest]  # the rewrite did reach the results
