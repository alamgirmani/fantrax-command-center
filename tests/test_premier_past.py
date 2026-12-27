"""What the Premier League's past seasons add to its forecast (kbp.analytics.premier_past), and the results on file."""

import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

from kbp.analytics import premier, premier_past
from kbp.ingest import loaders
from kbp.render.jinja_env import ENV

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
    assert pl["past"] is None and "What past seasons add" not in page.render(pl=pl, names=premier.NAMES)
    past = {
        "tested": premier_past.tested(results, premier_past.rated(results)),
        "finishes": premier_past.finishes(results),
        "carry": premier_past.CARRY,
    }
    html = page.render(pl={**pl, "past": past}, names=premier.NAMES)
    assert "What past seasons add" in html and "no games yet" in html and "2020-21" in html
