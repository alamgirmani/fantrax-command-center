"""How the price falls as an auction goes on, and how many points each buy gave for its money. Money is what a buy cost;
what it gave is points a week: his season's points over the gameweeks played, so a season still going compares with a
finished one.

A draft opens at its dearest and falls away: the best players are named first, while everybody still has money. Each
draft gets its own curve through its own bids,

  price at pick n = 1 + start * exp(-(n / pace) ** shape)

`pace` is how slowly it falls and `shape` how: below 1 it drops at once and then trails off, above 1 it holds and then
drops. Where the dearest players were not named first the price rises before it falls, and the curve is
1 + start * (n / OPENING) ** rise * exp(-n / pace) if that tells bids it has not seen better. The years differ in the
order players were named, not in what the room pays: lined up from the dearest down, every draft falls along the same
curve (kbp.analytics.auction_going).

Every buy falls in one group, by the colour the player had at the price paid as it could be known that day
(kbp.analytics.auction_base.coloured), or Unknown without a record. What he gave is a great return from STAR a week (the
league manager's own line), a poor one under STARTER (about the best player left free once every team's starting places
are filled). What a price usually buys is one curve through every buy, points a week = free + gain * (price / 100) **
bend; a player who beats it gave more than his price usually does."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np
from scipy.optimize import curve_fit

from kbp.records import Row

STARTER: Final = 6  # points a week; under this a free player does as well
STAR: Final = 10  # points a week of a star: the league manager's own line (2026-12-25)
MIN_PICKS: Final = 20  # bids a curve needs
OPENING: Final = 10  # the pick a rise is measured from
FOLDS: Final = 10
EXAMPLES: Final = 2  # named at either end of each group
RUN: Final = 15  # picks averaged together where the points are drawn by pick
STAGE: Final = 30  # picks in each stage of the table
BIG: Final = 200  # a price only stars fetch
FEWEST: Final = 3  # sales an average is drawn from
UNKNOWN: Final = "note"  # the group of the players without a record


def _fall(n: np.ndarray, start: float, pace: float, shape: float, rise: float = 0.0) -> np.ndarray:
    return 1 + start * (n / OPENING) ** rise * np.exp(-((n / pace) ** shape))


def _rise(n: np.ndarray, start: float, pace: float, rise: float) -> np.ndarray:
    return _fall(n, start, pace, 1.0, rise)


def _solve(n: np.ndarray, bid: np.ndarray, rises: bool) -> list[float]:
    """[start, pace, shape, rise] of one of the two shapes through the bids."""
    start, long = [bid.max(), n.max() / 5], 20000
    if rises:
        a, pace, rise = curve_fit(
            _rise, n, bid, p0=[*start, 0.3], bounds=([1, 0.5, -0.5], [9000, 500, 4]), maxfev=long
        )[0]
        return [float(a), float(pace), 1.0, float(rise)]
    found = curve_fit(_fall, n, bid, p0=[*start, 1.0], bounds=([1, 0.5, 0.2], [5000, 500, 4]), maxfev=long)[0]
    return [*found.tolist(), 0.0]


def _unseen(n: np.ndarray, bid: np.ndarray, rises: bool) -> float:
    """How far a shape is from bids it was not fitted on: the squared error over FOLDS turns at leaving some out."""
    turn = np.arange(len(n)) % FOLDS
    return sum(
        float(((bid[turn == k] - _fall(n[turn == k], *_solve(n[turn != k], bid[turn != k], rises))) ** 2).sum())
        for k in range(FOLDS)
    )


def fit(picks: Sequence[Row], may_rise: bool = True) -> Row | None:
    """One draft's curve: its numbers, how closely the bids follow it, its `peak` price and the pick it comes at, and
    the picks where the price has fallen to a half and a tenth of that. The shape that only falls is kept unless the
    one that rises first tells unseen bids better. None with too few bids or no fall to fit."""
    if len(picks) < MIN_PICKS:
        return None
    n, bid = (np.array([d[k] for d in picks], float) for k in ("pick", "bid"))
    try:
        rises = may_rise and _unseen(n, bid, rises=True) < _unseen(n, bid, rises=False)
        found = _solve(n, bid, rises)
    except RuntimeError:
        return None
    off, line = bid - _fall(n, *found), _fall(np.arange(1.0, 1000.0), *found)
    top = int(line.argmax())

    def when(price: float) -> int:
        return top + 1 + int((line[top:] <= price).argmax())

    return {
        **dict(zip(("start", "pace", "shape", "rise"), found, strict=True)),
        "last": int(n.max()),
        "follows": 1 - float((off**2).sum() / ((bid - bid.mean()) ** 2).sum()),
        "miss": float(np.median(np.abs(off))),
        "peak": float(line[top]),
        "peak_at": top + 1,
        "half": when(line[top] / 2),
        "tenth": when(line[top] / 10),
    }


def price_at(curve: Mapping[str, Any], picks: Sequence[int]) -> list[float]:
    """The curve's price at each of `picks`."""
    return _fall(np.array(picks, float), *(curve[k] for k in ("start", "pace", "shape", "rise"))).tolist()


def returned(points: float) -> str:
    """Whether a buy that gave `points` a week was a star, fair or poor."""
    return "star" if points >= STAR else "fair" if points >= STARTER else "poor"


def _bought(bid: np.ndarray, free: float, gain: float, bend: float) -> np.ndarray:
    return free + gain * (bid / 100) ** bend


def rate(bids: Sequence[float], points: Sequence[float]) -> Row:
    """What a price usually buys: the curve through every buy, and the share of the difference in points it explains."""
    x, y = np.array(bids, float), np.array(points, float)
    found, _ = curve_fit(_bought, x, y, p0=[y.mean(), 1.0, 1.0], bounds=([0, 0, 0.1], [50, 100, 3]), maxfev=20000)
    spread = float(((y - y.mean()) ** 2).sum())
    left = float(((y - _bought(x, *found)) ** 2).sum())
    free, gain, bend = found.tolist()
    return {"free": free, "gain": gain, "bend": bend, "explains": 1 - left / spread if spread else 0.0}


def usually(model: Mapping[str, Any], bid: float) -> float:
    """The points a week a price usually buys."""
    return float(_bought(np.array(bid, float), model["free"], model["gain"], model["bend"]))


def _average(buys: Sequence[Row], key: str) -> float | None:
    return float(np.mean([b[key] for b in buys])) if buys else None


def _group_row(key: str, label: str, buys: Sequence[Row], seasons: Sequence[str]) -> Row:
    """The buys of one colour: how many, what they cost and gave, how many were stars or poor, and the `most` and the
    `least` any of them gave."""
    inside = sorted((b for b in buys if b["group"] == key), key=lambda b: -b["points"])
    return {
        "key": key,
        "label": label,
        "n": len(inside),
        "by_season": {s: sum(b["season"] == s for b in inside) for s in seasons},
        "paid": _average(inside, "bid"),
        "points": _average(inside, "points"),
        **{k: sum(b["gave"] == k for b in inside) for k in ("star", "poor")},
        "most": inside[:EXAMPLES],
        "least": inside[EXAMPLES:][: -EXAMPLES - 1 : -1],
    }


def _cost(buys: Sequence[Row]) -> float | None:
    """The dollars each point a week cost."""
    points = sum(b["points"] for b in buys)
    return sum(b["bid"] for b in buys) / points if points else None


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
                "cost": _cost(mine),
                "counts": {k: sum(b["group"] == k for b in mine) for k in levels},
                "points": sum(b["points"] for b in mine) / drafts,
            }
        )
    return sorted(out, key=lambda r: -r["points"])


def _spans(buys: Sequence[Row], width: int) -> list[Row]:
    """The buys in runs of `width` picks: {from, to, paid, points, cost}, averages of each run."""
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
                    "cost": _cost(inside),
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
        out.append({**kept, "name": name, "points": points, "gave": returned(points), "group": colour})
    return out


def _against(buys: Sequence[Row], model: Row) -> list[Row]:
    """The buys, each with `over`: the points a week he gave beyond what his price usually buys."""
    return [{**b, "over": b["points"] - usually(model, b["bid"])} for b in buys]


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


def _drawn(curve: Row, buys: Sequence[Row]) -> Row:
    """What the card shows of one draft: its prices as it went, and how its picks did in runs and in stages."""
    mine = [b for b in buys if b["season"] == curve["season"]]
    return {**curve, "split": _split(mine, curve["last"]), "runs": _spans(mine, RUN), "stages": _spans(mine, STAGE)}


def board(
    drafts: Sequence[Row],
    weekly: Mapping[str, Mapping[str, float]],
    names: Mapping[str, str],
    colours: Colours,
    levels: Mapping[str, str],
) -> Row | None:
    """The price curves and the groups. `weekly` is each season's {pid: points a week}, `names` the short name of anyone
    still in the league, `levels` the name of each colour."""
    seasons, buys = sorted(weekly), _buys(drafts, weekly, names, colours)
    levels = {**levels, UNKNOWN: "Unknown"}
    curves = [{"season": s, **c} for s in seasons if (c := fit([b for b in buys if b["season"] == s]))]
    if not curves:
        return None
    model = rate([b["bid"] for b in buys], [b["points"] for b in buys])
    buys = _against(buys, model)
    return {
        "curves": [_drawn(c, buys) for c in curves],
        "big": BIG,
        "run": RUN,
        "buys": buys,
        "seasons": seasons,
        "rate": model,
        "groups": [_group_row(*g, buys, seasons) for g in levels.items()],
        "managers": _managers(buys, levels),
        "star": STAR,
        "starter": STARTER,
    }
