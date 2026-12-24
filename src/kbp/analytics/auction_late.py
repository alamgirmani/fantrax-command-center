"""The end of the auction: how past drafts finished, whom to wait for, and the plan the draft-day coach follows.

Many of the best cheap buys are sold after pick 120 of 180, when a full squad cannot bid on them. So the plan
holds PLACES places and some MONEY back until then, and lists players to spend them on: regular starters the room
should sell for CHEAP or less, those it under-prices most first. The numbers of the plan are choices, set here once;
`history` and the record made by auction_prices show on every pull what they would have met in each past draft."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics.projection import PAST_WEEKS
from kbp.records import Row

RESERVE_SHARE: Final = 2 / 3  # the late window opens after this share of the picks: 120 of 180
EARLY_SHARE: Final = 5 / 9  # before this share, 100 of 180, a cheap player must be a regular to be worth a place
PLACES: Final = 6  # places held for the late window
MONEY: Final = (40, 60)  # dollars held for them
BID: Final = (5, 10)  # the opening bids for a late target
CHEAP: Final = 25  # the most a late target should cost
REGULAR: Final = 0.75  # the share of gameweeks a regular starter plays
STAR: Final = 9  # points a week that make a buy a hit: eleven players on it make a 100-point week
LISTED: Final = 20
FORWARDS: Final = 3  # forwards in every LISTED targets: cheap ones have come good least often
SPARES: Final = 2 * LISTED  # targets the coach knows, so the list refills as players go


def marks(total: int) -> dict[str, int]:
    """The picks the plan turns on, for an auction of `total` players."""
    return {"total": total, "early": round(total * EARLY_SHARE), "late": round(total * RESERVE_SHARE)}


def targets(rows: Sequence[Row], count: int) -> list[Row]:
    """The late targets among priced players: outfield regulars expected at CHEAP or less, best edge first."""
    fits = [r for r in rows if r["pos"] != "G" and r["avail"] >= REGULAR and r["exp_price"] <= CHEAP]
    room = {"F": count * FORWARDS // LISTED}
    out: list[Row] = []
    for r in sorted(fits, key=lambda r: -r["edge"]):
        if room.get(r["pos"], count) > 0 and len(out) < count:
            room[r["pos"]] = room.get(r["pos"], count) - 1
            out.append(r)
    return out


def summary(points: Sequence[float]) -> Row:
    """What a group of players gave: how many, their average points a week, and how many were hits."""
    average = float(np.mean(points)) if points else None
    return {"n": len(points), "average": average, "hits": sum(p >= STAR for p in points)}


def _window(after: Sequence[Row], weekly: Mapping[str, float]) -> Row:
    """What sold after the late window opened, and the hits among it."""
    bids = [d["bid"] for d in after]
    hits = [d["bid"] for d in after if weekly.get(d["pid"], 0.0) >= STAR]
    return {
        "sold": len(after), "price": float(np.mean(bids)) if bids else None, "hits": len(hits),
        "small": sum(b <= BID[1] for b in hits), "dearest": max(hits, default=None),
    }  # fmt: skip


def _purse(before: Sequence[Row], manager: str, size: int, budget: float) -> tuple[int, float]:
    """(places, money) a manager still had after the picks in `before`."""
    mine = [d["bid"] for d in before if d["manager"] == manager]
    return size - len(mine), budget - sum(mine)


def _draft(season: str, picks: Sequence[Row], weekly: Mapping[str, float], size: int, budget: float, user: str) -> Row:
    managers = {d["manager"] for d in picks}
    late = marks(size * len(managers))["late"]
    before = [d for d in picks if d["pick"] <= late]
    yours = _purse(before, user, size, budget) if user in managers else (None, None)
    theirs = np.median([_purse(before, m, size, budget) for m in managers - {user}], axis=0).tolist()
    return {
        "season": season, "from": late, **_window([d for d in picks if d["pick"] > late], weekly),
        "your_places": yours[0], "your_money": yours[1], "their_places": theirs[0], "their_money": theirs[1],
    }  # fmt: skip


def history(drafts: Sequence[Row], weekly: Mapping[str, Mapping[str, float]], size: int, budget: float, user: str) -> list[Row]:  # fmt: skip
    """How each past draft went once the late window opened: what sold, the hits, and who could still bid.
    `weekly` is each season's {pid: points a week}."""
    return [
        _draft(s, picks, points, size, budget, user)
        for s, points in weekly.items()
        if (picks := [d for d in drafts if d["season"] == s])
    ]


def coach(rows: Sequence[Row], teams: int, size: int, budget: float, usual: Sequence[int]) -> Row:
    """What the simulator's live coach needs: the plan's numbers, the targets, every player's prices, and
    the `usual` price at each pick (auction_curves.usual)."""
    return {
        **marks(teams * size), "size": size, "budget": budget, "places": PLACES, "money": MONEY, "bid": BID,
        "cheap": CHEAP, "regular": REGULAR, "listed": LISTED, "usual": list(usual), "targets": [r["pid"] for r in targets(rows, SPARES)],
        "players": {r["pid"]: {"walk": r["walk_away"], "exp": r["exp_price"], "rung": r["rung"], "plays": r["avail"],
                                "week": r["points"] / PAST_WEEKS} for r in rows},
    }  # fmt: skip
