"""What a player has proved over the seasons, and what to be careful about.

Every season is read in points a week with the weeks he missed filled by a stand-in (the best player left free), since
that is what a missed week costs his manager. The seasons give a grade, by the points alone and never by what he cost:

  steady    STEADY points a week or more in every full season, two at least
  fair      FAIR points a week or more on average over two full seasons or more
  below     two full seasons or more, and less than that
  unproven  fewer than two full seasons in the league

A full season is one he played FULL of the weeks or more. What he is worth at a price is his ladder's business
(kbp.analytics.auction_ladder)."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics import auction_curves
from kbp.records import Row

STEADY: Final = 7.0
FAIR: Final = 6.5
FULL: Final = 1 / 3
SEASONS: Final = 2  # full seasons that prove anything
LOW: Final = 6.0  # points a game; a player under it in each of his last LOW_SEASONS seasons is red at any price
LOW_SEASONS: Final = 3
IDLE: Final = 4  # gameweeks without a game that call for a look at the injury news
GRADES: Final = ("steady", "fair", "below", "unproven")

type Season = Mapping[str, tuple[float, float]]  # pid -> (points a week, share of the weeks played)


def filled(points: float, share: float, stand_in: float) -> float:
    """Points a week with the missed weeks played by a stand-in."""
    return points + max(1 - share, 0.0) * stand_in


def histories(seasons: Mapping[str, Season], drafts: Sequence[Row], stand_in: float) -> dict[str, list[Row]]:
    """{pid: his seasons, oldest first}: {season, points, share, filled, bid} (`bid` None when he was not bought)."""
    paid = {(d["season"], d["pid"]): d["bid"] for d in drafts}
    out: dict[str, list[Row]] = {}
    for season in sorted(seasons):
        for pid, (points, share) in seasons[season].items():
            bid = paid.get((season, pid))
            if share or bid is not None:
                row = {
                    "season": season,
                    "points": points,
                    "share": share,
                    "filled": filled(points, share, stand_in),
                    "bid": bid,
                }
                out.setdefault(pid, []).append(row)
    return out


def usual_buys(history: Mapping[str, Sequence[Row]]) -> Row:
    """What a price usually buys, missed weeks filled, over every buy in the histories."""
    buys = [(r["bid"], r["filled"]) for rows in history.values() for r in rows if r["bid"] is not None]
    return auction_curves.rate([b for b, _ in buys], [p for _, p in buys])


def grade(rows: Sequence[Row]) -> str:
    """One of GRADES, from a player's history."""
    full = [r["filled"] for r in rows if r["share"] >= FULL]
    if len(full) < SEASONS:
        return "unproven"
    return "steady" if min(full) >= STEADY else "fair" if np.mean(full) >= FAIR else "below"


def low(rows: Sequence[Row]) -> bool:
    """Whether he gave under LOW points a game in every one of his last LOW_SEASONS seasons, oldest first. What he
    scored in a season is a fact, not an estimate, so nothing about next season softens it."""
    games = [r["points"] / r["share"] for r in rows if r["share"] > 0][-LOW_SEASONS:]
    return len(games) == LOW_SEASONS and max(games) < LOW


def _avoid(player: Row, given: str, is_low: bool) -> list[str]:
    """What his seasons say to be careful about: always when he is `low`, else when he will cost real money."""
    if is_low:
        return [f"under {LOW:.0f} points a game in each of his last {LOW_SEASONS} seasons"]
    price = player["rung"]
    told = {
        "unproven": f"fewer than {SEASONS} full seasons in the league, and the room will want about ${price:.0f}",
        "below": "has not given a starter's points over his seasons",
    }
    return [told[given]] if given in told and price >= auction_curves.CHEAP else []


def _check(player: Row, given: str, idle: int) -> list[str]:
    """What to look up before bidding."""
    rise = player["rung"] - (player["last_price"] or player["rung"])
    out = [f"no game for {idle} gameweeks: check the injury news"] if idle >= IDLE else []
    if rise >= auction_curves.JUMP:
        out.append(f"his price is up about ${rise:.0f} on what he last cost")
    if player["flop"] and given != "steady":
        out.append("cost real money last time and did not beat a stand-in")
    return out


def graded(rows: Sequence[Row], history: Mapping[str, Sequence[Row]], idle: Mapping[str, int]) -> dict[str, Row]:
    """{pid: {grade, low, seasons, avoid, check}} for every priced player."""
    out = {}
    for r in rows:
        mine = history.get(r["pid"], [])
        given = grade(mine)
        out[r["pid"]] = {
            "grade": given,
            "low": low(mine),
            "avoid": _avoid(r, given, low(mine)),
            "check": _check(r, given, idle.get(r["pid"], 0)),
            "seasons": list(mine),
        }
    return out


def until(history: Mapping[str, Sequence[Row]], season: str) -> dict[str, list[Row]]:
    """The histories as they stood before `season`."""
    return {p: kept for p, rows in history.items() if (kept := [r for r in rows if r["season"] < season])}
