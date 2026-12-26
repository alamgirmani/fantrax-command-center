"""Facts of past auctions the pages tell: the prices of each draft, what buys at each price gave, players new to the
league, keepers, and what each player has gone for."""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import (
    auction_curves,
    auction_going,
    auction_grades,
    auction_worth,
)
from kbp.records import Row

DEAREST: Final = 15  # players whose place in the running order is shown
FIRST: Final = 30  # and the opening picks the cheap ones are counted in
ZONES: Final = (1, 25, 60, 200, 260, 320)  # the prices, each up to the next, whose past buys are told together


def ladders(drafts: Sequence[Row]) -> list[Row]:
    """Each draft's prices from the dearest down, with the curve through them."""
    out = []
    for season in sorted({d["season"] for d in drafts}):
        picks = auction_worth.drafted(drafts, season)
        bids = sorted((d["bid"] for d in picks), reverse=True)
        dear = sorted(picks, key=lambda d: -d["bid"])[:DEAREST]
        out.append(
            {
                "season": season,
                "bids": bids,
                "curve": auction_going.ladder(bids),
                "named": float(np.mean([d["pick"] for d in dear])),  # when the dearest came up, on average
                "cheap": sum(d["bid"] <= auction_curves.DEAR for d in picks if d["pick"] <= FIRST),
            }
        )
    return [r for r in out if r["curve"]]


def _gave(came: Sequence[float], low: int, high: float) -> Row:
    return {
        "from": low,
        "to": None if high == float("inf") else high,
        "n": len(came),
        "star": float(np.mean([p >= auction_curves.STAR for p in came])),
        "poor": float(np.mean([p < auction_grades.STEADY for p in came])),
    }


def zones(histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    """What past buys in each of ZONES gave: how many there were, and the shares that gave a star's season and less than
    a steady starter's, missed weeks filled."""
    buys = [(s["bid"], s["filled"]) for mine in histories.values() for s in mine if s["bid"] is not None]
    held = [
        ([p for bid, p in buys if a <= bid < b], a, b) for a, b in zip(ZONES, (*ZONES[1:], float("inf")), strict=True)
    ]
    return [_gave(*zone) for zone in held if zone[0]]


def unknown(d: Row, histories: Mapping[str, Sequence[Row]]) -> bool:
    """Whether a buy had no game in the league in any season before."""
    return not any(s["share"] for s in histories.get(d["pid"], []) if s["season"] < d["season"])


def _came_good(buys: Sequence[Row]) -> Row:
    return {
        "n": len(buys),
        "beat": sum(b["over"] >= 0 for b in buys),
        "star": sum(b["filled"] >= auction_curves.STAR for b in buys),
        "steady": sum(b["filled"] >= auction_grades.STEADY for b in buys),
    }


def _new_buys(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    """Every buy of a player without a game in the league before: {bid, filled, over}, `over` against what his price
    usually buys. The first draft is left out: nobody has a season before it."""
    first, model = min(d["season"] for d in drafts), auction_grades.usual_buys(histories)
    came = {(p, s["season"]): s["filled"] for p, mine in histories.items() for s in mine}
    new = [
        (d["bid"], came[key])
        for d in drafts
        if d["season"] > first and unknown(d, histories) and (key := (d["pid"], d["season"])) in came
    ]
    return [{"bid": bid, "filled": gave, "over": gave - auction_curves.usually(model, bid)} for bid, gave in new]


def unknown_buys(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> Row | None:
    """What players without a game in the league before went for in past drafts (the `middle` price, and the `low` and
    `high` that half of them were between) and what they gave: in all, for up to CHEAP and for more. None without any.
    They get no colour: no way of giving them one from so few buys held in both drafts it could be tried on."""
    buys = _new_buys(drafts, histories)
    if not buys:
        return None
    low, middle, high = np.percentile([b["bid"] for b in buys], [25, 50, 75]).tolist()
    return {
        "low": low,
        "middle": middle,
        "high": high,
        "most": max(b["bid"] for b in buys),
        **_came_good(buys),
        "cheap": _came_good([b for b in buys if b["bid"] <= auction_curves.CHEAP]),
        "dear": _came_good([b for b in buys if b["bid"] > auction_curves.CHEAP]),
    }


def last_big(drafts: Sequence[Row]) -> dict[str, int]:
    """{season: the pick at which its last player at auction_curves.BIG or more was sold}."""
    out: dict[str, int] = {}
    for d in (d for d in drafts if d["bid"] >= auction_curves.BIG):
        out[d["season"]] = max(out.get(d["season"], 0), d["pick"])
    return out


def _told_by_price(buys: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> float | None:
    """How far the price of these buys told the points each gave: a rank correlation, None with too few."""
    came = {(p, s["season"]): s["filled"] for p, mine in histories.items() for s in mine}
    paid = [(d["bid"], came[key]) for d in buys if (key := (d["pid"], d["season"])) in came]
    return float(stats.spearmanr(paid).statistic) if len({b for b, _ in paid}) > 2 else None


def keepers_bought(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> Row:
    """What managers did about keepers: how many squads bought none, one, two..., what the ones after a squad's first
    cost, and how far a keeper's price `tells` his points."""
    squads: dict[tuple[str, str], list[Row]] = {(d["season"], d["manager"]): [] for d in drafts}
    keepers = sorted((d for d in drafts if d["pos"] == "G"), key=lambda d: d["pick"])
    for d in keepers:
        squads[d["season"], d["manager"]].append(d)
    counts = Counter(len(held) for held in squads.values())
    return {
        "squads": len(squads),
        "counts": [{"keepers": n, "squads": counts[n]} for n in sorted(counts)],
        "later": [d["bid"] for held in squads.values() for d in held[1:]],
        "tells": _told_by_price(keepers, histories),
    }


def bought(drafts: Sequence[Row]) -> dict[str, list[Row]]:
    """{pid: every price he has gone for}, the latest auction first, whether or not he then had a game."""
    out: dict[str, list[Row]] = {}
    for d in sorted(drafts, key=lambda d: d["season"], reverse=True):
        out.setdefault(d["pid"], []).append({"season": d["season"], "bid": d["bid"]})
    return out
