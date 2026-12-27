"""What the room is doing as an auction goes, its phase, by how much of its money is gone: it splurges, then it chooses,
then it hunts for bargains. By money and not by picks: in all three auctions the last $200 player went with 55 to 58% of
it gone, after 32, 23 and 20 picks, and from 80 to 85% a dollar gave back more than it cost. Every page takes the phase
of a sale from here (`with_phase`), and the simulator reads the same STAGES. A player's own label is his type
(kbp.analytics.auction_phase)."""

from collections.abc import Mapping, Sequence
from typing import Final

from kbp.analytics import auction_worth
from kbp.analytics.auction_going import RESTART
from kbp.records import Row

CHOOSY: Final = 0.8  # of the room's money gone: from here on it hunts for bargains
STAGES: Final = (  # the phases: (key, what the room is doing, the share of its money that is gone when it stops)
    ("splurge", "splurging", RESTART),
    ("choosy", "choosing", CHOOSY),
    ("bargains", "hunting for bargains", 1.0),
)


TAGS: Final = {"splurge": "splurging", "choosy": "choosing", "bargains": "bargains"}  # the short names, beside a price


def phase(gone: float) -> str:
    """The key of the phase the room is in with so much of its money `gone`."""
    return next((key for key, _, until in STAGES if gone < until), STAGES[-1][0])


def phased(picks: Sequence[Row], purse: float) -> list[Row]:
    """One auction's sales in order, each with the phase the room was in when he was named."""
    money, out, spent = purse * len({d["manager"] for d in picks}), [], 0.0
    for d in sorted(picks, key=lambda d: d["pick"]):
        out.append({**d, "phase": phase(spent / money)})
        spent += d["bid"]
    return out


def with_phase(drafts: Sequence[Row], purse: float) -> list[Row]:
    """The sales of every auction, each with the `phase` the room was in: what every page that tells a price reads."""
    seasons = sorted({d["season"] for d in drafts})
    return [d for s in seasons for d in phased(auction_worth.drafted(drafts, s), purse)]


def _came(buys: Sequence[Row], dollar: float) -> Row:
    """What buys cost on average (`paid`) and gave `back` for a dollar, a point above a free player being worth so many
    dollars; None of either without a buy."""
    if not buys:
        return {"n": 0, "paid": None, "back": None}
    paid = sum(b["bid"] for b in buys)
    return {"n": len(buys), "paid": paid / len(buys), "back": sum(b["gave"] for b in buys) * dollar / paid}


def _known(sales: Sequence[Row], gave: Mapping[str, float]) -> tuple[list[Row], float]:
    """(the sales of the players whose season is known, with what each `gave`, the dollars that one point above a free
    player is worth)."""
    known = [{**d, "gave": max(gave[d["pid"]], 0.0)} for d in sales if d["pid"] in gave]
    return known, sum(d["bid"] for d in known) / (sum(d["gave"] for d in known) or 1.0)


def _auction(picks: Sequence[Row], gave: Mapping[str, float], purse: float) -> dict[str, Row]:
    """{phase: how its buys came out (`_came`), the pick it `ended` at and the `money` of the buys} of one auction.
    `gave` is the points above a free player of everybody whose season is known."""
    sales = phased(picks, purse)
    known, dollar = _known(sales, gave)
    out = {}
    for key, _, _ in STAGES:
        mine = [d for d in known if d["phase"] == key]
        ended = max((d["pick"] for d in sales if d["phase"] == key), default=None)
        out[key] = {**_came(mine, dollar), "ended": ended, "money": sum(d["bid"] for d in mine)}
    return out


def _together(each: Sequence[Row]) -> Row:
    """The buys of a phase over every auction: how many, what they cost and gave back."""
    n, money = sum(r["n"] for r in each), sum(r["money"] for r in each)
    back = sum(r["back"] * r["money"] for r in each if r["n"])
    return {"n": n, "paid": money / n if n else None, "back": back / money if money else None}


def board(drafts: Sequence[Row], days: Mapping[str, Sequence[Row]], purse: float) -> list[Row]:
    """Each phase {key, name, tag, until} with how the buys in it came out over the auctions `days`, and `by` season."""
    each = {
        s: _auction(auction_worth.drafted(drafts, s), {r["pid"]: r["finish"] for r in rows if r["bid"]}, purse)
        for s, rows in sorted(days.items())
    }
    return [
        {
            "key": key,
            "name": name,
            "tag": TAGS[key],
            "until": until,
            **_together([told[key] for told in each.values()]),
            "by": {s: {k: told[key][k] for k in ("n", "paid", "back", "ended")} for s, told in each.items()},
        }
        for key, name, until in STAGES
    ]
