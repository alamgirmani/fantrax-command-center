"""What the managers would pay for a player, learned from what they have paid (kbp.analytics.auction_paid)."""

import numpy as np
import pytest

from kbp.analytics import auction_paid as paid


def _players(n=300, seed=0):
    """Players of whom the room pays more for one club's, and for those it has paid a lot for before."""
    rng, out = np.random.default_rng(seed), []
    for k in range(n):
        r = {
            "step": float(rng.uniform(1, 200)),
            "club": float(rng.choice([20, 1500])),
            "top": float(rng.choice([0, 150])),
            "most": 500.0,
            "pts": float(rng.uniform(0, 9)),
            "ppg": float(rng.uniform(2, 11)),
            "pos": "GDMF"[k % 4],
        }
        fetched = 8 * np.exp(0.006 * r["step"] + 0.6 * (r["club"] > 100) + 0.8 * (r["top"] > 0) + rng.normal(0, 0.4))
        out.append({**r, "bid": float(max(round(fetched), 1)) if k % 5 else 0.0})
    return out


def test_what_it_says_adds_up_to_what_was_spent_and_follows_what_the_room_has_paid_for():
    rows = _players()
    model = paid.learn(rows)
    assert sum(paid.prices(rows, model)) == pytest.approx(sum(r["bid"] for r in rows), rel=0.05)
    usual = {"step": 60.0, "club": 20.0, "top": 0.0, "most": 500.0, "pts": 5.0, "ppg": 6.0, "pos": "M"}
    plain, big_club, once_dear = paid.prices([usual, {**usual, "club": 1500.0}, {**usual, "top": 150.0}], model)
    assert big_club > 1.4 * plain and once_dear > 1.5 * plain
    assert paid.prices(
        [{**usual, "club": 1500.0, "most": 7.0}, {**usual, "step": 1.0, "pts": -5.0, "ppg": -5.0, "most": 0.0}], model
    ) == [7.0, 1.0]
    assert paid.learn(rows[:20]) is None


def test_what_the_room_can_go_by_comes_from_before_the_auction():
    drafts = [
        {"season": s, "pid": p, "club": c, "pos": pos, "bid": b}
        for s, p, c, pos, b in [
            ("a", "x", "ARS", "M", 100.0),
            ("a", "y", "LEE", "D", 10.0),
            ("b", "x", "CRY/ARS", "M", 300.0),
        ]
    ]
    last = {
        "x": {"pos": "M", "pts": 76.0, "gp": 10},
        "z": {"pos": "D", "pts": 0.0, "gp": 0},
        "k": {"pos": "G", "pts": 38.0, "gp": 38},
    }
    told = paid.known(last, 38, drafts, {"x": "LEE", "z": "ARS"})
    assert told["x"] == {"club": 5.0, "top": 300.0, "most": 300.0, "pts": 2.0, "ppg": 7.6}  # by the club he is at now
    assert (told["z"]["club"], told["z"]["top"], told["z"]["ppg"]) == (200.0, 0.0, 0.0) and told["k"]["most"] == float(
        "inf"
    )


def test_the_first_auction_has_a_level_of_its_own():
    later = _players()
    dear = [{**r, "bid": r["bid"] * 5, "opening": True} for r in _players(seed=1)]
    alone, both = (sum(paid.prices(later, paid.learn(x))) for x in (later, [*later, *dear]))
    assert both == pytest.approx(alone, rel=0.35)
