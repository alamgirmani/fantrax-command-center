"""Every player across every season (kbp.analytics.player_history)."""

import csv
import importlib
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kbp.analytics import player_history as ph
from kbp.ingest import loaders
from kbp.league import load_league
from tests.page_text import flowing


def _line(a_game, gp=30, club="A", pos="M", name="x"):
    return {"name": name, "club": club, "pos": pos, "pts": a_game * gp, "gp": gp}


REPO = Path(__file__).resolve().parents[1]
SEASONS = ("2027-28", "2028-29", "2029-30")
NOW = "2030-31"


def _league():
    """Twenty players who give 8 a game; `hot` and `cold` ones leave that level half way through this season."""
    ids = [f"p{n}" for n in range(20)]
    past = {s: {p: _line(8.0, name=p) for p in ids} for s in SEASONS}
    past["2027-28"]["gone"] = _line(30.0, gp=38, club="B", name="gone")
    past["2029-30"]["new"] = _line(5.0, club="B", name="new")
    half = {p: _line(12.0 if n < 5 else 3.0 if n < 10 else 8.0, gp=8, name=p) for n, p in enumerate(ids)}
    # four of the five hot ones come down, and three of the five cold ones up
    then = {p: 14.0 if n == 0 else 2.0 if n in (5, 6) else 8.0 for n, p in enumerate(ids)}
    now = {p: {**r, "pts": r["pts"] + 8 * then[p], "gp": 16} for p, r in half.items()}
    now["new"] = _line(9.0, gp=16, club="C", name="new")
    return past, now, half


@pytest.fixture(scope="module")
def board():
    past, now, half = _league()
    return ph.board(past, NOW, now, (8, 16, half), {"p0": "me", "p12": "you"})


def test_a_level_is_the_average_of_full_seasons_two_at_least():
    assert ph.level([_line(6.0), _line(10.0, gp=ph.FULL), _line(99.0, gp=ph.FULL - 1)]) == 8.0
    assert ph.level([_line(6.0), _line(99.0, gp=ph.FULL - 1)]) is None


def test_players_far_from_their_level_are_followed_from_the_middle_of_the_season(board):
    told = board["tested"]
    assert told["name"] == "GW1-8 to GW9-16"
    assert told["over"] == {"n": 5, "now": 12.0, "then": pytest.approx(9.2), "back": 0.8}
    assert told["under"] == {"n": 5, "now": 3.0, "then": pytest.approx(5.6), "back": 0.6}
    assert ph._turned("", [(8.0, 10.0, 8.0)]) is None  # one side only


def test_the_table_adds_up_every_season_of_who_matters_now(board):
    rows = {r["pid"]: r for r in board["players"]}
    mine = rows["p0"]
    assert (mine["seasons"], mine["games"], mine["owner"], mine["level"]) == (4, 106, "me", 8.0)
    assert mine["points"] == pytest.approx(3 * 240 + 208) and mine["gap"] == pytest.approx(5.0)
    assert rows["p5"]["owner"] == "wire" and "p12" in rows  # free and far from his level; on a team
    assert "gone" not in rows and "p13" not in rows  # left the league; free and at his level
    assert ph.board({}, NOW, {"a": _line(1.0)}, (1, 2, {}), None) is None


def test_far_from_a_level_starts_at_two_points_and_standing_still_is_not_coming_back():
    rows = [(8.0, 10.0, 10.0), (8.0, 10.0, 9.0), (8.0, 9.9, 1.0), (8.0, 6.0, 6.0), (8.0, 6.0, 7.0), (8.0, 6.1, 9.0)]
    told = ph._turned("x", rows)
    assert (told["over"]["n"], told["over"]["back"]) == (2, 0.5) == (told["under"]["n"], told["under"]["back"])


def test_four_games_in_each_half_and_six_this_season_are_enough():
    past = {s: _line(8.0) for s in SEASONS}

    def halves(first, all_of_it):
        mine = {"hot": {**past, NOW: _line(12.0, gp=all_of_it)}, "cold": {**past, NOW: _line(4.0, gp=all_of_it)}}
        half = {"hot": _line(12.0, gp=first), "cold": _line(4.0, gp=first)}
        return ph._within(mine, NOW, (8, 16, half))

    assert halves(ph.HALF, 2 * ph.HALF)["over"]["n"] == 1
    assert halves(ph.HALF - 1, 2 * ph.HALF) is halves(ph.HALF, 2 * ph.HALF - 1) is None
    gaps = [ph._player("p", {**past, NOW: _line(9.0, gp=n)}, NOW, None)["gap"] for n in (ph.NOW - 1, ph.NOW)]
    assert gaps == [None, 1.0]


def test_a_free_player_two_points_from_his_level_is_shown():
    for owner, gap, seen in (("me", 0.0, True), ("wire", 1.9, False), ("wire", -2.0, True), (None, None, False)):
        assert ph._to_show({"owner": owner, "gap": gap}) is seen


def test_a_past_season_has_everybody_in_it_at_the_club_he_had_then(tmp_path):
    def write(name, *rows):
        with open(tmp_path / name, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["ID", "PlayerID", "Player", "Team", "Position", "FPts", "FP/G", "GP"])
            w.writeheader()
            w.writerows(rows)

    stays = {"ID": "*a*", "PlayerID": "a", "Player": "Stays", "Position": "M", "FPts": "100", "FP/G": "10", "GP": "10"}
    left = {**stays, "ID": "*b*", "PlayerID": "b", "Player": "Left", "Team": "OLD"}
    write("outfield_2930.csv", {**stays, "Team": "NOW"})
    write("players_2930.csv", {**stays, "Team": "THEN"}, left)
    told = loaders.load_season_people("2930", tmp_path, tmp_path)
    assert (told["a"]["club"], told["b"]["name"], told["b"]["gp"]) == ("THEN", "Left", 10.0)


def test_a_season_scored_by_other_rules_is_said_to_be(page_boards, lg):
    """Its points stay as they were given (docs/adr/0019), so whoever reads the table has to be told."""
    tab = importlib.import_module("kbp.render.tabs.fairvalue_efficiency")
    first = page_boards["player_history"]["seasons"][0]

    def page(rules):
        return flowing(tab.build_page(SimpleNamespace(league=replace(lg, other_scoring=rules)), page_boards))

    said = f"{first} counts as it was scored then, when cards were worth a little more or less than today."
    assert said in page({first: "cards"}) and "scored then" not in page({"1999-00": "cards"})
    assert list(load_league(REPO / "config" / "league.yaml").other_scoring) == [first]  # the one on file today
