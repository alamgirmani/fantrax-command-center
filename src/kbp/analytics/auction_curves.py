"""How the price falls as an auction goes on, and how many points each buy gave for its money. Money is what a buy cost;
what it gave is points a week: his season's points over the gameweeks played, so a season still going compares with a
finished one.

Lined up from the dearest down, every draft's prices fall along nearly the same curve, which kbp.analytics.auction_going
prices the next one by:

  price of the k-th dearest = 1 + start * exp(-(k / pace) ** shape)

`pace` is how slowly it falls and `shape` how: below 1 it drops at once and then trails off, above 1 it holds and then
drops.

Every buy falls in one group, by the colour the player had at the price paid as it could be known that day
(kbp.analytics.auction_base.coloured), or Unknown without a record. What he gave is a great return from STAR a week (the
league manager's own line), a poor one under STARTER (about the best player left free once every team's starting places
are filled)."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np
from scipy.optimize import curve_fit

from kbp.records import Row

STARTER: Final = 6  # points a week; under this a free player does as well
STAR: Final = 10  # points a week of a star: the league manager's own line (2026-12-25)
MIN_PICKS: Final = 20  # sales a draft needs to be drawn, or a curve fitted
RUN: Final = 15  # picks averaged together where the points are drawn by pick
BIG: Final = 200  # a price only stars fetch
FEWEST: Final = 3  # sales an average is drawn from
UNKNOWN: Final = "note"  # the group of the players without a record


def _fall(n: np.ndarray, start: float, pace: float, shape: float) -> np.ndarray:
    return 1 + start * np.exp(-((n / pace) ** shape))


def fit(bids: Sequence[float]) -> Row | None:
    """The curve through one draft's prices, the dearest first. None with too few bids or no fall to fit."""
    if len(bids) < MIN_PICKS:
        return None
    n, bid = np.arange(1.0, len(bids) + 1), np.array(bids, float)
    begin, bounds = [bid.max(), n.max() / 5, 1.0], ([1, 0.5, 0.2], [5000, 500, 4])
    try:
        found = curve_fit(_fall, n, bid, p0=begin, bounds=bounds, maxfev=20000)[0]
    except RuntimeError:
        return None
    return dict(zip(("start", "pace", "shape"), found.tolist(), strict=True))


def price_at(curve: Mapping[str, Any], places: Sequence[int]) -> list[float]:
    """The curve's price at each of `places`."""
    return _fall(np.array(places, float), *(curve[k] for k in ("start", "pace", "shape"))).tolist()


def returned(points: float) -> str:
    """Whether a buy that gave `points` a week was a star, fair or poor."""
    return "star" if points >= STAR else "fair" if points >= STARTER else "poor"


def _average(buys: Sequence[Row], key: str) -> float | None:
    return float(np.mean([b[key] for b in buys])) if buys else None


def _managers(buys: Sequence[Row], levels: Mapping[str, str]) -> list[Row]:
    """How many of each manager's buys fell in each group, and the points a week a whole squad gave in an average
    draft, most first."""
    out = []
    for m in sorted({b["manager"] for b in buys}):
        mine = [b for b in buys if b["manager"] == m]
        drafts = len({b["season"] for b in mine})
        out.append(
            {
                "manager": m,
                "buys": len(mine),
                "drafts": drafts,
                "counts": {k: sum(b["group"] == k for b in mine) for k in levels},
                "points": sum(b["points"] for b in mine) / drafts,
            }
        )
    return sorted(out, key=lambda r: -r["points"])


def _spans(buys: Sequence[Row], width: int) -> list[Row]:
    """The buys in runs of `width` picks: {from, to, paid, points}, averages of each run."""
    out = []
    for first in range(1, max(b["pick"] for b in buys) + 1, width):
        inside = [b for b in buys if first <= b["pick"] < first + width]
        if inside:
            out.append(
                {
                    "from": first,
                    "to": first + width - 1,
                    "paid": _average(inside, "bid"),
                    "points": _average(inside, "points"),
                }
            )
    return out


type Colours = Mapping[str, Mapping[str, str]]  # {season: {pid: his colour at the price paid}}


def _buys(
    drafts: Sequence[Row], weekly: Mapping[str, Mapping[str, float]], names: Mapping[str, str], colours: Colours
) -> list[Row]:
    """Every buy with its points a week, what sort of return that was (`gave`) and its group."""
    out = []
    for d in (d for d in drafts if d["season"] in weekly):
        points = weekly[d["season"]].get(d["pid"], 0.0)
        kept = {k: d[k] for k in ("season", "pick", "pid", "pos", "manager", "bid")}
        colour = colours.get(d["season"], {}).get(d["pid"], UNKNOWN)
        name = names.get(d["pid"], d["name"])
        kept["phase"] = d.get("phase")
        out.append({**kept, "name": name, "points": points, "gave": returned(points), "group": colour})
    return out


def _running(buys: Sequence[Row], last: int) -> list[list[float]]:
    """[pick, average price] of the sales within half a RUN of each pick, where there are FEWEST of them."""

    def near(n: int) -> list[float]:
        return [b["bid"] for b in buys if abs(b["pick"] - n) <= RUN // 2]

    return [[n, float(np.mean(bids))] for n in range(1, last + 1) if len(bids := near(n)) >= FEWEST]


def _split(mine: Sequence[Row], last: int) -> Row:
    """The prices of a draft as it went, the stars (BIG or more) apart from everybody else. One line for both would run
    through the gap between them, where hardly anybody was sold."""
    stars, rest = [b for b in mine if b["bid"] >= BIG], [b for b in mine if b["bid"] < BIG]
    return {
        "stars": {
            "line": _running(stars, last),
            "n": len(stars),
            "paid": _average(stars, "bid"),
            "last": max((b["pick"] for b in stars), default=0),
        },
        "rest": {"line": _running(rest, last), "n": len(rest), "paid": _average(rest, "bid")},
    }


def _drawn(season: str, mine: Sequence[Row]) -> Row:
    """What the card shows of one draft: its prices as it went, and how its picks did in runs."""
    last = max(b["pick"] for b in mine)
    return {"season": season, "last": last, "split": _split(mine, last), "runs": _spans(mine, RUN)}


def board(
    drafts: Sequence[Row],
    weekly: Mapping[str, Mapping[str, float]],
    names: Mapping[str, str],
    colours: Colours,
    levels: Mapping[str, str],
) -> Row | None:
    """The price curves, and what each manager bought. `weekly` is each season's {pid: points a week}, `names` the short
    name of anyone still in the league, `levels` the name of each colour."""
    seasons, buys = sorted(weekly), _buys(drafts, weekly, names, colours)
    levels = {**levels, UNKNOWN: "Unknown"}
    drafted = {s: [b for b in buys if b["season"] == s] for s in seasons}
    curves = [_drawn(s, mine) for s, mine in drafted.items() if len(mine) >= MIN_PICKS]
    if not curves:
        return None
    return {
        "curves": curves,
        "big": BIG,
        "run": RUN,
        "buys": buys,
        "seasons": seasons,
        "levels": levels,
        "managers": _managers(buys, levels),
        "star": STAR,
        "starter": STARTER,
    }
