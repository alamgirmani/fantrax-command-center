"""What the room has paid for that did not come back in points (kbp.analytics.auction_patterns)."""

import numpy as np
import pytest

from kbp.analytics import auction_patterns as ap
from kbp.render.jinja_env import ENV


def _buy(season="2030-31", pos="M", bid=100.0, share=0.9, over=0.0, **more):
    return {"season": season, "pos": pos, "bid": bid, "share": share, "over": over, **more}


def test_kinds_of_buys_are_counted_against_what_their_price_brings():
    bought = [
        *[_buy(pos="F", over=-1.0) for _ in range(9)],
        _buy("2029-30", pos="F", over=2.0),
        _buy(pos="F", bid=59.0, over=-9.0),  # not a dear one
        _buy(share=0.4, over=-2.0),
    ]
    told = {g["key"]: g for g in ap.groups(bought)}
    assert (told["forward"]["n"], told["forward"]["beat"]) == (10, 0.1)
    assert told["forward"]["over"] == pytest.approx(-0.7)
    assert told["forward"]["by"] == [{"season": "2030-31", "over": -1.0}, {"season": "2029-30", "over": 2.0}]
    assert told["absent"]["n"] == 1 and told["absent"]["by"][1]["over"] is None and told["present"]["n"] == 10


def test_a_poor_kind_of_buy_is_a_warning_but_not_for_one_who_beats_his_price_every_time():
    told = ap.groups([*[_buy(pos="F", over=-1.0) for _ in range(9)], *[_buy(share=0.4, over=-1.0) for _ in range(3)]])
    player = {"pos": "F", "bid": 200.0, "share": 0.3, "epic": False}
    said = ap.warnings(told, {"a": player, "b": {**player, "epic": True}, "c": {**player, "bid": 20.0}})
    # three buys are too few to speak of
    assert said == {"a": ["forwards who cannot play in midfield, $60 or more: 0% of 9 past buys beat their price"]}


def test_what_moves_the_price_and_not_the_points_is_told_apart():
    rng, bought = np.random.default_rng(5), []
    for season in ("2029-30", "2030-31"):
        for _ in range(150):
            was, older, last = rng.normal(8, 2), rng.normal(8, 2), rng.uniform(0, 300)
            bid = float(np.exp(1 + 0.2 * was + 0.4 * np.log1p(last) + rng.normal(0, 0.2)))
            bought.append(_buy(season, bid=bid, was=was, older=older, last=last, gave=was + rng.normal(0, 1)))
    season, before, last = ap.moves(bought)
    assert last["price"] > 0.4 and abs(last["points"]) < 0.15 and season["points"] > 0.7
    assert abs(before["price"]) < 0.15 and ap.moves(bought[:20]) == []
    assert ap.moves([{**b, "older": None} for b in bought]) == []


def test_the_card_shows_both():
    told = ap.groups([_buy(pos="F", over=-1.0), _buy("2029-30", over=1.0)])
    why = {"auctions": [], "better": 0, "dear": 60, "cheap": 10, "groups": told, "moves": [
        {"name": "What he cost last time", "price": 0.26, "points": 0.01}]}  # fmt: skip
    html = ENV.get_template("auction_why.html.j2").render(why=why)
    assert "What he cost last time" in html and "0.26" in html and "Forwards who cannot play in midfield" in html


def test_the_first_auction_is_judged_by_the_season_before_it():
    from dataclasses import replace

    from kbp.analytics import auction_base
    from kbp.analytics.auction_given import Given, Played
    from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, TEAMS

    given = Given(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS)
    first, lines = PAST[0]
    without = auction_base.priced(given)
    assert first not in without.days and without.first and auction_base.on_the_day(without, DRAFTS, first) is None
    # the season before it: everybody who then played had given a point a game more
    before = {p: {**v, "pts": v["pts"] + v["gp"]} for p, v in lines.items()}
    base = auction_base.priced(replace(given, prelude=Played("2023-24", before, 38)))
    day = auction_base.on_the_day(base, DRAFTS, first, 1000)
    assert set(base.days) == {first, *without.before} and base.first == [] and day.purse == 1000
    best = max(base.opened[first], key=lambda r: r["record"])
    assert best["record"] > 0 and {r["grade"] for r in day.rows} == {"unproven"}
    assert [r["rung"] for r in base.rows] == [r["rung"] for r in without.rows]  # no price moves for it
    bought = ap.buys(base, replace(given, prelude=Played("2023-24", before, 38)))
    assert {b["season"] for b in bought} == {d["season"] for d in DRAFTS} and ap.board(None, given)["groups"] == []


def test_what_the_manager_says_of_next_season_stands_over_the_record():
    from kbp.analytics import auction_base
    from kbp.analytics.auction_given import Played

    last = Played("2030-31", {"a": {"pts": 380.0, "gp": 38.0, "pos": "M"}}, 38)
    rows = [{"pid": "a"}, {"pid": "a", "told": [12.0, 0.5]}, {"pid": "never"}]
    assert [r["record"] for r in auction_base._recorded(rows, last, 6.0)] == [10.0, 9.0, 6.0]


def test_a_kind_of_buy_is_poor_from_eight_buys_under_a_third():
    def kind(n, beat):
        return [{"key": "forward", "name": "Forwards", "n": n, "beat": beat}]

    him = {"a": {"pos": "F", "bid": float(ap.DEAR), "share": 0.9, "epic": False}}
    assert ap.warnings(kind(ap.FEW, 0.32), him) and not ap.warnings(kind(ap.FEW - 1, 0.32), him)
    assert not ap.warnings(kind(ap.FEW, ap.POOR), him)
    # what a price usually brings is enough to beat it, and half a season is not under half
    [told] = [g for g in ap.groups([_buy(over=0.0, share=0.5), _buy(over=-0.1, share=0.5)]) if g["key"] == "present"]
    assert (told["n"], told["beat"]) == (2, 0.5)


def test_every_auction_is_levelled_by_its_own_average():
    seasons = np.array(["a", "a", "b", "b", "c"])
    assert ap._levelled([1.0, 3.0, 100.0, 300.0, 7.0], seasons).tolist() == [-1.0, 1.0, -1.0, 1.0, 0.0]
    rng = np.random.default_rng(2)
    bought = [_buy(bid=10.0 + i, was=rng.normal(), older=rng.normal(), last=0.0, gave=1.0) for i in range(ap.MIN_BUYS)]
    assert len(ap.moves(bought)) == 3 and ap.moves(bought[1:]) == []


def test_a_week_missed_counts_as_a_free_players():
    from kbp.analytics.auction_given import Played

    played = Played("2030-31", {"a": {"pts": 200.0, "gp": 20.0, "pos": "M"}, "b": {"pts": 0.0, "gp": 0.0}}, 40)
    assert ap._week(played, "a", 6.0) == (8.0, 0.5)  # ten a game in half of the weeks, six in the others
    assert ap._week(played, "b", 6.0) is ap._week(played, "c", 6.0) is ap._week(None, "a", 6.0) is None


def test_every_kind_of_dear_buy_starts_at_the_same_price():
    for key, buy in (
        ("forward", _buy(pos="F", bid=60.0)), ("midfielder", _buy(bid=60.0)),
        ("absent", _buy(bid=60.0, share=0.49)), ("present", _buy(bid=60.0, share=0.5)),
    ):  # fmt: skip
        assert ap.GROUPS[key][1](buy) and not ap.GROUPS[key][1]({**buy, "bid": 59.0}), key
