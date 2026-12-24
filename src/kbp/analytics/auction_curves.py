"""How the price falls as an auction goes on, how many points each buy gave for its money, and the players it keeps
getting wrong. Money is what a buy cost; what it gave is points a week: his season's points over the gameweeks played,
so a season still going compares with a finished one.

A draft opens at its dearest and falls away: the best players are named first, while everybody still has money. Each
draft gets its own curve through its own bids,

  price at pick n = 1 + start * exp(-(n / pace) ** shape)

`pace` is how slowly it falls and `shape` how: below 1 it drops at once and then trails off, above 1 it holds and then
drops. Where the dearest players were not named first the price rises before it falls, and the curve is
1 + start * (n / OPENING) ** rise * exp(-n / pace) if that tells bids it has not seen better. The years differ in the
order players were named, not in what the room pays: lined up from the dearest down, every draft falls along the same
curve (kbp.analytics.auction_going).

Every buy falls in one group by what it cost and the points it gave: STAR a week (eleven of those make a 100-point
week), STARTER a week (about the best player left free once every team's starting places are filled), or less. What a
price usually buys is one curve through every buy, points a week = free + gain * (price / 100) ** bend; a player who
beats it gave more than his price usually does."""

from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any, Final

import numpy as np
from scipy.optimize import curve_fit

from kbp.analytics.auction_late import STAR
from kbp.records import Row

STARTER: Final = 6  # points a week; under this a free player does as well
DEAR: Final = 75  # above this a buy is high cost
CHEAP: Final = 25  # at or under this a buy is low cost
MIN_PICKS: Final = 20  # bids a curve needs
OPENING: Final = 10  # the pick a rise is measured from
FOLDS: Final = 10
JUMP: Final = 50  # a price up by this much on the draft before has followed last year's season
SHORT: Final = 1.0  # points a week under what his price usually buys, on average, that make a player overpaid for
SHOWN: Final = 10  # players in each list
EXAMPLES: Final = 3
RUN: Final = 15  # picks averaged together where the points are drawn by pick
STAGE: Final = 30  # picks in each stage of the table
AT: Final = (1, 15, 30, 45, 60, 90, 120, 150)  # the picks the card gives prices for
GROUPS: Final = (
    ("dear_star", "High cost, great return"),
    ("dear_fair", "High cost, steady return"),
    ("dear_poor", "High cost, poor return"),
    ("mid_star", "Fair cost, great return"),
    ("mid_fair", "Fair cost, steady return"),
    ("mid_poor", "Fair cost, poor return"),
    ("low_star", "Low cost, epic bargain"),
    ("low_fair", "Low cost, good find"),
    ("low_poor", "Low cost, no return"),
)


def _fall(n: np.ndarray, start: float, pace: float, shape: float, rise: float = 0.0) -> np.ndarray:
    return 1 + start * (n / OPENING) ** rise * np.exp(-((n / pace) ** shape))


def _rise(n: np.ndarray, start: float, pace: float, rise: float) -> np.ndarray:
    return _fall(n, start, pace, 1.0, rise)


def _solve(n: np.ndarray, bid: np.ndarray, rises: bool) -> list[float]:
    """[start, pace, shape, rise] of one of the two shapes through the bids."""
    start, long = [bid.max(), n.max() / 5], 20000
    if rises:
        a, pace, rise = curve_fit(_rise, n, bid, p0=[*start, 0.3], bounds=([1, 0.5, -0.5], [9000, 500, 4]), maxfev=long)[0]  # fmt: skip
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
    when = lambda price: top + 1 + int((line[top:] <= price).argmax())  # noqa: E731
    return {
        **dict(zip(("start", "pace", "shape", "rise"), found, strict=True)), "last": int(n.max()),
        "follows": 1 - float((off**2).sum() / ((bid - bid.mean()) ** 2).sum()), "miss": float(np.median(np.abs(off))),
        "peak": float(line[top]), "peak_at": top + 1, "half": when(line[top] / 2), "tenth": when(line[top] / 10),
    }  # fmt: skip


def price_at(curve: Mapping[str, Any], picks: Sequence[int]) -> list[float]:
    """The curve's price at each of `picks`."""
    return _fall(np.array(picks, float), *(curve[k] for k in ("start", "pace", "shape", "rise"))).tolist()


def usual(curves: Sequence[Row], total: int) -> list[int]:
    """The price the past drafts' curves give on average at each pick of an auction of `total` players."""
    every = [price_at(c, range(1, total + 1)) for c in curves]
    return [round(v) for v in np.mean(every, axis=0).tolist()] if every else []


def group(bid: float, points: float) -> str:
    """The key in GROUPS of a buy that cost `bid` and gave `points` a week."""
    cost = "dear" if bid > DEAR else "mid" if bid > CHEAP else "low"
    gave = "star" if points >= STAR else "fair" if points >= STARTER else "poor"
    return f"{cost}_{gave}"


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
    inside = [b for b in buys if b["group"] == key]
    sign = 1 if key.endswith("poor") else -1  # examples: the furthest under what the price buys, else the furthest over
    return {
        "key": key, "label": label, "n": len(inside),
        "by_season": {s: sum(b["season"] == s for b in inside) for s in seasons},
        "paid": _average(inside, "bid"), "points": _average(inside, "points"),
        "examples": sorted(inside, key=lambda b: sign * b["over"])[:EXAMPLES],
    }  # fmt: skip


def _cost(buys: Sequence[Row]) -> float | None:
    """The dollars each point a week cost."""
    points = sum(b["points"] for b in buys)
    return sum(b["bid"] for b in buys) / points if points else None


def _managers(buys: Sequence[Row]) -> list[Row]:
    """How many of each manager's buys fell in each group, and the points a week a whole squad gave in an average
    draft, most first."""
    out = []
    for m in sorted({b["manager"] for b in buys}):
        mine = [b for b in buys if b["manager"] == m]
        drafts = len({b["season"] for b in mine})
        out.append({
            "manager": m, "buys": len(mine), "drafts": drafts, "cost": _cost(mine),
            "counts": {k: sum(b["group"] == k for b in mine) for k, _ in GROUPS},
            "points": sum(b["points"] for b in mine) / drafts,
        })  # fmt: skip
    return sorted(out, key=lambda r: -r["points"])


def _spans(buys: Sequence[Row], width: int) -> list[Row]:
    """The buys in runs of `width` picks: {from, to, paid, points, cost}, averages of each run."""
    out = []
    for first in range(1, max(b["pick"] for b in buys) + 1, width):
        inside = [b for b in buys if first <= b["pick"] < first + width]
        if inside:
            out.append({"from": first, "to": first + width - 1, "paid": _average(inside, "bid"),
                        "points": _average(inside, "points"), "cost": _cost(inside)})  # fmt: skip
    return out


def _repeats(buys: Sequence[Row], seasons: Sequence[str]) -> list[Row]:
    """Every player bought in all the drafts, with what he cost and gave each time."""
    out = []
    for pid in sorted({b["pid"] for b in buys}):
        times = [b for b in buys if b["pid"] == pid]
        if len(times) == len(seasons):
            out.append({"pid": pid, "name": times[-1]["name"], "pos": times[-1]["pos"], "times": times,
                        "paid": _average(times, "bid"), "points": _average(times, "points"),
                        "over": _average(times, "over")})  # fmt: skip
    return out


def _safe(r: Row) -> bool:
    """Dear on average, and gave a starter's points or more every year."""
    return r["paid"] > DEAR and all(t["points"] >= STARTER for t in r["times"])


def _overpaid(r: Row) -> bool:
    """Under what his price usually buys in most drafts, and by SHORT points a week or more on average."""
    under = sum(t["over"] < 0 for t in r["times"])
    return r["paid"] > CHEAP and r["over"] <= -SHORT and under > len(r["times"]) / 2


def _beats(r: Row) -> bool:
    return all(t["over"] >= 0 for t in r["times"])


def _patterns(repeats: Sequence[Row]) -> dict[str, list[Row]]:
    """The players whose price has been wrong, or right, the same way draft after draft."""
    return {
        "overpaid": sorted(filter(_overpaid, repeats), key=lambda r: r["over"])[:SHOWN],
        "safe": sorted(filter(_safe, repeats), key=lambda r: -r["points"])[:SHOWN],
        "beats": sorted(filter(_beats, repeats), key=lambda r: -r["over"])[:SHOWN],
    }


def _change(buys: Sequence[Row]) -> Row:
    """What a set of players bought two drafts running cost and gave, the year before and then."""
    return {
        "n": len(buys), **{k: _average(buys, k) for k in ("last_bid", "bid", "last_points", "points")},
        "beat": sum(b["over"] >= 0 for b in buys), "better": sum(b["points"] > b["last_points"] for b in buys),
    }  # fmt: skip


def _again(buys: Sequence[Row], seasons: Sequence[str]) -> list[Row]:
    """Every buy of a player who was also bought in the draft before, with what he cost and gave then."""
    by = {(b["season"], b["pid"]): b for b in buys}
    before = {later: earlier for earlier, later in pairwise(seasons)}
    return [
        {**b, "last_bid": last["bid"], "last_points": last["points"], "last_over": last["over"]}
        for b in buys
        if (last := by.get((before.get(b["season"], ""), b["pid"])))
    ]


def _rose(b: Row) -> bool:
    """His price went up by JUMP or more after a season that beat the last one."""
    return b["bid"] - b["last_bid"] >= JUMP and b["last_over"] >= 0


def _due(buys: Sequence[Row], season: str, rows: Sequence[Row], model: Row) -> list[Row]:
    """This season's bargains the room is expected to pay JUMP or more extra for at the next auction."""
    now = {b["pid"]: b for b in buys if b["season"] == season}
    due = [{**r, "last_bid": b["bid"], "last_points": b["points"], "last_over": b["over"], "bid": r["exp_price"],
            "usual": usually(model, r["exp_price"])} for r in rows if (b := now.get(r["pid"]))]  # fmt: skip
    return sorted(filter(_rose, due), key=lambda r: r["last_bid"] - r["bid"])[:SHOWN]


def _jumps(buys: Sequence[Row], seasons: Sequence[str], rows: Sequence[Row], model: Row) -> Row:
    """Buys that paid for last year's season, against the other dear players bought two drafts running."""
    again = _again(buys, seasons)
    rose = [b for b in again if _rose(b)]
    return {
        "rose": _change(rose), "other": _change([b for b in again if b["bid"] > DEAR and not _rose(b)]),
        "after_beat": _change([b for b in again if b["last_over"] >= 0]),
        "after_miss": _change([b for b in again if b["last_over"] < 0]),
        "worst": sorted(rose, key=lambda b: b["points"] - b["last_points"])[:SHOWN],
        "due": _due(buys, seasons[-1], rows, model),
    }  # fmt: skip


def _buys(drafts: Sequence[Row], weekly: Mapping[str, Mapping[str, float]], names: Mapping[str, str]) -> list[Row]:
    """Every buy with its points a week and its group."""
    out = []
    for d in (d for d in drafts if d["season"] in weekly):
        points = weekly[d["season"]].get(d["pid"], 0.0)
        kept = {k: d[k] for k in ("season", "pick", "pid", "pos", "manager", "bid")}
        out.append({**kept, "name": names.get(d["pid"], d["name"]), "points": points, "group": group(d["bid"], points)})
    return out


def _against(buys: Sequence[Row], model: Row) -> list[Row]:
    """The buys, each with `over`: the points a week he gave beyond what his price usually buys."""
    return [{**b, "over": b["points"] - usually(model, b["bid"])} for b in buys]


def _drawn(curve: Row, buys: Sequence[Row]) -> Row:
    """One draft's curve with its price at each pick of AT, and its own buys averaged in runs and stages."""
    mine = [b for b in buys if b["season"] == curve["season"]]
    at = [price if n <= curve["last"] else None for n, price in zip(AT, price_at(curve, AT), strict=True)]
    return {**curve, "at": at, "runs": _spans(mine, RUN), "stages": _spans(mine, STAGE)}


def board(drafts: Sequence[Row], weekly: Mapping[str, Mapping[str, float]], names: Mapping[str, str], rows: Sequence[Row]) -> Row | None:  # fmt: skip
    """The price curves, the groups and the patterns. `weekly` is each season's {pid: points a week}, `names` the
    short name of anyone still in the league, `rows` next season's priced players."""
    seasons, buys = sorted(weekly), _buys(drafts, weekly, names)
    curves = [{"season": s, **c} for s in seasons if (c := fit([b for b in buys if b["season"] == s]))]
    if not curves:
        return None
    model = rate([b["bid"] for b in buys], [b["points"] for b in buys])
    buys = _against(buys, model)
    repeats = _repeats(buys, seasons)
    return {
        "curves": [_drawn(c, buys) for c in curves],
        "at": AT, "run": RUN, "buys": buys, "seasons": seasons, "rate": model,
        "groups": [_group_row(*g, buys, seasons) for g in GROUPS], "managers": _managers(buys),
        "patterns": _patterns(repeats), "repeats": len(repeats), "jumps": _jumps(buys, seasons, rows, model),
        "dear": DEAR, "cheap": CHEAP, "jump": JUMP, "star": STAR, "starter": STARTER, "short": SHORT,
    }  # fmt: skip
