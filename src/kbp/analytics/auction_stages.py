"""How the room behaves as an auction goes, by how much of its money is gone: it splurges, then it chooses, then it
hunts for bargains. By money and not by picks: in all three auctions the last $200 player went with 55 to 58% of it
gone, after 32, 23 and 20 picks, and from 80 to 85% a dollar gave back more than it cost. These are stages of the
auction; where a player belongs is his own label (kbp.analytics.auction_phase)."""

from collections.abc import Mapping, Sequence
from typing import Final

from kbp.analytics import auction_worth
from kbp.analytics.auction_going import RESTART
from kbp.records import Row

CHOOSY: Final = 0.8  # of the room's money gone: from here on it hunts for bargains
STAGES: Final = (  # (key, what the room is doing, the share of its money that is gone when it stops)
    ("splurge", "splurging", RESTART),
    ("choosy", "choosing", CHOOSY),
    ("bargains", "hunting for bargains", 1.0),
)


def _buys(picks: Sequence[Row], gave: Mapping[str, float], money: float) -> list[Row]:
    """One auction's buys: the share of the room's `money` that was `gone` before each, and what he gave `back`, his
    share by points above a free player of all that was spent."""
    known = [d for d in picks if d["pid"] in gave]
    dollar = sum(d["bid"] for d in known) / (sum(max(gave[d["pid"]], 0.0) for d in known) or 1.0)
    out, spent = [], 0.0
    for d in sorted(picks, key=lambda d: d["pick"]):
        if d["pid"] in gave:
            out.append({"gone": spent / money, "bid": d["bid"], "back": max(gave[d["pid"]], 0.0) * dollar})
        spent += d["bid"]
    return out


def _came(buys: Sequence[Row]) -> Row:
    """What they cost on average (`paid`) and gave `back` for a dollar; None of either without a buy."""
    if not buys:
        return {"n": 0, "paid": None, "back": None}
    paid = sum(b["bid"] for b in buys)
    return {"n": len(buys), "paid": paid / len(buys), "back": sum(b["back"] for b in buys) / paid}


def board(drafts: Sequence[Row], days: Mapping[str, Sequence[Row]], purse: float) -> list[Row]:
    """Each of the STAGES {key, name, until} with how the buys in it came out (`_came`), over the auctions `days`."""
    buys: list[Row] = []
    for season, rows in days.items():
        picks = auction_worth.drafted(drafts, season)
        gave = {r["pid"]: r["finish"] for r in rows if r["bid"]}
        buys += _buys(picks, gave, purse * len({d["manager"] for d in picks}))
    starts = [0.0, *(until for _, _, until in STAGES)]
    return [
        {"key": key, "name": name, "until": until, **_came([b for b in buys if start <= b["gone"] < until])}
        for start, (key, name, until) in zip(starts, STAGES, strict=False)
    ]
