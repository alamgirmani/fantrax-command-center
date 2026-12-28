"""How the price list has held: every past auction told as it could be told on its day (kbp.analytics.auction_base), and
what came of it.

  bought, all  the chance told that a player gives no more than a free one, and the share that did. It is learned from
               the players bought, so for the others it is too low: what the room knew of them (an injury, a move, a
               lost place) is not on file
  passed       the players worth BIG or more whom nobody bought
  edge         the buys that cost BIG or more under their worth, against `plain`: buys of up to BIG with an edge under
               LITTLE
  over         the buys that cost FAR or more over their worth

Epic players are good at any price, so they have no edge and stand in none of the last four. What a player gave is his
points of the season above a free player's."""

from collections.abc import Sequence
from typing import Final

import numpy as np

from kbp.analytics import auction_base, auction_ladder
from kbp.analytics.auction_base import Base, Day
from kbp.records import Row

BIG: Final = 40  # dollars of worth, or of edge, that make a player look like a find
LITTLE: Final = 20  # dollars of edge that make nothing of a buy
FAR: Final = 60  # dollars over his worth that make a buy a dear one


def told(day: Day) -> list[Row]:
    """The players of one auction: {said, gave, paid, good}, `paid` 0 for whom nobody bought and `good` the most he was
    worth, None for the epic ones."""
    return [
        {
            "said": day.values[p]["flop"],
            "gave": r["finish"],
            "paid": r["bid"] or 0.0,
            "good": None if auction_ladder.any_price(ladder) else auction_ladder.good_to(ladder),
        }
        for r in day.rows
        if (ladder := day.ladders.get(p := r["pid"])) and p in day.values
    ]


def _came(rows: Sequence[Row]) -> Row | None:
    if not rows:
        return None
    means = {k: float(np.mean([r[k] for r in rows])) for k in ("said", "gave", "paid")}
    return {"n": len(rows), **means, "flop": float(np.mean([r["gave"] <= 0 for r in rows]))}


def _edges(rows: Sequence[Row]) -> list[tuple[float, Row]]:
    """The buys that had a worth to set the price against, each with its edge."""
    return [(r["good"] - r["paid"], r) for r in rows if r["good"] and r["paid"]]


def _sold(edges: Sequence[tuple[float, Row]]) -> dict[str, Row | None]:
    """What came of the buys by their edge."""
    return {
        "edge": _came([r for edge, r in edges if edge >= BIG]),
        "plain": _came([r for edge, r in edges if edge < LITTLE and r["paid"] <= BIG]),
        "over": _came([r for edge, r in edges if edge <= -FAR]),
    }


def held(rows: Sequence[Row]) -> Row | None:
    """{bought, all, passed, edge, plain, over}: each {n, said, gave, paid, flop} over the players `told` of, or None
    for a group nobody is in. None without anybody."""
    if not rows:
        return None
    groups = {"bought": _came([r for r in rows if r["paid"]]), "all": _came(rows)}
    passed = _came([r for r in rows if not r["paid"] and (r["good"] or 0) >= BIG])
    return {**groups, "passed": passed, **_sold(_edges(rows)), "big": BIG, "little": LITTLE, "far": FAR}


def board(base: Base, drafts: Sequence[Row]) -> Row | None:
    """How the list has held over every past auction, each told from the others and from what was known on its day."""
    days = [auction_base.on_the_day(base, drafts, s) for s in sorted(base.days)]
    return held([r for day in days if day for r in told(day)])
