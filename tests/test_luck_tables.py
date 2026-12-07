"""The ghost-opponent league tables and the experiment that compares them."""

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


def test_the_board_is_empty_without_matchups(one_week):
    assert L.board({}) is None
    thin = L.board(one_week)
    assert thin["weeks"] == 1
    assert [r["manager"] for r in thin["by_week"][-1]["rows"]] == [
        "A",
        "C",
        "B",
        "D",
    ]  # real table order (ties split by points scored)


def test_the_gw9_board(state, golden):
    board = L.board(state["matchups"])
    assert board["weeks"] == 9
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


def test_the_edge_lab_no_longer_carries_the_tables(state, lg):
    assert "luck_tables" not in edge_lab.board(state, lg)


def test_the_league_tables_tab_has_every_gameweek_and_the_projection(season, board_data):
    import importlib

    html = importlib.import_module("kbp.render.tabs.league_tables").build_page(season, board_data)
    assert 'id="tab-leaguetables"' in html and "Real<br>pts" in html
    assert "Which method is better?" not in html and "Place after every gameweek" not in html
    assert "Where each table finishes" in html and html.count('id="ltp-') == 4
    assert all(f'id="lt-GW{n}"' in html for n in range(1, 10))
    assert 'id="lt-GW9">' in html and 'id="lt-GW8" hidden>' in html  # the latest week shows, the others wait


def test_the_league_tables_tab_without_matchups_says_so(season):
    import importlib

    html = importlib.import_module("kbp.render.tabs.league_tables").build_page(season, {"luck_tables": None})
    assert "Needs one week of matchups" in html and "ltPicker" not in html


def test_past_seasons_get_every_gameweek_newest_first_with_each_tables_winner(state):
    from kbp.analytics import table_board

    old = {"2024-25": state["matchups"], "2025-26": state["matchups"], "2023-24": {}}
    past = table_board.past(old)["seasons"]
    assert table_board.past({}) is None and table_board.past({"2023-24": {}}) is None
    assert [p["season"] for p in past] == ["2025-26", "2024-25"]  # a season with no weeks is left out
    final = L.board(state["matchups"])["by_week"][-1]["rows"]
    assert past[0]["winners"]["h2h"] == next(r["manager"] for r in final if r["h2h"]["rank"] == 1)
    assert set(past[0]["winners"]) == {"h2h", "mean", "median", "allplay"}
    assert "projection" not in past[0]  # a finished season has nothing left to project


def test_the_league_tables_tab_switches_between_this_season_and_past_ones(season, board_data, state):
    import importlib

    from kbp.analytics import table_board

    tab = importlib.import_module("kbp.render.tabs.league_tables")
    bare = tab.build_page(season, board_data)
    assert 'id="ltSeason"' not in bare and bare.count('class="lt-season"') == 1
    past = table_board.past({"2025-26": state["matchups"]})
    assert past is not None
    html = tab.build_page(season, {**board_data, "past_tables": past})
    assert 'id="ltSeason"' in html and 'data-season="2025-26" hidden>' in html
    assert 'id="lt-GW9">' in html and 'id="lt-2025-26-GW9">' in html and 'id="lt-2025-26-GW8" hidden>' in html
    assert "2025-26, final after GW9." in html
    split = {**past["seasons"][0], "winners": {"h2h": "A", "mean": "B", "median": "A", "allplay": "C"}}
    mixed = tab.build_page(season, {**board_data, "past_tables": {"seasons": [split]}})
    assert "Won the real table: <b>A</b>; + mean: <b>B</b>" in mixed and "won all four" not in mixed
    same = tab.build_page(
        season, {**board_data, "past_tables": {"seasons": [{**split, "winners": dict.fromkeys(split["winners"], "A")}]}}
    )
    assert "<b>A</b> won all four tables." in same


def test_the_points_and_place_columns_sort(season, board_data):
    import importlib
    import re

    html = importlib.import_module("kbp.render.tabs.league_tables").build_page(season, board_data)
    week = re.search(r"<thead><tr>(.*?)</tr></thead>", html).group(1)
    sortable = re.findall(r'<th[^>]*data-sort="(asc|desc)"[^>]*>(.*?)</th>', week)
    assert [label for _, label in sortable] == [
        "Manager", "GW1<br>score", "Real<br>pts", "pts", "place", "pts", "place", "All-play<br>place"
    ]  # fmt: skip
    assert all(d == "desc" for d, label in sortable if "pts" in label or "score" in label)  # most points first
    assert all(d == "asc" for d, label in sortable if "place" in label)  # first place first
    assert 'data-sort="desc">Expected<br>final pts' in html and "th[data-sort]" in html
