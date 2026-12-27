"""The worth model (kbp.analytics.auction_value): what players should give and what that is worth."""

import numpy as np
import pytest

from kbp.analytics import auction_value as av
from kbp.analytics.auction_given import Played


def _league(seasons=4, seed=1, luck=0.0):
    """Eighty players of a steady worth; `luck` is what the first ten got in the last season beyond it."""
    rng, out = np.random.default_rng(seed), []
    for s in range(seasons):
        lines = {}
        for i in range(80):
            pos, extra = "GDMF"[i % 4], luck * (i < 10 and s == seasons - 1)
            games = 30 + i % 9
            lines[f"p{i}"] = {"pos": pos, "gp": games, "pts": games * (3 + i / 10 + extra + rng.normal(0, 0.8))}
        out.append(Played(f"203{s}-3{s + 1}", lines, 38))
    return out


ROWS = [{"pid": f"p{i}", "pos": "GDMF"[i % 4]} for i in range(80)]
ROOM = {"money": 1000.0, "sold": 30}


def test_the_better_player_is_expected_to_give_more_and_costs_more():
    told = av.told(ROWS, _league(), {}, 2, ROOM)
    order = sorted(told, key=lambda p: told[p]["over"])
    assert np.corrcoef([int(p[1:]) for p in order], range(80))[0, 1] > 0.9
    assert told["p78"]["price"] > 3 * told["p42"]["price"] and min(r["price"] for r in told.values()) >= 1


def test_the_prices_of_those_bought_add_up_to_the_money_spent():
    told = av.told(ROWS, _league(), {}, 2, ROOM)
    dearest = sorted((r["price"] for r in told.values()), reverse=True)[:30]
    assert sum(dearest) == pytest.approx(1000.0)
    assert av.prices({}, 100.0, 5) == {} and av.prices({"a": 0.0}, 100.0, 1) == {"a": 1.0}


def test_luck_and_what_the_manager_says_move_what_to_expect():
    played, rng = _league(6), np.random.default_rng(7)
    lucky = {p.season: dict(zip(p.players, rng.normal(0, 1.5, 80), strict=True)) for p in played}
    boosted = [
        Played(p.season, {k: {**r, "pts": r["pts"] + r["gp"] * lucky[p.season][k]} for k, r in p.players.items()}, 38)
        for p in played
    ]
    free = av.free_players(boosted, 2)
    model = av.learn([av.season(p, free) for p in boosted], [lucky[p.season] for p in boosted])
    assert model["weights"][3] < -0.2  # luck does not come again
    rows = [{**ROWS[0], "told": [20.0, 0.5]}, ROWS[1]]
    said = av.told(rows, played, {}, 2, ROOM)
    assert said["p0"]["over"] > 5 and av.told(ROWS, played[:1], {}, 2, ROOM) == av.told(ROWS, [], {}, 2, ROOM) == {}


def test_somebody_seldom_seen_may_land_further_from_what_is_said():
    x = np.zeros(11)
    model = {"start": 1.0, "weights": [0.0] * 11, "miss": [2.0, -0.3]}
    full = x.copy()
    full[1] = 1.0
    assert av.gives(model, x)[1] == 2.0 > av.gives(model, full)[1] >= av.LEAST_MISS
    assert av.upside(0.0, 2.0) == pytest.approx(0.798, abs=0.001) and av.upside(-9.0, 1.0) < 0.001


def test_what_is_said_is_corrected_by_how_past_buys_landed():
    told = {"over": 2.0, "miss": 1.0, "price": 40.0}
    past = av.landed([(told, 2.0 + d) for d in [-3.0, 1.0] * 20])
    assert past == {"short": pytest.approx(1.0), "wider": pytest.approx(2.0)}
    said = av.settled(told, past, 6.0)
    assert (said["week"], said["miss"], said["price"]) == (pytest.approx(7.0), pytest.approx(2.0), 40.0)
    assert said["flop"] == pytest.approx(0.309, abs=0.001) and av.landed([]) == {"short": 0.0, "wider": 1.0}
