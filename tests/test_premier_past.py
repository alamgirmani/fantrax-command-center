"""What the Premier League's past seasons add to its forecast (kbp.analytics.premier_past), and the results on file."""

import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

from kbp.analytics import premier, premier_past
from kbp.ingest import loaders
from kbp.render.jinja_env import ENV
from tests.page_text import flowing

REFERENCE = Path(__file__).resolve().parents[1] / "data" / "reference"  # the real files: they do not change
CLUBS = [f"C{i}" for i in range(10)]


def _played(level, seed, clubs=CLUBS):
    """Every club at home to every other once, their strengths as in `level`."""
    rng = np.random.default_rng(seed)
    games = [(h, a) for h in clubs for a in clubs if h != a]
    rng.shuffle(games)
    return [
        {
            "home": h,
            "away": a,
            "neutral": False,
            "hg": int(rng.poisson(np.exp(0.4 + level[h] - level[a]))),
            "ag": int(rng.poisson(np.exp(0.2 + level[a] - level[h]))),
        }
        for h, a in games
    ]


@pytest.fixture(scope="module")
def results():
    """Three seasons of clubs that stay what they are, but for the last, sent down for a weak one each time."""
    level = {c: 0.45 - 0.1 * i for i, c in enumerate(CLUBS)}
    out = {}
    for k, season in enumerate(("2020-21", "2021-22", "2022-23")):
        clubs = [*CLUBS[:-1], f"UP{k}"]
        out[season] = _played({**level, f"UP{k}": -0.5}, k, clubs)
    return out


def test_a_club_starts_from_last_season_and_one_that_came_up_from_what_such_clubs_were(results):
    strengths = premier_past.rated(results)
    begin = premier_past.start(strengths, "2023-24", ["C0", "C8", "NEW"])
    assert begin.pull == premier_past.SURE and begin.attack["C0"] > 0 > begin.attack["C8"]
    assert begin.attack["C0"] == pytest.approx(premier_past.CARRY * strengths["2022-23"]["C0"][0])
    assert begin.attack["NEW"] < 0 and begin.defence["NEW"] < 0
    assert premier_past.start(strengths, "2030-31", CLUBS) is premier.LEVEL  # the season before is not on file
    only = {"2020-21": strengths["2020-21"]}
    assert premier_past.start(only, "2021-22", ["NEW"]).attack["NEW"] == 0.0  # nobody has come up yet


def test_past_seasons_are_called_game_by_game_from_the_games_before(results):
    told = premier_past.called(results, premier_past.rated(results))
    assert (told["seasons"], told["games"]) == (2, 2 * (90 - 5 * premier_past.FIRST))  # ten clubs, five games a round
    assert told["sheets"]["said"] == pytest.approx(told["sheets"]["came"], abs=0.08)
    assert told["picks"]["said"] == pytest.approx(told["picks"]["came"], abs=0.12) and 0 < told["score"] < 0.3
    assert premier_past.called({"2020-21": results["2020-21"]}, premier_past.rated(results)) is None
    said = {"home_sheet": 0.4, "away_sheet": 0.2, "win": 0.5, "draw": 0.3, "loss": 0.2, "score": [1, 0]}
    home, level = {**said, "pick": 0, "chance": 0.5}, {**said, "pick": 1, "chance": 0.3}
    sheet = pytest.approx(0.3)
    assert premier_past._came(home, {"hg": 1, "ag": 0}) == (sheet, 0.5, 0.5, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert premier_past._came(home, {"hg": 0, "ag": 0}) == (sheet, 1.0, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    assert premier_past._came(level, {"hg": 0, "ag": 0}) == (sheet, 1.0, 0.3, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0)
    assert premier_past._came(level, {"hg": 1, "ag": 0}) == (sheet, 0.5, 0.3, 0.0, 1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0)
    assert premier_past._came(home, {"hg": 0, "ag": 2})[-2:] == (1.0, 1.0)  # the side that lost was picked
    assert premier_past._came(level, {"hg": 0, "ag": 2})[-2:] == (0.0, 1.0)  # and would have been, but for the draw


def test_starting_from_last_season_beats_starting_level_where_clubs_stay_what_they_are(results):
    told = premier_past.tested(results, premier_past.rated(results))
    assert told["seasons"] == 2 and told["better"] == 2
    first, *_, last = told["rows"]
    assert first["round"] == 0 and first["told"] < first["level"] - 1 and last["level"] < first["level"]
    assert premier_past.tested({"2020-21": results["2020-21"]}, {}) is None


def test_what_a_season_took_is_read_off_its_final_table():
    clubs = [f"C{i:02}" for i in range(20)]
    # the club listed first wins, so points fall by six a place
    games = [
        {"home": h, "away": a, "neutral": False, "hg": int(h < a), "ag": int(a < h)}
        for h in clubs
        for a in clubs
        if h != a
    ]
    [row] = premier_past.finishes({"2020-21": games})
    assert row == {
        "season": "2020-21", "champion": "C00", "first": 114, "second": 108, "top": 96, "safe": 18, "down": 12,
    }  # fmt: skip


def test_the_results_on_file_are_whole_and_agree_with_fantraxs_goals_conceded():
    results = loaders.load_results(REFERENCE / "premier_results.csv")
    assert list(results) == ["2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
    for season, games in results.items():
        assert len(games) == 380 == len({(g["home"], g["away"]) for g in games}), season
    for season, code in (("2020-21", "2021"), ("2021-22", "2122"), ("2022-23", "2223"), ("2023-24", "2324")):
        conceded, moved = defaultdict(int), set()
        with open(REFERENCE / "stats_2627" / f"gk_{code}.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                clubs = r["Team"].split("/")
                conceded[clubs[0]] += int(r["GA"])
                moved |= set(clubs) if len(clubs) > 1 and int(r["GP"]) else set()
        table = premier.tally(results[season], sorted({g["home"] for g in results[season]}))
        stayed = [c for c in table if c not in moved]
        assert len(stayed) >= 14 and all(conceded[c] == table[c]["ga"] for c in stayed), season
        assert sum(conceded.values()) == sum(r["ga"] for r in table.values())
    assert loaders.load_results(REFERENCE / "nothing.csv") == {}


def test_the_card_says_what_past_seasons_add(board_data, results):
    pl = board_data["premier"]
    page = ENV.get_template("premier.html.j2")
    assert pl["past"] is None and "What past seasons add" not in page.render(pl=pl, names=premier.NAMES, backs={})
    past = {
        "tested": premier_past.tested(results, premier_past.rated(results)),
        "called": {
            "seasons": 5,
            "games": 1650,
            "score": 0.1,
            "sheets": {"said": 0.26, "came": 0.25},
            "picks": {"said": 0.53, "came": 0.52},
            "likeliest": 0.53,
            "lost": {"picked": 0.16, "likeliest": 0.24},
            "draws": {"picked": 0.17, "held": 0.25, "came": 0.24, "better": False},
        },
        "finishes": premier_past.finishes(results),
        "carry": premier_past.CARRY,
    }
    mine = {"Me": [{"name": "Ann", "against": "ARS", "home": False, "chance": 0.32}]}
    html = flowing(page.render(pl={**pl, "past": past}, names=premier.NAMES, backs=mine))
    assert "clean sheets were given 26% on average and 25% came" in html
    assert "A draw was called in 17% of the games and came in 25% of those, against 24% of all games" in html
    assert "not as a tip" in html and "picked the side that lost in 24% of the games, not 16%" in html
    past["called"]["draws"] = {"picked": 0.17, "held": 0.4, "came": 0.24, "better": True}
    assert "not as a tip" not in page.render(pl={**pl, "past": past}, names=premier.NAMES, backs={})
    past["called"]["draws"] = {"picked": 0.0, "held": 0.0, "came": 0.24, "better": False}
    assert "No draw was called" in page.render(pl={**pl, "past": past}, names=premier.NAMES, backs={})
    assert "Ann <b>32%</b>" in html and "(at Arsenal)" in html
    assert "What past seasons add" in html and "no games yet" in html and "2020-21" in html


def test_a_forecast_is_off_by_the_points_a_win_and_a_draw_are_worth(monkeypatch):
    """Two clubs, one game left: said 50% to win and 30% to draw, the home side then wins it."""
    monkeypatch.setattr(premier, "expected", lambda left, clubs, told: [(1.0, 1.0)] * len(left))
    monkeypatch.setattr(premier, "chances", lambda h, a: (0.5, 0.3, 0.2))
    first = {"home": "A", "away": "B", "neutral": False, "hg": 5, "ag": 0}

    def off(hg, ag):
        games = [first, {**first, "hg": hg, "ag": ag}]
        return premier_past._miss(games, ["A", "B"], 1, premier.LEVEL)

    # expected 1.8 and 0.9 points; got 3 and 0, then 1 and 1, then 0 and 3
    assert [off(2, 0), off(1, 1), off(0, 1)] == pytest.approx([(1.2 + 0.9) / 2, (0.8 + 0.1) / 2, (1.8 + 2.1) / 2])


def test_a_past_season_is_forecast_from_whole_rounds_and_told_the_latest_first(results, monkeypatch):
    asked = []
    monkeypatch.setattr(premier_past, "_miss", lambda games, clubs, played, begin: asked.append(played) or 1.0)
    rows = premier_past.tested(results, premier_past.rated(results))["rows"]
    assert [r["round"] for r in rows] == [0, 5, 10, 16, 22, 30]
    assert asked == [5 * r["round"] for r in rows for _ in range(4)]  # five games a round of ten clubs; twice, two ways
    assert [r["season"] for r in premier_past.finishes(results)] == ["2022-23", "2021-22", "2020-21"]


def test_level_clubs_are_placed_by_goal_difference_then_goals():
    def game(home, away, hg, ag):
        return {"home": home, "away": away, "neutral": False, "hg": hg, "ag": ag}

    # A and B both win once at 2-0 and 3-1, C wins by one; the others lose
    games = [game("A", "X", 2, 0), game("B", "Y", 3, 1), game("C", "Z", 9, 8), game("X", "A", 0, 0)]
    games += [game("Y", "B", 0, 0), game("Z", "C", 0, 0)]
    assert premier_past.finishes({"2020-21": games})[0]["champion"] == "B"
    games[0] = game("A", "X", 3, 0)
    assert premier_past.finishes({"2020-21": games})[0]["champion"] == "A"


def test_a_seasons_forecast_never_reads_its_own_results_or_later_ones(results, monkeypatch):
    read, known = [], (None, {}, results["2022-23"], [*CLUBS[:-1], "UP2"])
    monkeypatch.setattr(premier, "rebuilt", lambda state: known)
    monkeypatch.setattr(premier, "board", lambda *given: {"measures": [{"key": "finishing", "repeats": 0.2}]})
    monkeypatch.setattr(premier, "seasons", lambda *given, **more: None)
    monkeypatch.setattr(premier_past.premier_what_if, "cases", lambda *given: {})
    monkeypatch.setattr(premier_past, "rated", lambda earlier: read.append(list(earlier)) or {})
    told = premier_past.board({}, results, "2021-22")
    assert read == [["2020-21"]] and [r["season"] for r in told["past"]["finishes"]] == ["2020-21"]
    assert told["what_if"] == {"carries": 0.2}  # one number for what finishing repeats, wherever it is told
    assert premier_past.board({}, results, "2020-21")["past"] is None
