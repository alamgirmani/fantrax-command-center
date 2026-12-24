"""How the price falls as an auction goes on, what each buy came back as, and the players it keeps getting wrong.

A draft opens at its dearest and falls away: the best players are named first, while everybody still has money. Each
draft gets its own curve through its own bids,

  price at pick n = 1 + start * exp(-(n / pace) ** shape)

`pace` is how slowly it falls and `shape` how: below 1 it drops at once and then trails off, above 1 it holds and then
drops. On the three drafts so far it follows the bids better than a plain exponential, a power law or a straight line.

Every buy then falls in one group by what it cost and what it returned (`value`: the season's worth in auction dollars,
plus the $1 any pick is worth), and the players bought in every draft show which prices repeat."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np
from scipy.optimize import curve_fit

from kbp.analytics.auction_late import HIT
from kbp.records import Row

DEAR: Final = 75  # above this a buy is high cost
CHEAP: Final = 25  # at or under this a buy is low cost
MIN_PICKS: Final = 20  # bids a curve needs
JUMP: Final = 50  # a price up by this much on the draft before has followed last year's season
SHOWN: Final = 10  # players in each list
EXAMPLES: Final = 3
AT: Final = (1, 15, 30, 45, 60, 90, 120, 150)  # the picks the card gives prices for
GROUPS: Final = (
    ("dear_paid", "High cost, paid off", "returned the price or more"),
    ("dear_part", "High cost, part return", "returned at least half the price"),
    ("dear_poor", "High cost, poor return", "returned less than half the price"),
    ("fair_good", "Fair cost, good return", "returned the price or more"),
    ("fair_poor", "Fair cost, poor return", "returned less than the price"),
    ("low_epic", "Low cost, epic bargain", f"worth ${HIT} or more"),
    ("low_win", "Low cost, small win", "a starter who returned the price"),
    ("low_none", "Low cost, no return", "returned less than the price, or never a starter"),
)


def _fall(n: np.ndarray, start: float, pace: float, shape: float) -> np.ndarray:
    return 1 + start * np.exp(-((n / pace) ** shape))


def fit(picks: Sequence[Row]) -> Row | None:
    """One draft's curve: its three numbers, how closely the bids follow it, and the picks where the price has fallen
    to a half and a tenth of the opening one. None with too few bids or no fall to fit."""
    if len(picks) < MIN_PICKS:
        return None
    n = np.array([d["pick"] for d in picks], float)
    bid = np.array([d["bid"] for d in picks], float)
    try:
        found, _ = curve_fit(_fall, n, bid, p0=[bid.max(), n.max() / 5, 1.0],
                             bounds=([1, 0.5, 0.2], [5000, 500, 4]), maxfev=20000)  # fmt: skip
    except RuntimeError:
        return None
    start, pace, shape = found.tolist()
    off = bid - _fall(n, *found)
    opening = float(_fall(np.array(1.0), *found))
    when = lambda price: pace * max(np.log(start / max(price - 1, 1e-9)), 0.0) ** (1 / shape)  # noqa: E731
    return {
        "start": start, "pace": pace, "shape": shape, "last": int(n.max()), "opening": opening,
        "follows": 1 - float((off**2).sum() / ((bid - bid.mean()) ** 2).sum()), "miss": float(np.median(np.abs(off))),
        "half": round(when(opening / 2)), "tenth": round(when(opening / 10)),
    }  # fmt: skip


def price_at(curve: Mapping[str, Any], picks: Sequence[int]) -> list[float]:
    """The curve's price at each of `picks`."""
    return _fall(np.array(picks, float), curve["start"], curve["pace"], curve["shape"]).tolist()


def usual(curves: Sequence[Row], total: int) -> list[int]:
    """The price the past drafts' curves give on average at each pick of an auction of `total` players."""
    every = [price_at(c, range(1, total + 1)) for c in curves]
    return [round(v) for v in np.mean(every, axis=0).tolist()] if every else []


def earned(bid: float, value: float) -> bool:
    """Whether a buy returned its price: a $1 player who never played did not, though any pick is worth $1."""
    return value > 1 and value >= bid


def group(bid: float, value: float) -> str:
    """The key in GROUPS of a buy that cost `bid` and came back as `value`."""
    if bid > DEAR:
        return "dear_paid" if value >= bid else "dear_part" if value >= bid / 2 else "dear_poor"
    if bid > CHEAP:
        return "fair_good" if value >= bid else "fair_poor"
    if value - 1 >= HIT:
        return "low_epic"
    return "low_win" if earned(bid, value) else "low_none"


def _average(buys: Sequence[Row], key: str) -> float | None:
    return float(np.mean([b[key] for b in buys])) if buys else None


def _group_row(key: str, label: str, means: str, buys: Sequence[Row], seasons: Sequence[str]) -> Row:
    inside = [b for b in buys if b["group"] == key]
    sign = -1 if key.endswith(("poor", "none")) else 1  # examples: the biggest losses of a losing group
    return {
        "key": key, "label": label, "means": means, "n": len(inside),
        "by_season": {s: sum(b["season"] == s for b in inside) for s in seasons},
        "paid": _average(inside, "bid"), "value": _average(inside, "value"),
        "examples": sorted(inside, key=lambda b: sign * (b["bid"] - b["value"]))[:EXAMPLES],
    }  # fmt: skip


def _managers(buys: Sequence[Row]) -> list[Row]:
    """How many of each manager's buys fell in each group, best return per dollar first."""
    out = []
    for m in sorted({b["manager"] for b in buys}):
        mine = [b for b in buys if b["manager"] == m]
        out.append({
            "manager": m, "buys": len(mine), "counts": {k: sum(b["group"] == k for b in mine) for k, *_ in GROUPS},
            "per_dollar": sum(b["value"] for b in mine) / sum(b["bid"] for b in mine),
        })  # fmt: skip
    return sorted(out, key=lambda r: -r["per_dollar"])


def _repeats(buys: Sequence[Row], seasons: Sequence[str]) -> list[Row]:
    """Every player bought in all the drafts, with what he cost and returned each time, dearest first."""
    out = []
    for pid in sorted({b["pid"] for b in buys}):
        times = [b for b in buys if b["pid"] == pid]
        if len(times) == len(seasons):
            paid, value = sum(b["bid"] for b in times), sum(b["value"] for b in times)
            out.append({"pid": pid, "name": times[-1]["name"], "pos": times[-1]["pos"], "times": times, "paid": paid,
                        "value": value, "per_dollar": value / paid})  # fmt: skip
    return sorted(out, key=lambda r: -r["paid"])


def _safe(r: Row) -> bool:
    """Dear on average, and gave back half his price or more every year."""
    return r["paid"] > DEAR * len(r["times"]) and all(t["value"] >= t["bid"] / 2 for t in r["times"])


def _over(r: Row) -> bool:
    """Never earned his price, and gave back half of it or less in all."""
    missed = not any(earned(t["bid"], t["value"]) for t in r["times"])
    return missed and r["paid"] > CHEAP * len(r["times"]) and r["value"] <= r["paid"] / 2


def _under(r: Row) -> bool:
    return all(earned(t["bid"], t["value"]) for t in r["times"])


def _patterns(repeats: Sequence[Row]) -> dict[str, list[Row]]:
    """The players whose price has been wrong, or right, the same way in every draft."""
    return {
        "over": [r for r in repeats if _over(r)][:SHOWN],
        "safe": sorted(filter(_safe, repeats), key=lambda r: -r["per_dollar"])[:SHOWN],
        "under": sorted(filter(_under, repeats), key=lambda r: r["paid"] - r["value"])[:SHOWN],
    }


def _outcome(buys: Sequence[Row]) -> Row:
    paid = sum(b["bid"] for b in buys)
    return {
        "n": len(buys), "paid": paid / len(buys) if buys else None,
        "per_dollar": sum(b["value"] for b in buys) / paid if paid else None,
        "paid_off": sum(earned(b["bid"], b["value"]) for b in buys),
    }  # fmt: skip


def _again(buys: Sequence[Row], seasons: Sequence[str]) -> list[Row]:
    """Every buy of a player who was also bought in the draft before, with what he cost and returned then."""
    by = {(b["season"], b["pid"]): b for b in buys}
    before = dict(zip(seasons[1:], seasons, strict=False))
    return [
        {**b, "last_bid": last["bid"], "last_value": last["value"]}
        for b in buys
        if (last := by.get((before.get(b["season"], ""), b["pid"])))
    ]


def _rose(b: Row) -> bool:
    """His price went up by JUMP or more after a season that earned the last one."""
    return b["bid"] - b["last_bid"] >= JUMP and earned(b["last_bid"], b["last_value"])


def _due(buys: Sequence[Row], season: str, rows: Sequence[Row]) -> list[Row]:
    """This season's earners the room is expected to pay JUMP or more extra for at the next auction."""
    now = {b["pid"]: b for b in buys if b["season"] == season}
    due = [{**r, "bid": now[r["pid"]]["bid"], "value": now[r["pid"]]["value"]} for r in rows if r["pid"] in now]
    due = [r for r in due if _rose({"bid": r["exp_price"], "last_bid": r["bid"], "last_value": r["value"]})]
    return sorted(due, key=lambda r: r["bid"] - r["exp_price"])[:SHOWN]


def _jumps(buys: Sequence[Row], seasons: Sequence[str], rows: Sequence[Row]) -> Row:
    """Buys that paid for last year's season, against the other dear players bought two drafts running."""
    again = _again(buys, seasons)
    rose = [b for b in again if _rose(b)]
    beat = [b for b in again if earned(b["last_bid"], b["last_value"])]
    missed = [b for b in again if not earned(b["last_bid"], b["last_value"])]
    return {
        "beat": _outcome(beat), "missed": _outcome(missed), "rose": _outcome(rose), "other": _outcome([b for b in again if b["bid"] > DEAR and not _rose(b)]),
        "worst": sorted(rose, key=lambda b: b["value"] - b["bid"])[:SHOWN], "due": _due(buys, seasons[-1], rows),
    }  # fmt: skip


def _buys(drafts: Sequence[Row], worths: Mapping[str, Mapping[str, float]], names: Mapping[str, str]) -> list[Row]:
    out = []
    for d in (d for d in drafts if d["season"] in worths):
        value = worths[d["season"]].get(d["pid"], 0.0) + 1
        kept = {k: d[k] for k in ("season", "pick", "pid", "pos", "manager", "bid")}
        out.append({**kept, "name": names.get(d["pid"], d["name"]), "value": value, "group": group(d["bid"], value)})
    return out


def board(drafts: Sequence[Row], worths: Mapping[str, Mapping[str, float]], names: Mapping[str, str], rows: Sequence[Row]) -> Row | None:  # fmt: skip
    """The price curves, the groups and the patterns. `worths` is each season's {pid: worth in dollars}, `names` the
    short name of anyone still in the league, `rows` next season's priced players."""
    seasons, buys = sorted(worths), _buys(drafts, worths, names)
    curves = [{"season": s, **c} for s in seasons if (c := fit([b for b in buys if b["season"] == s]))]
    if not curves:
        return None
    repeats = _repeats(buys, seasons)
    return {
        "curves": [{**c, "at": [p if n <= c["last"] else None for n, p in zip(AT, price_at(c, AT), strict=True)]} for c in curves],
        "at": AT, "buys": buys, "seasons": seasons, "groups": [_group_row(*g, buys, seasons) for g in GROUPS], "managers": _managers(buys),
        "patterns": _patterns(repeats), "repeats": len(repeats), "jumps": _jumps(buys, seasons, rows),
        "dear": DEAR, "cheap": CHEAP, "jump": JUMP,
    }  # fmt: skip
