"""Where the points are and where the auction's money goes: every point scored in a season by anybody, by position and
by club, against what the auction bought and paid, and what it left for the season.

A player counts for the last club and the first position the season's file gives him. Shares of points are of all the
points scored; shares of money are of all the money spent. That a club's share of the money is larger than its share of
the points does not make its players poor buys: a star costs more than his points alone, since he fills one place."""

from collections.abc import Mapping, Sequence
from typing import Final

from kbp.analytics import auction_grades
from kbp.records import Row

POSITIONS: Final = {"G": "Keepers", "D": "Defenders", "M": "Midfielders", "F": "Forwards"}
DEAREST: Final = 5  # clubs whose share is told together
SHOWN: Final = 10  # players nobody bought that are listed
DETAIL: Final = ("clubs", "positions", "unbought")  # told of the latest season only: a finished one stays as it is


def _sum(players: Sequence[Row], key: str) -> float:
    return float(sum(p[key] for p in players))


def _part(name: str, mine: Sequence[Row], points: float, money: float) -> Row:
    """One position or club: its `points` and `money` shares, and how many of its points were `bought`."""
    scored, sold = _sum(mine, "pts"), [p for p in mine if p["bid"] is not None]
    return {
        "name": name,
        "scored": scored,
        "points": scored / points,
        "money": _sum(sold, "bid") / money,
        "n": len(sold),
        "bought": _sum(sold, "pts") / scored if scored > 0 else 0.0,
    }


def _clubs(players: Sequence[Row], points: float, money: float) -> list[Row]:
    """Every club, the one with the most points first."""
    names = sorted({p["club"] for p in players if p["club"]})
    return sorted(
        (_part(c, [p for p in players if p["club"] == c], points, money) for c in names), key=lambda c: -c["scored"]
    )


def _dearest(clubs: Sequence[Row]) -> Row:
    """The clubs that took the most money, with their shares together."""
    most = sorted(clubs, key=lambda c: -c["money"])[:DEAREST]
    return {"clubs": [c["name"] for c in most], "money": _sum(most, "money"), "points": _sum(most, "points")}


def _left(free: Sequence[Row], weeks: int) -> Row:
    """What the players nobody bought gave: their points, how many were steady starters, and the best of them."""
    best = sorted(free, key=lambda p: -p["pts"])[:SHOWN]
    return {
        "left": _sum(free, "pts"),
        "steady": sum(p["pts"] / weeks >= auction_grades.STEADY for p in free),
        "unbought": [{**p, "week": p["pts"] / weeks} for p in best],
    }


def _season(season: str, scored: Mapping[str, Row], weeks: int, bids: Mapping[str, float], purse: float) -> Row:
    """A season from its players {name, club, pos, pts} and what was paid for each."""
    players = [{**p, "bid": bids.get(pid)} for pid, p in scored.items()]
    points, money = _sum(players, "pts"), float(sum(bids.values()))
    left, clubs = _left([p for p in players if p["bid"] is None], weeks), _clubs(players, points, money)
    return {
        "season": season,
        "weeks": weeks,
        "points": points,
        "week": points / weeks,
        "sold": len(bids),
        "unspent": purse - money,
        "bought": 1 - left["left"] / points,
        **left,
        "clubs": clubs,
        "dearest": _dearest(clubs),
        "positions": [
            _part(name, [p for p in players if p["pos"] == q], points, money) for q, name in POSITIONS.items()
        ],
    }


def _told(seasons: Sequence[Row]) -> Row:
    """A row for each of the `seasons`, and the DETAIL of the first of them."""
    rows = [{k: v for k, v in s.items() if k not in DETAIL} for s in seasons]
    return {"seasons": rows, "now": {k: seasons[0][k] for k in DETAIL}, "floor": auction_grades.STEADY}


def board(
    drafts: Sequence[Row], scored: Mapping[str, Mapping[str, Row]], weeks: Mapping[str, int], budget: float
) -> Row | None:
    """{seasons, now, floor}: every season with both an auction and points on file, the latest first, and the latest by
    club and position (`now`); `floor` is the points a week of a steady starter. None without one."""
    out = []
    for season in sorted({d["season"] for d in drafts if scored.get(d["season"])}, reverse=True):
        picks = [d for d in drafts if d["season"] == season]
        purse = budget * len({d["manager"] for d in picks})
        out.append(_season(season, scored[season], weeks[season], {d["pid"]: d["bid"] for d in picks}, purse))
    return _told(out) if out else None
