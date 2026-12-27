"""The "Do this before lock" card: deadlines, moves and bids on hand-built data, then the page."""

from datetime import date, datetime

import pytest

from kbp.analytics import before_lock as bl
from kbp.analytics import wire_board as wb
from kbp.ingest import loaders
from tests.page_text import flowing

WEDNESDAY = date(2026, 12, 23)


def _p(pid, pos, exp, slots=None, app3=3, owner="FA"):
    return {
        "pid": pid,
        "name": pid,
        "team": "ABC",
        "pos": pos,
        "exp": exp,
        "exp_play": exp,
        "app3": app3,
        "slots": slots or (pos,),
        "owner": owner,
        "clears": None,
    }


def _squad():
    """Five of each of D and M start, with three on the bench: a spare forward and two weak midfielders."""
    return (
        [_p(f"D{i}", "D", 6.0) for i in range(5)]
        + [_p(f"M{i}", "M", 5.0) for i in range(5)]
        + [_p("F0", "F", 4.0), _p("M5", "M", 2.0), _p("M6", "M", 1.0)]
    )


def _at(day, hour, minute):
    return datetime(2026, 12, day, hour, minute, tzinfo=bl.LEAGUE_TZ)


def test_a_pickup_is_judged_by_when_he_clears_and_plays():
    # kickoff lands in the gameweek whatever day it starts
    friday = date(2026, 12, 25)
    assert bl.kickoff("@NEW Sat 9:00PM", friday) == _at(26, 21, 0)
    assert bl.kickoff("LEE Sun 12:30PM", friday) == _at(27, 12, 30)
    assert bl.kickoff("LEE Fri 12:05AM", friday) == _at(25, 0, 5)
    assert bl.kickoff("BRF 0<br/>@BHA 2 F", friday) is None  # a played game is not a fixture
    assert bl.kickoff("LEE Sun 12:30PM", None) is None

    # free agents clear on weekdays and waivers on tuesday and thursday
    assert bl.next_clear("FA", None, WEDNESDAY) == _at(24, 18, 30)
    assert bl.next_clear("FA", None, date(2026, 12, 25)) == _at(28, 18, 30)  # Friday's has run: Monday
    assert bl.next_clear("WW", None, date(2026, 12, 24)) == _at(29, 18, 30)
    assert bl.next_clear("WW", "Wed", WEDNESDAY) == _at(23, 18, 30)  # the day Fantrax names, today included

    # a player who clears after his kickoff is free or out of reach
    lock, friday = _at(26, 15, 55), date(2026, 12, 25)
    assert bl._claim(_p("a", "D", 5.0), friday, lock) == {"how": "free", "deadline": lock.isoformat()}
    assert bl._claim(_p("a", "D", 5.0, owner="WW"), friday, lock) is None
    assert bl._claim(_p("a", "D", 5.0, owner="WW"), WEDNESDAY, lock)["how"] == "waivers"
    assert bl._claim(_p("a", "D", 5.0), WEDNESDAY, None)["how"] == "bid"  # kickoff unknown


def test_each_move_is_measured_on_top_of_the_last_and_never_drops_the_injured():
    # swaps name who comes in and who goes out
    squad = _squad()
    active = [r["pid"] for r in squad if r["pid"] not in ("D4", "F0", "M6")] + ["K"]  # M5 starts for D4
    s = bl.lineup_swaps(squad, active)
    assert [r["pid"] for r in s["start"]] == ["D4"] and [r["pid"] for r in s["bench"]] == ["M5"]
    assert s["gain"] == pytest.approx(4.0) and s["total"] == pytest.approx(55.0)

    # each pickup is measured on top of the ones before it
    pool = [_p("Star", "D", 9.0), _p("Twin", "D", 8.0), _p("Same", "D", 6.05)]
    moves = bl.pickups(_squad(), pool)
    assert [(m.add["pid"], m.drop["pid"]) for m in moves] == [("Star", "M6"), ("Twin", "M5")]
    assert [m.gain for m in moves] == pytest.approx([3.0, 2.0])  # and "Same", worth 0.05, is not worth a move
    assert [len(m.over) for m in moves] == [1, 1]

    # an injured player is never the drop
    squad = [{**r, "app3": 0} if r["pid"] == "M6" else r for r in _squad()]
    assert bl.pickups(squad, [_p("Star", "D", 9.0)])[0].drop["pid"] == "M5"
    all_hurt = [{**r, "app3": 0} for r in _squad()]
    assert bl.pickups(all_hurt, [_p("Star", "D", 9.0)]) == []


def test_the_bid_beats_every_rival_in_nine_of_ten_claims():
    rivals = [0.0] * 8 + [6.0, 40.0]
    b = bl.bid_advice(rivals, {"me": 100.0, "you": 100.0}, "me")
    assert b["bid"] == 7 and b["claims"] == 10 and b["contested"] == 2
    assert [x["won"] for x in b["ladder"]] == [0.8, 0.8, 0.8, 0.9, 0.9]
    assert bl.bid_advice(rivals, {"me": 3.0, "you": 100.0}, "me")["bid"] == 3  # all he has
    assert bl.bid_advice(rivals, {"me": 100.0, "you": 1.0}, "me")["bid"] == 2  # enough for the richest rival
    assert bl.bid_advice([], {"me": 1.0}, "me") is None
    low = bl.LADDER[0]  # a bid that only equals a rival's has not won
    assert bl.bid_advice([low, low - 1.0], {"me": 100.0, "you": 100.0}, "me")["ladder"][0] == {"bid": low, "won": 0.5}


def test_players_fill_the_slots_they_are_eligible_for():
    # a midfielder also eligible in attack can fill either slot
    both = wb.playable_slots("M", ["M", "F"])
    assert both == ("M", "F") and wb.playable_slots("D", ["D", "M"]) == ("D",) and wb.playable_slots("F", []) == ("F",)
    six = [_p(f"M{i}", "M", 9.0) for i in range(6)]
    assert not wb.fits_caps(six) and wb.fits_caps([*six[:5], _p("X", "M", 9.0, both)])
    assert not wb.fits_caps([_p(f"X{i}", "M", 9.0, both) for i in range(9)])  # five and three are eight

    # a sixth midfielder is sent to attack and a fourth forward to midfield
    both = ("M", "F")
    six = [_p(f"M{i}", "M", 9.0) for i in range(4)] + [_p("X", "M", 8.0, both), _p("Y", "M", 7.0, both)]
    assert wb.out_of_line(six) == {"Y": "F"} and bl._in_attack(six) == ["Y"]
    assert wb.out_of_line(six[:5]) == {}
    four = [_p(f"F{i}", "F", 9.0) for i in range(3)] + [_p("Z", "F", 9.5, both)]
    assert wb.out_of_line(four) == {"Z": "M"} and bl._in_attack(four) == []


def test_bids_need_the_file_only_this_computer_has(tmp_path, season):
    assert not loaders.show_bids(tmp_path / "show_bids")
    (tmp_path / "show_bids").touch()
    assert loaders.show_bids(tmp_path / "show_bids")
    assert all(card["bids"] is None for card in bl.board(season).values())
    assert all(card["bids"]["bid"] >= 1 for card in bl.board(season, show_bids=True).values())


def test_the_start_of_a_gameweek_comes_from_the_newest_league_info(tmp_path):
    assert loaders.load_gameweek_start(17, tmp_path) is None
    periods = '{"scoringPeriods": [{"number": 17, "startDate": "2026-12-25T06:00:00.0-0500"}]}'
    (tmp_path / "league_info_2026-12-22.json").write_text(periods, encoding="utf-8")
    assert loaders.load_gameweek_start(17, tmp_path) == date(2026, 12, 25)
    assert loaders.load_gameweek_start(39, tmp_path) is None


def test_no_card_when_the_rosters_are_for_another_gameweek(season, monkeypatch):
    real = wb.compute(season.state, season.league, season.expectations)
    monkeypatch.setattr(wb, "compute", lambda *_: {**real, "rosters_file": "rosters_gw12_2026-11-20.json"})
    assert bl.board(season) is None


def test_no_swaps_from_a_lineup_older_than_the_ownership(season):
    real = wb.compute(season.state, season.league, season.expectations)
    assert bl._lineup({**real, "wire_file": "players_2027-01-01.csv"}, season.league.managers[0], {}) is None


def _html(**lock):
    from kbp.render.jinja_env import ENV

    base = {"gw": "GW17", "asof": "2026-12-22", "lineup": None, "moves": [], "bids": None}
    return flowing(ENV.get_template("before_lock.html.j2").render(lock={**base, **lock}))


def test_the_page_prints_a_move_its_deadline_and_a_bid_only_when_there_is_one(season):
    move = {
        "add": _p("Ann", "D", 6.0),
        "drop": _p("Bob", "M", 2.0),
        "over": ["Cat"],
        "attack": ["Dan"],
        "gain": 1.0,
        "how": "bid",
        "deadline": "2026-12-24T18:30:00+01:00",
    }
    public = _html(moves=[move])
    assert (
        "Thu 24 Dec, 18:30" in public and "starting over Cat. Play Dan in attack." in public and "bid <b>" not in public
    )
    assert "Suggested bid <b>$7</b>" in _html(
        moves=[move], bids=bl.bid_advice([0.0] * 8 + [6.0, 40.0], {"a": 50.0, "b": 50.0}, "a")
    )
    assert "No lineup advice" in public and "No pickup" in _html()


def test_the_card_leads_the_page_and_the_public_one_has_no_bids(season, board_data):
    from kbp.render.tabs import next_opponent

    html = next_opponent.build_page(season, board_data)
    assert all(card["bids"] is None for card in board_data["before_lock"].values())
    assert "Suggested bid" not in html and "About the bid" not in html
    assert html.index("Do this before lock") < html.index(">Win chance<")
