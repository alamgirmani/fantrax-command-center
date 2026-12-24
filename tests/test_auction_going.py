"""The price ladder and the going price (kbp.analytics.auction_going)."""

import numpy as np
import pytest

from kbp.analytics import auction_curves, auction_prices
from kbp.analytics import auction_going as go
from kbp.render.jinja_env import ENV
from tests.test_auction_prices import DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS, _card, _lines

LADDER = {"start": 500.0, "pace": 12.0, "shape": 0.7, "rise": 0.0}


def test_the_ladder_does_not_care_who_was_named_when():
    bids = auction_curves.price_at(LADDER, range(1, 100))
    c = go.ladder(np.random.default_rng(0).permutation(bids).tolist())
    assert (c["start"], c["pace"], c["shape"]) == pytest.approx((500, 12, 0.7), rel=0.01) and c["follows"] > 0.999
    assert go.ladder([5.0, 4.0]) is None


def test_every_player_takes_the_rung_of_his_place():
    place = go.places({"b": 5.0, "a": 9.0, "c": 5.0})
    assert place == {"a": 1, "b": 2, "c": 3}  # level players in a fixed order
    assert go.rungs(place, LADDER)["a"] == auction_curves.price_at(LADDER, [1])[0]


def test_the_rooms_view_counts_for_more_than_ours():
    place = go.room_places({"star": 300.0, "ours": 5.0, "mid": 50.0}, {"star": 10.0, "ours": 90.0, "mid": 50.0})
    assert place["star"] < place["ours"]


def test_the_moment_counts_the_better_ones_of_his_kind_still_to_come():
    pid = lambda n, pos, bid, pick: {"pid": n, "pos": pos, "bid": bid, "pick": pick}  # noqa: E731
    picks = [pid("a", "F", 200, 1), pid("b", "M", 90, 2), pid("d", "D", 30, 3), pid("unknown", "M", 9, 4)]
    rung = {"a": 100.0, "b": 80.0, "star": 300.0, "d": 40.0, "back": 60.0}
    pos = {"a": "F", "b": "M", "star": "F", "d": "D", "back": "D"}
    a, b, d = go.moments(picks, dict.fromkeys(rung, 1), rung, pos)
    assert (a["better"], b["better"], d["better"]) == (1, 1, 1)  # the star never came; for d only the other defender
    assert (a["stage"], a["gone"], b["gone"]) == (0.25, 0, 0) and (d["stage"], d["bid"]) == (0.75, 30)


def _sales(beta, n=400, noise=0.0):
    rng, out = np.random.default_rng(1), []
    for _ in range(n):
        stage, ahead, rung = rng.random(), int(rng.integers(0, 8)), float(rng.uniform(20, 400))
        bid = go.price({"beta": beta}, rung, stage, ahead) * np.exp(rng.normal(0, noise))
        out.append(
            {
                "pid": len(out),
                "pos": "F",
                "stage": stage,
                "better": ahead,
                "gone": 0,
                "place": 1,
                "rung": rung,
                "bid": bid,
            }
        )
    return out


def test_the_model_finds_what_the_moment_did():
    model = go.learn(_sales([0.1, -2.0, 0.4], noise=0.1))
    assert model["beta"] == pytest.approx([0.1, -2.0, 0.4], abs=0.08)
    early, late = (go.price(model, 200, s, 0) for s in (0.05, 0.6))
    assert early > late and go.price(model, 200, 0.3, 5) > go.price(model, 200, 0.3, 0)
    assert go.price(model, 0.5, 1.0, 0) == 1.0
    rng = np.random.default_rng(2)
    assert np.std(np.log([go.surprise(rng, model, 200.0) for _ in range(300)])) == pytest.approx(0.1, abs=0.05)


def test_a_draft_is_tested_by_the_others_only():
    sales = {"a": _sales([0.1, -2.0, 0.4]), "b": _sales([0.1, -2.0, 0.4], n=300)}
    a, b = go.tested(sales, {k: {s["pid"]: 50.0 for s in v} for k, v in sales.items()})
    assert (a["season"], b["n"]) == ("a", 300) and a["miss"] < a["old_miss"] and a["stars"][2] == 50.0
    assert go.tested({"a": sales["a"]}, {}) == []
    cheap = [{**s, "bid": 5.0} for s in sales["a"]]
    assert go._record("a", cheap, go.learn(cheap), dict.fromkeys(range(400), 1.0))["stars"] == [None, None, None]


def test_the_groups_of_the_tables_hold_every_dear_sale():
    sales = [{**s, "gone": k % 10} for k, s in enumerate(_sales([0.1, -2.0, 0.4]))]
    t = go.timing(sales, go.learn(sales))
    dear = sum(s["rung"] >= go.SHOWN for s in sales)
    assert sum(g["n"] for g in t["stages"]) == sum(g["n"] for g in t["gone"]) == dear
    assert t["stages"][0]["paid"] > t["stages"][-1]["paid"]


def test_the_board_says_when_the_dearest_came_up():
    ladders = auction_prices._ladders(DRAFTS)
    assert [r["season"] for r in ladders] == list(SEASONS) and all(len(r["bids"]) == TEAMS * SIZE for r in ladders)
    assert all(1 <= r["named"] <= TEAMS * SIZE and 0 <= r["cheap"] <= TEAMS * SIZE for r in ladders)


def test_without_a_past_draft_there_is_a_ladder_but_no_going_price():
    board = auction_prices.board(DRAFTS, SEASONS, PROJECTION, _lines("2026-27", 3), PAST, "2026-27", TEAMS, 1000, "m0")
    alone = {**board, "going": auction_prices.going(DRAFTS, {})}
    assert alone["going"] is None and alone["ladders"] and "the fair price" in _card(alone)
    page = ENV.get_template("auction_sim.html.j2").render(sim=None, ap=alone, user="m0")
    assert "Nothing to simulate yet" in page
