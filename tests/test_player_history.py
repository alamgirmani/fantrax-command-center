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
    told = board["tested"][0]
    assert told["name"] == "GW1-8 to GW9-16"
    assert told["over"] == {"n": 5, "now": 12.0, "then": pytest.approx(9.2), "back": 0.8}
    assert told["under"] == {"n": 5, "now": 3.0, "then": pytest.approx(5.6), "back": 0.6}
    assert len(board["tested"]) == 1  # nobody was far from his level in a finished season
    assert ph._turned("", [(8.0, 10.0, 8.0)]) is None  # one side only


def test_the_table_adds_up_every_season_and_says_who_left(board):
    rows = {r["pid"]: r for r in board["players"]}
    mine, gone = rows["p0"], rows["gone"]
    assert (mine["seasons"], mine["games"], mine["owner"], mine["level"]) == (4, 106, "me", 8.0)
    assert mine["points"] == pytest.approx(3 * 240 + 208) and mine["gap"] == pytest.approx(5.0)
    assert (gone["owner"], gone["gap"], rows["p13"]["owner"]) == (None, None, "wire")
    assert board["players"][0]["pid"] == "gone" and board["count"] == 22
    assert ph.board({}, NOW, {"a": _line(1.0)}, (1, 2, {}), None) is None


def test_only_who_scored_most_or_matters_now_is_listed(monkeypatch):
    past, now, half = _league()
    monkeypatch.setattr(ph, "LISTED", 1)
    shown = {r["pid"] for r in ph.board(past, NOW, now, (8, 16, half), {"p12": "you"})["players"]}
    assert "gone" in shown and "p12" in shown and "p13" not in shown  # free and at his level
    assert "p0" in shown and "p5" in shown  # free and far from it


def test_a_new_club_and_a_second_season_stand_beside_everybody(board):
    everybody, moved, second = board["moves"]
    assert (moved["n"], moved["change"]) == (1, pytest.approx(4.0)) and second["change"] == pytest.approx(4.0)
    assert everybody["n"] == 61 and moved["by"][0]["change"] is None


def test_records_need_enough_games(board):
    told = {r["title"]: r["rows"] for r in board["records"]}
    assert told["Most points in a season"][0] == {"name": "gone", "when": "2027-28", "value": 1140.0}
    assert told["Biggest leap, points a game"][0]["name"] == "p0"
    assert told["Never a bad season: the best worst one"][0]["when"].endswith("of 4")
    few = ph.records({"a": {"2029-30": _line(50.0, gp=ph.MOST - 1)}, "b": {NOW: _line(9.0, gp=ph.FULL, name="b")}}, NOW)
    assert [r["name"] for r in few[1]["rows"]] == ["b"]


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
    assert ph._both({"a": _line(1.0, gp=ph.FULL), "b": _line(1.0, gp=ph.NOW)}, "a", "b")
    assert not ph._both({"a": _line(1.0, gp=ph.FULL - 1), "b": _line(1.0, gp=ph.NOW)}, "a", "b")
    assert not ph._both({"a": _line(1.0, gp=ph.FULL), "b": _line(1.0, gp=ph.NOW - 1)}, "a", "b")


def test_each_list_of_records_holds_the_five_best():
    played = {
        f"p{n}": {
            s: _line(5.0 + n + k * (n % 3 - 1), gp=ph.MOST + n, pos="GDMF"[n % 4], name=f"p{n}")
            for k, s in enumerate(["2026-27", *SEASONS])
        }
        for n in range(24)
    }
    told = {r["title"]: [(x["name"], round(x["value"], 1)) for x in r["rows"]] for r in ph.records(played, NOW)}
    assert all(len(rows) == ph.TOP for rows in told.values())
    assert told["Best season, points a game"][:2] == [("p23", 31.0), ("p23", 30.0)]
    assert told["Never a bad season: the best worst one"][0] == ("p23", 28.0)
    assert {v for _, v in told["Biggest leap, points a game"]} == {1.0}
    assert {v for _, v in told["Biggest fall, points a game"]} == {-1.0}
    assert ph.records({"a": {SEASONS[0]: _line(9.0, gp=ph.MOST)}}, NOW)[1]["rows"]  # twenty games are enough
    rows = [{"pos": "D", "name": n, "seasons": 2, "points": 9.0} for n in "abcdefg"]
    assert [r["name"] for r in ph._best_by_line(rows)["D"]] == list("abcde") and ph._best_by_line(rows)["G"] == []


def test_a_free_player_two_points_from_his_level_is_shown_and_twelve_games_are_a_season():
    for owner, gap, seen in (("me", 0.0, True), ("wire", 1.9, False), ("wire", -2.0, True), (None, None, False)):
        assert ph._to_show({"owner": owner, "gap": gap}) is seen
    full = ph._full({"a": {"one": _line(1.0, gp=ph.FULL), "two": _line(1.0, gp=ph.FULL - 1)}})
    assert [[s for s, _ in mine] for mine in full] == [["one"]]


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
