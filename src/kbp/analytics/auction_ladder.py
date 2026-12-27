"""The price ladder of every player: the colour he has at each price, from a steal to buying him at your own risk.

No player is good or bad value by himself, only at a price. His is set against his rational price
(kbp.analytics.auction_value), which comes from what players have done and never from what anybody paid: up to it the
price is right, well under it he is a steal, and past it come a small doubt, a warning and the risk that is all yours.
How far past is in dollars, by the tier his rational price falls in (STEPS of that tier's middle price): $20 too much
is a lot for a $20 player and little for a star.

Two kinds of players do not follow it. One who was `low` (auction_grades) three seasons running is at your risk at any
price. An `epic` one (auction_phase) is never yellow or red: he is a good buy at any price.

`tested` colours the buys of every past auction at the price paid, knowing the others only, and tells what each colour
gave back."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics import auction_going, auction_grades
from kbp.records import Row

LEVELS: Final = {  # the colours from the best down, and the word each goes with
    "steal": "Steal",
    "right": "Right price",
    "doubt": "Small doubt",
    "warning": "Warning",
    "risk": "At your risk",
}
GOOD: Final = ("steal", "right")
STEPS: Final = (-0.5, 0.0, 0.5, 1.5)  # how far past his rational price each colour but the last holds, in middle prices

type Bands = list[tuple[str, int | None]]  # (level, the highest price it holds to), None for no end


def rules() -> Row:
    """Where the colours change, for the page to say."""
    return {"steps": STEPS, "low": {"points": auction_grades.LOW, "seasons": auction_grades.LOW_SEASONS}}


def tiers(prices: Sequence[float]) -> Row:
    """{splits, middle}: the rational prices that split the players bought into four groups of about the same size, and
    the middle price of each group."""
    splits = auction_going.tiers(prices)
    groups = [[p for p in prices if auction_going.tier(p, splits) == k] for k in range(len(splits) + 1)]
    return {"splits": splits, "middle": [float(np.median(g or prices or [1.0])) for g in groups]}


def bands(player: Row, tier: Row) -> Bands:
    """His ladder: each level he can have and the highest whole price it holds to, the best first, for a player {price,
    low, epic}. An epic player's stays right past his rational price."""
    if player["low"]:
        return [("risk", None)]
    middle = tier["middle"][auction_going.tier(player["price"], tier["splits"])]
    tops = [int(player["price"] + step * middle) for step in STEPS]
    out: Bands = [(key, top) for key, top in zip(LEVELS, tops, strict=False) if top >= 1]
    if player["epic"]:
        return [*(b for b in out if b[0] == "steal"), ("right", None)]
    return [*out, ("risk", None)]


def level(ladder: Bands, price: float) -> str:
    """The colour he has at `price`. The draft room's coach reads the ladder the same way."""
    return next(key for key, top in ladder if top is None or max(round(price), 1) <= top)


def good_to(ladder: Bands) -> int:
    """The most he is worth paying: the top of the last good colour, 0 without one."""
    return max((top or 0 for key, top in ladder if key in GOOD), default=0)


def any_price(ladder: Bands) -> bool:
    """Whether he is a good buy whatever he costs."""
    return ladder[-1][0] in GOOD


def past(ladder: Bands, price: float) -> float:
    """The dollars `price` is past the most he is worth, the least bid being free of blame."""
    return 0.0 if any_price(ladder) else max(price - max(good_to(ladder), 1), 0.0)


def worth(ladder: Bands, price: float) -> str:
    """What he is good for, in words, with his rational `price`."""
    if any_price(ladder):
        return f"good at any price, worth ${price:.0f}"
    good = good_to(ladder)
    return f"good up to ${good}" if good else "at your risk at any price"


def _came(key: str, buys: Sequence[Row]) -> Row:
    paid = sum(b["bid"] for b in buys)
    return {
        "key": key,
        "n": len(buys),
        "paid": paid / len(buys),
        "back": sum(b["back"] for b in buys) / paid,
        "flop": float(np.mean([b["back"] == 0 for b in buys])),
    }


def _coloured(bought: Sequence[Row], ladder: Mapping[str, Bands]) -> list[Row]:
    """One auction's buys with the colour each had at the price paid and what he gave `back`: his share, by the points
    above a free player, of all the money spent."""
    gave = {b["pid"]: max(b["finish"], 0.0) for b in bought}
    dollar = sum(b["bid"] for b in bought) / (sum(gave.values()) or 1.0)
    return [
        {"level": level(ladder[p], b["bid"]), "bid": b["bid"], "back": gave[p] * dollar}
        for b in bought
        if (p := b["pid"]) in ladder
    ]


def tested(auctions: Sequence[Sequence[Row]], ladders: Sequence[Mapping[str, Bands]]) -> list[Row]:
    """What each colour gave back for its money: the buys {pid, bid, finish} of every auction by its `ladders`. A dollar
    gives a dollar back on average; `flop` is the share who gave no more than a free player."""
    buys = [b for bought, ladder in zip(auctions, ladders, strict=True) for b in _coloured(bought, ladder)]
    held = {key: [b for b in buys if b["level"] == key] for key in LEVELS}
    return [_came(key, b) for key, b in held.items() if b]
