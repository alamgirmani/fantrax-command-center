"""The ghost-opponent league tables and the experiment that compares them."""

import numpy as np
import pytest

from kbp.analytics import edge_lab
from kbp.analytics import luck_tables as L
from kbp.domain import standings

TEAMS = ["A", "B", "C", "D"]


def _matchup(gw, away, home, af, hf):
    ar, hr = standings.matchup_results(af, hf)
    return {"gw": gw, "away": away, "home": home, "awayFPts": af, "homeFPts": hf, "awayResult": ar, "homeResult": hr}


def _season(weeks, scores_by_week):
    """A four-team league: A-B and C-D play each other every week, scores as given (A, B, C, D)."""
    return {
        f"GW{n}": [_matchup(f"GW{n}", "A", "B", s[0], s[1]), _matchup(f"GW{n}", "C", "D", s[2], s[3])]
        for n, s in zip(range(1, weeks + 1), scores_by_week, strict=True)
    }


@pytest.fixture
def one_week():
    return _season(1, [(100.0, 60.0, 80.0, 40.0)])  # mean 70, median 70


def test_weeks_come_out_in_gameweek_order_with_every_manager_scored():
    mu = {**_season(1, [(1, 2, 3, 4)]), **_season(10, [(1, 2, 3, 4)] * 10)}
    mu = {"GW10": mu["GW10"], "GW2": mu["GW2"], "GW1": mu["GW1"]}
    assert list(L.week_scores(mu)) == ["GW1", "GW2", "GW10"]
    assert L.week_scores(mu)["GW1"] == {"A": 1, "B": 2, "C": 3, "D": 4}


def test_each_table_plays_the_games_it_promises(one_week):
    scores = L.week_scores(one_week)
    games = {t: L.game_results(one_week, scores, t) for t in ("h2h", "mean", "median", "allplay")}
    assert [len(games[t]["A"]["GW1"]) for t in games] == [1, 2, 2, 3]  # three rivals in a four-team league
    assert games["h2h"]["A"]["GW1"] == ["w"] and games["h2h"]["B"]["GW1"] == ["l"]
    assert games["mean"]["A"]["GW1"] == ["w", "w"] and games["mean"]["B"]["GW1"] == ["l", "l"]  # B 60 < mean 70
    assert games["mean"]["C"]["GW1"] == ["w", "w"] and games["mean"]["D"]["GW1"] == ["l", "l"]


def test_a_season_of_38_gameweeks_is_76_matches():
    season = _season(38, [(100.0, 60.0, 80.0, 40.0)] * 38)
    scores = L.week_scores(season)
    games = L.game_results(season, scores, "mean")
    assert all(L._played(g) == 76 for g in games.values())


def test_a_score_equal_to_the_ghost_is_a_draw():
    week = _season(1, [(70.0, 70.0, 70.0, 70.0)])
    games = L.game_results(week, L.week_scores(week), "mean")
    assert games["A"]["GW1"] == ["d", "d"]
    assert L.points(games["A"]) == 2


def test_the_median_of_an_even_field_is_the_mean_of_the_two_middle_scores():
    assert L._ghost("median", {"A": 10, "B": 20, "C": 30, "D": 100}) == 25
    assert L._ghost("mean", {"A": 10, "B": 20, "C": 30, "D": 100}) == 40


def test_ties_in_the_table_are_split_by_points_scored():
    season = _season(2, [(100.0, 60.0, 80.0, 40.0), (60.0, 100.0, 40.0, 80.0)])
    scores = L.week_scores(season)
    rows = L._table_rows(L.game_results(season, scores, "h2h"), scores, L.game_results(season, scores, "allplay"))
    by = {r["manager"]: r for r in rows}
    assert by["A"]["pts"] == by["B"]["pts"] == 3 and by["A"]["pf"] == by["B"]["pf"]  # a true tie keeps both rows
    assert [r["rank"] for r in rows] == [1, 2, 3, 4]


def test_luck_is_table_points_minus_what_all_play_predicts():
    season = _season(1, [(100.0, 60.0, 80.0, 40.0)])
    scores = L.week_scores(season)
    allplay = L.game_results(season, scores, "allplay")
    rows = L._table_rows(allplay, scores, allplay)
    assert all(r["luckPts"] == 0 for r in rows)
    assert L.luck_spread(allplay, allplay) == 0


# ---- the measures --------------------------------------------------------------------------------------------


def test_reliability_is_one_for_managers_who_never_vary_and_none_without_spread():
    steady = np.array([[1.0, 1.0, 1.0], [3.0, 3.0, 3.0], [5.0, 5.0, 5.0]])
    assert L._reliability(steady) == pytest.approx(1.0)
    assert L._reliability(np.ones((3, 4))) is None


def test_reliability_is_negative_when_weeks_differ_more_than_managers():
    noisy = np.array([[0.0, 6.0, 0.0, 6.0], [6.0, 0.0, 6.0, 1.0], [0.0, 6.0, 6.0, 0.0]])
    assert L._reliability(noisy) < 0


def test_the_observed_measures_wait_for_enough_weeks(one_week):
    scores = L.week_scores(one_week)
    results = {t: L.game_results(one_week, scores, t) for t in ("h2h", "mean", "median", "allplay")}
    assert L.observed(results, scores) is None


def test_validity_is_high_when_table_points_follow_points_scored():
    rng = np.random.default_rng(1)
    skill = np.array([[0.0], [10.0], [20.0], [30.0], [40.0], [50.0], [60.0], [70.0], [80.0], [90.0]])
    scored = skill + rng.normal(0, 1, (10, 8))
    assert L._validity(scored / 10, scored, np.random.default_rng(0)) > 0.9


def test_the_simulation_is_repeatable_and_ranks_the_tables_sensibly():
    scores = L.week_scores(
        _season(8, [(100 + 7 * n % 11, 60 + 3 * n % 13, 80 + 5 * n % 9, 40 + 2 * n % 7) for n in range(8)])
    )
    a, b = L.simulate(scores, 38, 6.0), L.simulate(scores, 38, 6.0)
    assert a == b  # same seed, same seasons
    assert (
        a["allplay"]["corr"] > a["h2h"]["corr"]
        and a["mean"]["corr"] > a["h2h"]["corr"]
        and a["median"]["corr"] > a["h2h"]["corr"]
    )
    assert a["points"]["corr"] >= a["allplay"]["corr"] - 0.02  # the table with no schedule at all is the ceiling
    assert 0 <= a["h2h"]["leader"] <= 1


def _fake(diff, se, beat=True):
    run = {
        "h2h": {"corr": 0.5},
        "mean": {"corr": 0.7 if beat else 0.4},
        "median": {"corr": 0.7},
        "mean_minus_median": {"diff": diff, "se": se},
    }
    return {"38": {"6.0": run}}


def test_the_verdict_names_the_better_table_and_whether_the_gap_is_real():
    assert L.verdict(_fake(0.03, 0.005), 38, 6.0) == {
        "best": "mean",
        "diff": 0.03,
        "decisive": True,
        "both_beat_real": True,
    }
    close = L.verdict(_fake(-0.004, 0.005), 38, 6.0)
    assert close["best"] == "median" and not close["decisive"]
    assert not L.verdict(_fake(0.03, 0.005, beat=False), 38, 6.0)["both_beat_real"]


def test_the_board_is_empty_without_matchups_and_skips_the_simulation_on_a_thin_season(one_week):
    assert L.board({}) is None
    thin = L.board(one_week)
    assert thin["weeks"] == 1 and thin["simulation"] is None and thin["verdict"] is None and thin["observed"] is None
    assert [r["manager"] for r in thin["by_week"][-1]["rows"]] == [
        "A",
        "C",
        "B",
        "D",
    ]  # real table order (ties split by points scored)


def test_the_gw9_board(state, golden):
    board = L.board(state["matchups"])
    assert board["weeks"] == 9 and board["verdict"]["both_beat_real"]
    golden("luck_tables_gw9", board)


def test_every_gameweek_has_its_own_tables_and_the_last_is_the_season_so_far(state):
    board = L.board(state["matchups"])
    assert [w["gw"] for w in board["by_week"]] == [f"GW{n}" for n in range(1, 10)]
    first, last = board["by_week"][0], board["by_week"][-1]
    assert all(r["mean"]["played"] == 2 and r["allplay"]["played"] == 9 for r in first["rows"])
    assert all(r["mean"]["played"] == 18 for r in last["rows"])
    for r in first["rows"]:  # a manager beat the mean ghost exactly when his week's score was above the mean
        assert (r["week"]["mean"] == "w") == (r["week"]["score"] > first["ghost"]["mean"])
    assert sum(r["week"]["median"] == "w" for r in first["rows"]) == 5


def test_the_places_path_ends_where_the_latest_table_stands(state):
    board = L.board(state["matchups"])
    last = {r["manager"]: r for r in board["by_week"][-1]["rows"]}
    for table, paths in board["trajectory"].items():
        assert all(len(p) == 9 for p in paths.values())
        assert {m: p[-1] for m, p in paths.items()} == {m: last[m][table]["rank"] for m in last}


def test_the_edge_lab_no_longer_carries_the_tables(state, lg):
    assert "luck_tables" not in edge_lab.board(state, lg)


def test_the_league_tables_tab_has_every_gameweek_and_the_comparison(season, board_data):
    import importlib

    html = importlib.import_module("kbp.render.tabs.league_tables").build_page(season, board_data)
    assert 'id="tab-leaguetables"' in html and "Which method is better?" in html and "Real<br>pts" in html
    assert "Where each table finishes" in html and html.count('id="ltp-') == 4
    assert all(f'id="lt-GW{n}"' in html for n in range(1, 10))
    assert 'id="lt-GW9">' in html and 'id="lt-GW8" hidden>' in html  # the latest week shows, the others wait
    verdict = board_data["luck_tables"]["verdict"]
    assert ("are not clearly different" in html) == (not verdict["decisive"])


def test_the_league_tables_tab_without_matchups_says_so(season):
    import importlib

    html = importlib.import_module("kbp.render.tabs.league_tables").build_page(season, {"luck_tables": None})
    assert "Needs one week of matchups" in html and "ltPicker" not in html
