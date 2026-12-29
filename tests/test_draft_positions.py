"""Where Fantrax's other leagues draft each player, and how that told later points (kbp.analytics.draft_positions)."""

import importlib

import pandas as pd
import pytest

from kbp.analytics import draft_positions as dp
from kbp.render.jinja_env import ENV
from tests.page_text import flowing

FIRST = ("2026-12-28", {"a": 1.5, "b": 3.0, "c": 3.0, "d": 9.0, "e": 20.0})
PAID = {"a": 5.0, "b": 40.0, "c": 30.0, "d": 90.0, "gone": 50.0}


def _weeks(last):
    """Before gameweek 3 the points follow the prices; from it on they follow the draft."""
    before, after = {"a": 1, "b": 3, "c": 2, "d": 4}, {"a": 9, "b": 5, "c": 5, "d": 1}
    rows = [
        {"pid": p, "gw": gw, "fp": float((before if gw < 3 else after)[p])} for gw in range(1, last + 1) for p in before
    ]
    return pd.DataFrame(rows)


def test_places_count_from_the_first_drafted_and_equals_share_one():
    assert dp.places(FIRST[1]) == {"a": 1, "b": 2, "c": 2, "d": 4, "e": 5}


def test_a_list_is_judged_only_on_the_gameweeks_after_it():
    early = dp.tested(FIRST, PAID, _weeks(5), since=3)
    assert (early["weeks"], early["drafted"], early["players"]) == (3, None, 4)  # too soon to say
    told = dp.tested(FIRST, PAID, _weeks(6), since=3)
    assert told["weeks"] == dp.LEAST and told["drafted"] == pytest.approx(1)
    assert told["paid"] == pytest.approx(told["so_far"]) and told["paid"] < -0.9
    assert dp._alike({"a": 1.0}, {"a": 2.0}, ["a"]) == 0.0  # nothing to tell apart


def test_the_board_shows_the_newest_list_and_tests_the_first():
    newest = ("2027-01-05", {"a": 9.0, "b": 1.0})
    told = dp.board([FIRST, newest], PAID, _weeks(6), 3, "2026-27")
    assert told["saved"] == "2027-01-05" and told["lists"] == 2 and told["places"] == {"a": 2, "b": 1}
    assert told["tested"]["saved"] == "2026-12-28" and told["tested"]["players"] == 4
    assert dp.board([], PAID, _weeks(6), 3, "2026-27") is None
    assert dp.board([FIRST], PAID, _weeks(6), None, "2026-27")["tested"] is None


def test_the_card_says_whether_the_positions_have_been_tested(page_boards):
    from kbp.analytics import auction_ladder
    from kbp.analytics.auction_type import TYPES

    def card(drafted):
        page = ENV.get_template("draft_room.html.j2")
        prices, rules = page_boards["auction_prices"], auction_ladder.rules()
        given = {"p": None, "ap": prices, "levels": auction_ladder.LEVELS, "types": TYPES, "rules": rules}
        return flowing(page.render(**given, simulator=None, drafted=drafted))

    soon, later = (dp.board([FIRST], PAID, _weeks(n), 3, "2026-27") for n in (4, 6))
    assert "Not tested yet:" in card(soon) and "once 4 gameweeks are played (2 so far)" in card(soon)
    assert "Has it held?" in card(later) and "ADP 1.00, price paid" in card(later)
    assert "average draft position" in card(soon) and "average draft position" not in card(None)
    upcoming = page_boards["auction_prices"]["season"]
    assert "read nothing into a gap" in card(soon) and "paying for a name" not in card(soon)
    assert "paying for a name" in card({**soon, "season": upcoming})


def test_the_guide_says_what_adp_means_beside_his_place_by_our_cost(page_boards, lg):
    sync_api = pytest.importorskip("playwright.sync_api")
    room = importlib.import_module("kbp.render.tabs.draft_room")
    coach = room.coach_for(page_boards["auction_prices"], page_boards["auction_sim"])
    players = room.pool(page_boards["projection"]["players"])
    first, second, third, *_, last = sorted(coach["players"], key=lambda p: -coach["players"][p]["exp"])
    drafted = {"season": "2026-27", "places": {second: 1, first: 999, third: 3, last: 700, "new": 40}}
    players.append({"id": "new", "player": "New Man", "team": "MCI", "pos": "F"})
    end = f"{coach['total']}+"
    with sync_api.sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1400, "height": 900})
        page.set_content(room.simulator({**coach, "kept": None, "drafted": drafted}, players, lg.managers))

        def pill(pid):
            """(its colour, what it says, what pointing at it says)"""
            page.evaluate("id => { document.body.insertAdjacentHTML('beforeend', adpOf(STATE.pool[id])); }", pid)
            shown = page.locator("body > .adp").last
            return shown.get_attribute("class"), shown.inner_text(), shown.get_attribute("title").split(": ", 1)[1]

        cheaper = "1 in other Fantrax leagues, 2 by cost in our room: cheaper here"
        assert pill(second) == ("adp adp-cheaper", "1 <> 2", cheaper)
        assert pill(first)[:2] == ("adp adp-costlier", f"{end} <> 1")
        assert pill(third)[:2] == ("adp adp-same", "3 <> 3")
        assert pill(last)[:2] == ("adp adp-same", f"{end} <> {end}")  # nobody buys him, there or here
        assert pill("new") == (
            "adp adp-same",
            "40 <> \u2014",
            "40 in other Fantrax leagues, no record to rank him by here",
        )
        assert "ADP other leagues <> our cost: costlier here cheaper same" in " ".join(
            page.inner_text("#guide").split()
        )
        assert page.locator('th[data-head="#ADP"]').count() == 1
