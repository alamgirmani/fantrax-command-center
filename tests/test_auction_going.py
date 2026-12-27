"""The price ladder and the going price (kbp.analytics.auction_going)."""

import numpy as np
import pytest

from kbp.analytics import (
    auction_curves,
    auction_facts,
)
from kbp.analytics import auction_going as go
from tests.test_auction_prices import DRAFTS, SEASONS, SIZE, TEAMS

LADDER = {"start": 500.0, "pace": 12.0, "shape": 0.7, "rise": 0.0}


def test_every_player_takes_the_rung_of_his_place_whoever_was_named_when():
    # the ladder does not care who was named when
    bids = auction_curves.price_at(LADDER, range(1, 100))
    c = go.ladder(np.random.default_rng(0).permutation(bids).tolist())
    assert (c["start"], c["pace"], c["shape"]) == pytest.approx((500, 12, 0.7), rel=0.01) and c["follows"] > 0.999
    assert go.ladder([5.0, 4.0]) is None

    # every player takes the rung of his place
    place = go.places({"b": 5.0, "a": 9.0, "c": 5.0})
    assert place == {"a": 1, "b": 2, "c": 3}  # level players in a fixed order
    assert go.rungs(place, LADDER)["a"] == auction_curves.price_at(LADDER, [1])[0]

    # the rooms view counts for more than ours
    place = go.blended({"star": 10.0, "ours": 90.0, "mid": 50.0}, {"star": 300.0, "ours": 5.0, "mid": 50.0}, 0.75)
    assert place["star"] < place["ours"]

    # the board says when the dearest came up
    ladders = auction_facts.ladders(DRAFTS)
    assert [r["season"] for r in ladders] == list(SEASONS) and all(len(r["bids"]) == TEAMS * SIZE for r in ladders)
    assert all(1 <= r["named"] <= TEAMS * SIZE and 0 <= r["cheap"] <= TEAMS * SIZE for r in ladders)


def test_the_moment_is_learned_from_the_other_drafts():
    # the moment counts the better ones of his kind still to come
    def pid(n, pos, bid, pick):
        return {"pid": n, "pos": pos, "bid": bid, "pick": pick}

    picks = [pid("a", "F", 200, 1), pid("b", "M", 90, 2), pid("d", "D", 30, 3), pid("unknown", "M", 9, 4)]
    rung = {"a": 100.0, "b": 80.0, "star": 300.0, "d": 40.0, "back": 60.0}
    pos = {"a": "F", "b": "M", "star": "F", "d": "D", "back": "D"}
    a, b, d = go.moments(picks, dict.fromkeys(rung, 1), rung, pos)
    assert (a["better"], b["better"], d["better"]) == (1, 1, 1)  # the star never came; for d only the other defender
    assert (a["stage"], a["gone"], b["gone"]) == (0.25, 0, 0) and (d["stage"], d["bid"]) == (0.75, 30)

    # each sale takes a bidder's money, and a price falls with every manager who can no longer pay it
    two = [{**p, "manager": m} for p, m in zip(picks[:3], "xyx", strict=True)]
    assert [s["room"]["purses"] for s in go.moments(two, dict.fromkeys(rung, 1), rung, pos, 250)] == [
        [249, 249],
        [50, 249],
        [50, 160],
    ]

    def stands(purses, price=1.0, rank=10**9, gone=0.0):
        return {"purses": purses, "gone": gone, "anew": {"price": price, "rank": rank}}

    full = {**go.learn(_sales([-0.3, -2.0, 0.3, 0.0])), "crowd": 0.5}
    everybody, one = (
        go.price(full, 100, 0.2, 2, stands([500.0] * 3)),
        go.price(full, 100, 0.2, 2, stands([500.0, 1.0, 1.0])),
    )
    assert everybody == pytest.approx(go.price(full, 100, 0.2, 2)) and one == pytest.approx(everybody * 0.5**0.5)
    rng, thin = np.random.default_rng(4), []
    for s in _sales([-0.3, -2.0, 0.3, 0.0]):
        able = int(rng.integers(1, 11))
        thin.append(
            {**s, "room": stands([1e4] * able + [0.0] * (10 - able)), "bid": s["bid"] * ((able + 1) / 11) ** 0.6}
        )
    assert go._crowd(thin) > 0.15 and go._crowd(thin[:20]) == 0.0

    # an auction started now: the money left, beyond $1 a place, shared by rung among as many as there are places
    told = go.anew(100.0, [100.0, 50.0, 50.0, 40.0], 503, 3)
    assert told == {"price": 1 + 500 * 0.5, "rank": 1} and go.anew(50.0, [100.0, 50.0], 503, 3)["rank"] == 2
    assert go.anew(100.0, [100.0, 50.0, 50.0, 40.0], 503, 3, (1, 200.0))["price"] == pytest.approx(
        1 + 300 * 100 / 150
    )  # one place and $200 kept for a newcomer
    few, many = (go.price(full, 100, 0.2, 2, stands([500.0] * 3, p, 1)) for p in (20.0, 400.0))
    assert few < everybody < many  # a room that has overspent pays less for a star, one that has saved pays more
    # until so much of the money is gone: after that the room chooses, and nothing starts again
    before, after = (
        go.price(full, 100, 0.2, 2, stands([500.0] * 3, 400.0, 1, x)) for x in (go.RESTART - 0.01, go.RESTART)
    )
    assert before == many and after == pytest.approx(everybody)
    held = {"purses": [500.0], "gone": 0.0, "anew": {"price": 400.0, "rank": 1}}
    quick = {**full, "spent": [[0.0, 0.1], [0.0, 0.9]]}  # most of the money goes at once
    assert go.named(quick, 100, 0, 0.01, held) > go.named(quick, 100, 0, 0.2, held)
    assert go._spent(_sales([0.0] * 4)) == [[0.0, 1.0], [0.0, 1.0]]
    sold = [{"stage": k / 10, "room": {"gone": g}} for k, g in ((1, 0.0), (5, 0.6), (10, 0.9))]
    assert go._spent(sold) == [[0.1, 0.1, 0.5, 1.0], [0.0, 0.0, 0.6, 0.9]]

    # the model finds what the moment did
    model = go.learn(_sales([-0.3, -2.0, 0.3, 0.0], noise=0.1))
    assert model["beta"] == pytest.approx([-0.3, -2.0, 0.3, 0.0], abs=0.15)
    sold = _sales([-0.3, -2.0, 0.3, 0.0], noise=0.5)
    said = sum(go.price({**go.learn(sold), "caps": [1e3] * 4}, s["rung"], s["stage"], s["better"]) for s in sold)
    assert said == pytest.approx(sum(s["bid"] for s in sold), rel=0.02)  # what it says adds up to what was paid
    assert (
        go.price(model, 100, 0.0, 500) == 100 + model["caps"][go.tier(100, model["tiers"])]
    )  # no further than past drafts bear out
    assert go.tiers([1, 2, 3, 4, 5]) == [2, 3, 4] and [go.tier(v, [2, 3, 4]) for v in (1, 2, 5)] == [0, 0, 3]
    told = go.overs([(5, 25), (200, 260), (200, 100)], [50])
    assert told["tiers"] == [62, 100, 180] and told["over"] == [[20], [40], [40], [60]]  # an empty tier takes them all

    # the room's side counts for as much as past drafts say
    value, market = {"a": 3.0, "b": 2.0, "c": 1.0}, {"a": 1.0, "b": 2.0, "c": 3.0}
    assert go.best_weight([(value, market, market)]) > 0.5 > go.best_weight([(value, market, value)])
    assert go.best_weight([]) == go.EVEN
    early, late = (go.price(model, 200, s, 0) for s in (0.05, 0.6))
    assert early > late and go.price(model, 200, 0.3, 5) > go.price(model, 200, 0.3, 0)
    assert go.price(model, 0.5, 1.0, 0) == 1.0
    rng = np.random.default_rng(2)
    assert np.std(np.log([go.surprise(rng, model, 200.0) for _ in range(300)])) == pytest.approx(0.1, abs=0.05)

    # named late he costs less, but nobody guesses past the last time a player like him was named
    assert go.named(model, 200, 6, 0.05) > go.named(model, 200, 6, 0.6) and model["still"][:2] == pytest.approx(
        [1.0, 0.5]
    )
    early_only = {**model, "named_at": [[300.0, 0.3], [250.0, 0.4], [200.0, 0.35], [20.0, 0.9]]}
    assert go.named(early_only, 200, 0, 0.6) == go.named(early_only, 200, 0, 0.4) and go.price(
        early_only, 200, 0.9, 0
    ) == go.price(model, 200, 0.4, 0)
    assert go.latest([], 50.0) == 1.0 and [go.latest(early_only["named_at"], r) for r in (10.0, 200.0, 400.0)] == [
        0.9,
        0.4,
        0.3,
    ]
    assert go.above([("a", "F", 90.0), ("b", "M", 50.0), ("c", "D", 99.0), ("d", "M", 50.0)]) == {
        "a": 0,
        "b": 2,
        "c": 0,
        "d": 2,
    }

    # whoever missed out on a star pays more for the next of his position
    dear = [
        {**p, "bid": b}
        for p, b in zip([pid("a", "F", 0, 1), pid("b", "F", 0, 2), pid("d", "D", 0, 3)], (200, 90, 30), strict=True)
    ]
    assert [s["chased"] for s in go.moments(dear, dict.fromkeys(rung, 1), rung, {**pos, "b": "F"})] == [
        False,
        True,
        False,
    ]
    after = [
        {**s, "chased": k % 4 == 0, "bid": s["bid"] * (1.2 if k % 4 == 0 else 1)}
        for k, s in enumerate(_sales([-0.3, -2.0, 0.3, 0.0]))
    ]
    model = go.learn(after)
    assert model["chase"] == pytest.approx(1.2, abs=0.05) and go.learn(after[:20])["chase"] == 1.0
    assert go.price(model, 30, 0.3, 2, None, True) == pytest.approx(go.price(model, 30, 0.3, 2) * model["chase"])

    # the list costs what the room spends: the dearest come first, the rest later than their place
    place, cost = {f"p{k}": k / 50 for k in range(1, 61)}, lambda at: sum(100 * (1.2 - a) for a in at.values())
    at = go.coming(place, cost, 3000.0)
    assert cost(at) == pytest.approx(3000, abs=1) and at["p1"] < at["p10"] < at["p50"] == at["p60"] == 1.0
    assert cost(go.coming(place, cost, 1e9)) < 1e9  # no order of names brings in more than there is

    # how far prices land from what is said is told for each part of an auction
    loud = [
        {**s, "bid": s["bid"] * (3 if k % 2 else 0.3)} if 1 / 6 <= s["stage"] < 1 / 2 else s
        for k, s in enumerate(_sales([-0.3, -2.0, 0.3, 0.0]))
    ]
    widths = [high - low for _, low, high in go.learn(loud)["phases"]]
    assert len(widths) == 4 and max(widths) == widths[1]

    # a draft is tested by the others only
    sales = {"a": _sales([-0.3, -2.0, 0.3, 0.0]), "b": _sales([-0.3, -2.0, 0.3, 0.0], n=300)}
    a, b = go.tested(
        sales, {"a": sales["b"], "b": sales["a"]}, {k: {s["pid"]: 50.0 for s in v} for k, v in sales.items()}
    )
    assert (a["season"], b["n"]) == ("a", 300) and a["miss"] < a["old_miss"] and a["stars"][2] == 50.0
    assert go.tested({"a": sales["a"]}, {"a": []}, {}) == []
    cheap = [{**s, "bid": 5.0} for s in sales["a"]]
    assert go._record("a", cheap, go.learn(cheap), dict.fromkeys(range(400), 1.0))["stars"] == [None, None, None]

    # the groups of the tables hold every dear sale
    sales = [{**s, "gone": k % 10} for k, s in enumerate(_sales([-0.3, -2.0, 0.3, 0.0]))]
    t = go.timing(sales, go.learn(sales))
    dear = sum(s["rung"] >= go.SHOWN for s in sales)
    assert sum(g["n"] for g in t["stages"]) == sum(g["n"] for g in t["gone"]) == dear
    assert t["stages"][0]["paid"] > t["stages"][-1]["paid"]


def _sales(beta, n=400, noise=0.0):
    rng, out = np.random.default_rng(1), []
    for _ in range(n):
        stage, ahead, rung = rng.random(), int(rng.integers(0, 8)), float(rng.uniform(20, 400))
        bid = go.price(
            {"beta": beta, "caps": [1e3] * 4, "named_at": [], "tiers": [10, 50, 150]}, rung, stage, ahead
        ) * np.exp(rng.normal(0, noise))
        out.append(
            {
                "pid": len(out),
                "pos": "F",
                "stage": stage,
                "better": ahead,
                "above": 2 * ahead,
                "gone": 0,
                "place": 1,
                "rung": rung,
                "bid": bid,
            }
        )
    return out
