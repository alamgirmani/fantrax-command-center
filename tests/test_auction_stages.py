"""How the room behaves as its money goes (kbp.analytics.auction_stages)."""

import pytest

from kbp.analytics import auction_stages


def _buy(pick, bid, manager, season="2031-32"):
    return {"season": season, "pick": pick, "pid": f"p{pick}", "bid": bid, "manager": manager}


def test_each_stage_tells_what_a_dollar_gave_back_in_it():
    """Two managers with $100: the first buy opens it, the next comes with 60% gone and the last two with 80 and 90%."""
    drafts = [_buy(1, 120, "x"), _buy(2, 40, "y"), _buy(3, 20, "y"), _buy(4, 10, "x")]
    gave = {"p1": 60.0, "p2": -30.0, "p3": 40.0}  # and nothing on file of the last one
    days = {"2031-32": [{"pid": p, "bid": 1, "finish": v} for p, v in gave.items()]}
    told = {s["key"]: s for s in auction_stages.board(drafts, days, 100)}
    assert [s["n"] for s in told.values()] == [1, 1, 1] and told["splurge"]["paid"] == 120
    # $180 went on 100 points: $1.80 a point
    assert told["splurge"]["back"] == pytest.approx(60 * 1.8 / 120) and told["choosy"]["back"] == 0
    assert told["bargains"]["back"] == pytest.approx(40 * 1.8 / 20)
    assert [s["until"] for s in told.values()] == [auction_stages.RESTART, auction_stages.CHOOSY, 1.0]
    assert [s["by"]["2031-32"]["ended"] for s in told.values()] == [1, 2, 4]
    assert told["splurge"]["by"]["2031-32"]["back"] == told["splurge"]["back"]
    assert [(s["n"], s["back"], s["by"]) for s in auction_stages.board([], {}, 100)] == [(0, None, {})] * 3


def test_every_sale_has_the_phase_the_room_was_in_when_he_was_named():
    drafts = [_buy(1, 120, "x"), _buy(2, 40, "y"), _buy(3, 20, "y"), _buy(1, 5, "x", "2032-33")]
    told = auction_stages.with_phase(drafts, 100)
    assert [(d["season"], d["pid"], d["phase"]) for d in told] == [
        ("2031-32", "p1", "splurge"),
        ("2031-32", "p2", "choosy"),
        ("2031-32", "p3", "bargains"),
        ("2032-33", "p1", "splurge"),
    ]
    assert [auction_stages.phase(g) for g in (0.549, 0.55, 0.8, 1.0)] == ["splurge", "choosy", "bargains", "bargains"]
