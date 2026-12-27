"""What moves a price and what moves the points (kbp.analytics.auction_patterns)."""

import numpy as np

from kbp.analytics import auction_patterns as ap


def _buy(season="2030-31", bid=100.0, **more):
    return {"season": season, "bid": bid, **more}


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


def test_every_auction_is_levelled_by_its_own_average():
    seasons = np.array(["a", "a", "b", "b", "c"])
    assert ap._levelled([1.0, 3.0, 100.0, 300.0, 7.0], seasons).tolist() == [-1.0, 1.0, -1.0, 1.0, 0.0]
    rng = np.random.default_rng(2)
    bought = [_buy(bid=10.0 + i, was=rng.normal(), older=rng.normal(), last=0.0, gave=1.0) for i in range(ap.MIN_BUYS)]
    assert len(ap.moves(bought)) == 3 and ap.moves(bought[1:]) == []


def test_a_week_missed_counts_as_a_free_players():
    from kbp.analytics.auction_given import Played

    played = Played("2030-31", {"a": {"pts": 200.0, "gp": 20.0, "pos": "M"}, "b": {"pts": 0.0, "gp": 0.0}}, 40)
    assert ap._week(played, "a", 6.0) == 8.0  # ten a game in half of the weeks, six in the others
    assert ap._week(played, "b", 6.0) is ap._week(played, "c", 6.0) is ap._week(None, "a", 6.0) is None
