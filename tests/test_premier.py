"""The real Premier League rebuilt and forecast (kbp.analytics.premier)."""

import itertools

import numpy as np
import pandas as pd
import pytest

from kbp.analytics import premier as pl
from kbp.analytics import premier_what_if as wi

CLUBS = ["A", "B", "C", "D", "E", "F"]
LEVEL = {"A": 0.6, "B": 0.3, "C": 0.1, "D": -0.1, "E": -0.3, "F": -0.6}


def _season(rounds, seed=1):
    """Games between clubs whose attack and defence are both LEVEL."""
    rng, pairs = np.random.default_rng(seed), list(itertools.permutations(CLUBS, 2))
    rng.shuffle(pairs)
    return [
        {
            "gw": 1 + k // 3,
            "home": h,
            "away": a,
            "neutral": False,
            "hg": int(rng.poisson(np.exp(0.45 + LEVEL[h] - LEVEL[a]))),
            "ag": int(rng.poisson(np.exp(0.2 + LEVEL[a] - LEVEL[h]))),
        }
        for k, (h, a) in enumerate(pairs[: 3 * rounds])
    ]


def _row(team, gw, goals=0, own=0, let_in=0, pos="G"):
    return {"team": team, "gw": gw, "pos": pos, "G": goals, "OG": own, "GA": let_in, "KP": 5, "SOT": 4, "AER": 3}


def test_results_come_from_goals_and_a_round_without_fixtures_only_when_one_pairing_fits():
    scores = {"A": (2, 0), "B": (0, 2), "C": (1, 3), "D": (3, 1)}
    df = pd.DataFrame([_row(c, gw, goals=g, let_in=a) for gw in (1, 2) for c, (g, a) in scores.items()])
    named = {"A": ("B", "H"), "B": ("A", "A"), "C": ("D", "A"), "D": ("C", "H")}
    games = pl.matches(df[df.gw == 1], {1: named})
    assert [(g["home"], g["away"], g["hg"], g["ag"], g["neutral"]) for g in games] == [
        ("A", "B", 2, 0, False),
        ("D", "C", 3, 1, False),
    ]
    assert pl.matches(df, {1: named})[2:] == []  # the only fit repeats a game already played
    assert {(g["home"], g["away"]) for g in pl.matches(df[df.gw == 2].assign(gw=1), {})} == {("A", "B"), ("C", "D")}
    level = pd.DataFrame([_row(c, 1, goals=1, let_in=1) for c in scores])
    assert pl.matches(level, {}) == []  # every pairing fits, so none is believed


def test_the_ratings_find_the_better_clubs_and_the_chances_add_up():
    strengths, spread = pl.fit(_season(10), CLUBS)
    attack, defence = strengths[2:8], strengths[8:]
    assert np.corrcoef(attack + defence, list(LEVEL.values()))[0, 1] > 0.8 and (np.diag(spread) > 0).all()
    win, draw, loss = pl.chances(2.0, 1.0)
    assert win + draw + loss == pytest.approx(1) and win > loss
    assert [pl.likeliest(2.3, 0.9, how) for how in (0, 1, 2)] == [[2, 0], [1, 1], [1, 2]]
    assert pl.chances(1.3, 1.3)[0] == pytest.approx(pl.chances(1.3, 1.3)[2])


def test_every_club_still_plays_every_game_it_has_left():
    games = _season(6)
    games[0]["neutral"] = True  # its venue is unknown, so the return game's is too
    left = pl.to_come(games, CLUBS)
    assert len(left) + len(games) == 30 and sum(g["neutral"] for g in left) == 1
    met = [tuple(sorted((g["home"], g["away"]))) for g in games + left]
    assert all(met.count(p) == 2 for p in itertools.combinations(CLUBS, 2))
    played = pl.seasons(games, CLUBS, 200)
    points, places = played.points, pl.placed(played.merits)
    now = pl.tally(games, CLUBS)
    assert (points >= [now[c]["pts"] for c in CLUBS]).all() and (np.sort(places, axis=1) == np.arange(1, 7)).all()
    assert (pl.seasons(games, CLUBS, 200).points == points).all()  # the same games give the same forecast


def test_better_finishing_helps_that_club_and_nothing_changed_is_the_forecast():
    rng = np.random.default_rng(0)
    rate = np.full(20000, 1.5)
    goals = rng.poisson(rate)
    assert (wi.rescored(goals, rate, 1.0, rng) == goals).all()
    assert (wi.rescored(goals, rate, 1.4, rng) >= goals).all() and (wi.rescored(goals, rate, 0.6, rng) <= goals).all()
    assert [round(wi.rescored(goals, rate, k, rng).mean(), 1) for k in (0.6, 1.4)] == [0.9, 2.1]
    s = pl.seasons(_season(6), CLUBS, 400)
    places = pl.placed(s.merits)
    points, place = wi._case(s, 5, 1.0, 1.0, rng)
    assert (points == s.points[:, 5]).all() and (place == places[:, 5]).all()
    better, higher = wi._case(s, 5, 1.6, 0.6, rng)
    assert (better >= points).all() and better.mean() > points.mean() and (higher <= place).all()
    assert wi._targets({"a": 0.5, "b": 0.25, "c": 0.0}, 0.3)["b"] == {"own": 1.0, "average": 1.2, "best": 2.0}


def test_a_round_has_as_many_draws_as_its_chances_add_up_to_where_they_give_up_the_least():
    said = np.array([[0.60, 0.20, 0.20], [0.38, 0.24, 0.38], [0.35, 0.28, 0.37], [0.25, 0.27, 0.48]])
    picks, given_up = pl.calls(said)
    assert picks.tolist() == [0, 0, 1, 2]  # 0.99 of a draw: one, where the favourite is 9 points ahead
    assert given_up.tolist() == pytest.approx([0.40, 0.14, 0.09, 0.21])
    picks, _ = pl.calls(np.vstack([said, said]))
    assert picks.tolist() == [0, 0, 1, 2, 0, 0, 1, 2]  # twice the games, twice the draws
    assert pl.calls(said[:1])[0].tolist() == [0] and pl.calls(np.empty((0, 3)))[0].tolist() == []


def test_no_other_way_to_call_so_many_draws_expects_more_of_the_round_to_be_right():
    said = np.random.default_rng(3).dirichlet([4, 2.5, 3], 7)
    picks, _ = pl.calls(said)
    draws = int((picks == 1).sum())
    assert draws == round(said[:, 1].sum()) and draws > 0
    right = [
        sum(said[g, 1] if g in level else said[g].max() for g in range(7))
        for level in itertools.combinations(range(7), draws)
    ]
    assert said[np.arange(7), picks].sum() == pytest.approx(max(right))


def test_each_game_of_a_round_says_its_call_and_what_a_draw_gives_up():
    level = np.zeros(2 + 2 * 4)
    clubs = ["A", "B", "C", "D"]
    pairs = [{"home": h, "away": a, "neutral": False} for h, a in ("AB", "CD")]
    level[2] = 1.0  # A scores far more than anybody
    told = {g["home"]: g for g in pl.called(pairs, clubs, level, [])}
    assert told["A"]["pick"] == 0 and told["A"]["chance"] == told["A"]["win"]
    assert told["C"]["pick"] in (0, 1, 2) and told["C"]["given_up"] < told["A"]["given_up"]
    assert told["C"]["given_up"] == max(told["C"]["win"], told["C"]["loss"], told["C"]["draw"]) - told["C"]["draw"]
    assert pl.called([], clubs, level, []) == []


def test_the_last_three_games_move_the_next_one_a_little():
    def game(hg, ag):
        return {"home": "A", "away": "B", "neutral": False, "hg": hg, "ag": ag}

    lately = pl._lately([game(0, 9), game(2, 0), game(1, 0), game(0, 0)], ["A", "B", "C"])
    assert lately == {"A": 1.0, "B": -1.0, "C": 0.0}
    [(home, away)] = pl.rates([game(0, 0)], ["A", "B", "C"], np.zeros(8), lately)
    assert (home, away) == (pytest.approx(np.exp(2 * pl.SWAY)), pytest.approx(np.exp(-2 * pl.SWAY)))
    assert pl.rates([], ["A"], np.zeros(4), {}).shape == (0, 2)


def test_the_range_is_the_narrowest_that_holds_its_share():
    points = np.array([0.0] + [5.0] * 4 + [6.0] * 4 + [20.0])
    assert pl.narrowest(points, 0.8) == (5.0, 6.0) and pl.narrowest(points, 1.0) == (0.0, 20.0)


def test_the_forecast_is_tested_on_later_weeks_only():
    r = pl.tested(_season(10), CLUBS)
    assert r is not None and r["games"] == 18 and 0 < r["ours"] < 0.5 and set(r["points"]) == {"ours", "pace", "level"}
    assert 0 <= r["half"] <= r["inside"] <= 1
    assert pl.tested(_season(pl.FIRST), CLUBS) is None
    assert pl._off((1.0, 0.0, 0.0), 0) == 0 and pl._off((1.0, 0.0, 0.0), 2) == 1


def test_the_board_and_the_page_hold_the_whole_league(board_data, season):
    from kbp.render.tabs import premier as tab

    b = board_data["premier"]
    table = b["table"]
    assert len(table) == 20 and not b["missing"] and b["games"] == 10 * b["through"]
    assert sum(r["champion"] for r in table) == pytest.approx(1) and sum(r["down"] for r in table) == pytest.approx(3)
    assert sorted(r["place"] for r in table) == list(range(1, 21)) and all(
        r["low"] <= r["likely_low"] <= r["expected"] + 1 and r["expected"] - 1 <= r["likely_high"] <= r["high"]
        for r in table
    )
    assert sum(r["gf"] for r in table) == sum(r["ga"] for r in table)
    w = b["what_if"]
    own = {r["club"]: r["cases"]["own-own"] for r in w["clubs"]}
    assert all(
        own[r["club"]]["points"] == pytest.approx(r["expected"]) and own[r["club"]]["down"] == pytest.approx(r["down"])
        for r in table
    )
    assert all(
        sum(c["places"]) == pytest.approx(1, abs=0.01) and c["great"] <= c["good"]
        for r in w["clubs"]
        for c in r["cases"].values()
    )
    was = b["called"]
    assert (
        was["gw"] == b["through"] and len(was["games"]) == 10 and was["right"] == sum(g["right"] for g in was["games"])
    )
    assert sum(r["moved"]["champion"] for r in table) == pytest.approx(0, abs=1e-9)  # what one club gains another loses
    html = tab.build_page(season, board_data)
    assert "Last round:" in html and html.count("pl-move") > 10
    assert all(r["name"] in html for r in table) and "Clean sheet" in html
    assert "Needs five weeks" in tab.build_page(season, {"premier": None})


def test_a_week_is_forecast_without_a_look_at_it_or_anything_after():
    games = _season(10)
    rewritten = [{**g, "hg": g["ag"] + 3, "ag": g["hg"]} if g["gw"] >= 6 else g for g in games]
    honest, changed = (pl._week_test(played, CLUBS, 6, pl.LEVEL) for played in (games, rewritten))
    assert [r["said"] for r in changed] == [r["said"] for r in honest]
    assert [r["ours"] for r in changed] != [r["ours"] for r in honest]  # the rewrite did reach the results


def test_a_manager_sees_the_clean_sheets_of_his_own_backs():
    from kbp.render.tabs import premier as tab

    game = {"home": "ARS", "away": "FUL", "home_sheet": 0.4, "away_sheet": 0.1}
    held = [("Ann", "D", "FUL", "Me"), ("Bob", "G", "ARS", "Me"), ("Cy", "M", "ARS", "Me"), ("Di", "D", "ARS", "wire")]
    players = [dict(zip(("name", "pos", "team", "owner"), p, strict=True)) for p in held]
    assert tab._backs({"next": [game]}, {"players": players}) == {
        "Me": [
            {"name": "Bob", "against": "FUL", "home": True, "chance": 0.4},
            {"name": "Ann", "against": "ARS", "home": False, "chance": 0.1},
        ]
    }
    assert tab._backs({"next": [game]}, None) == {}


def test_halves_with_nothing_to_tell_clubs_apart_are_not_alike():
    assert pl._alike({"a": 1.0, "b": 2.0}, {"a": 3.0, "b": 5.0}, ["a", "b"]) == pytest.approx(1)
    assert pl._alike({"a": 1.0, "b": 1.0}, {"a": 3.0, "b": 5.0}, ["a", "b"]) == 0.0
