"""Facts of past auctions the pages tell: the prices of each draft, players new to the league, keepers, and every
time each player was bought."""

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
from kbp.analytics.auction_given import Played
from kbp.records import Row

SEASONS: Final = 3  # a player's latest seasons whose games are told
DEAREST: Final = 15  # players whose place in the running order is shown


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
            }
        )
    return [r for r in out if r["curve"]]


def unknown(d: Row, histories: Mapping[str, Sequence[Row]]) -> bool:
    """Whether a buy had no game in the league in any season before."""
    return not any(s["share"] for s in histories.get(d["pid"], []) if s["season"] < d["season"])


def _came_good(buys: Sequence[Row]) -> Row:
    return {
        "n": len(buys),
        "star": sum(b["filled"] >= auction_curves.STAR for b in buys),
        "steady": sum(b["filled"] >= auction_grades.STEADY for b in buys),
    }


def _new_buys(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    """Every buy of a player without a game in the league before: {bid, filled}. The first draft is left out: nobody has
    a season before it."""
    first = min(d["season"] for d in drafts)
    came = {(p, s["season"]): s["filled"] for p, mine in histories.items() for s in mine}
    new = [
        (d["bid"], came[key])
        for d in drafts
        if d["season"] > first and unknown(d, histories) and (key := (d["pid"], d["season"])) in came
    ]
    return [{"bid": bid, "filled": gave} for bid, gave in new]


def unknown_buys(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> Row | None:
    """What players without a game in the league before went for in past drafts (the `middle` price, and the `low` and
    `high` that half of them were between) and what they gave. None without any.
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


def bought(
    drafts: Sequence[Row],
    colours: Mapping[str, Mapping[str, str]] | None = None,
    histories: Mapping[str, Sequence[Row]] | None = None,
) -> dict[str, list[Row]]:
    """{pid: every time he was bought}, the latest auction first, whether or not he then had a game: what he went for,
    the colour he had at that price as it could be known that day (`level`, None without a record) the points a week he
    `gave`, missed weeks filled."""
    came = {(p, s["season"]): s["filled"] for p, mine in (histories or {}).items() for s in mine}
    out: dict[str, list[Row]] = {}
    for d in sorted(drafts, key=lambda d: d["season"], reverse=True):
        season, pid = d["season"], d["pid"]
        level, gave = (colours or {}).get(season, {}).get(pid), came.get((pid, season))
        out.setdefault(pid, []).append(
            {"season": season, "bid": d["bid"], "level": level, "gave": gave, "phase": d.get("phase")}
        )
    return out


def games(played: Sequence[Played]) -> dict[str, list[Row]]:
    """{pid: the share of the games he played in each season on file for him}, the latest first, SEASONS of them. The
    files say how many games he had and not why he missed the others."""
    out: dict[str, list[Row]] = {}
    for season, players, weeks in reversed(played):
        for pid, r in players.items():
            if r["gp"] and len(mine := out.setdefault(pid, [])) < SEASONS:
                mine.append({"season": season, "share": min(r["gp"] / weeks, 1.0)})
    return out
