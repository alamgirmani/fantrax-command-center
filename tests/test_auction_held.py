"""How the price list has held over past auctions (kbp.analytics.auction_held)."""

from types import SimpleNamespace

import pytest

from kbp.analytics import auction_held as ah

EPIC, PLAIN = [("steal", 50), ("right", None)], [("steal", 20), ("right", 60), ("risk", None)]


def test_a_day_is_told_with_what_was_paid_and_what_came():
    rows = [{"pid": p, "bid": b, "finish": f} for p, b, f in (("a", 10, 5.0), ("b", None, -3.0), ("c", 300, 90.0))]
    values = {p: {"flop": 0.4} for p in "abc"}
    day = SimpleNamespace(rows=[*rows, {"pid": "new", "bid": 9, "finish": 1.0}], values=values,
                          ladders={"a": PLAIN, "b": [("risk", None)], "c": EPIC})  # fmt: skip
    assert [(r["paid"], r["good"], r["gave"]) for r in ah.told(day)] == [
        (10, 60, 5.0),
        (0.0, 0, -3.0),
        (300, None, 90.0),
    ]


def test_every_buy_falls_where_its_edge_puts_it():
    def r(good, paid, gave, said=0.3):
        return {"good": good, "paid": paid, "gave": gave, "said": said}

    rows = [r(50, 10, 40.0), r(50, 11, 9.0), r(29, 10, 0.0), r(30, 10, 7.0), r(200, 260, 90.0), r(200, 259, 1.0)]
    told = ah.held([*rows, r(40, 0, -5.0), r(39, 0, 5.0), r(None, 300, 99.0), r(0, 5, -9.0)])
    assert (told["edge"]["n"], told["edge"]["gave"], told["edge"]["paid"]) == (1, 40.0, 10)
    assert told["plain"]["n"] == 1 and told["plain"]["flop"] == 1.0  # as good as a free player is a flop
    assert told["over"]["n"] == 1 and told["over"]["gave"] == 90.0
    assert told["passed"]["n"] == 1 and told["passed"]["said"] == pytest.approx(0.3)
    assert told["bought"]["n"] == 8 and told["all"]["n"] == 10  # the epic one and the one at risk count there only
    assert ah.held([]) is None and ah.held([r(None, 300, 99.0)])["edge"] is None
