"""What a player is worth at the auction once the projection's own misses are counted.

A projection is a guess: over the past drafts, players it put far above a position's replacement came back part of the
way, about half its starters finished below replacement, and some it wrote off made it. So a player's fair price is his
average worth over the seasons he could have, not the worth of the one projected:

  margin   = projected points above his position's replacement
  finish   = shift + slope * margin, give or take `spread` (one line fitted on every past draft's projections)
  worth    = the average of max(finish, 0): a player who fails is dropped, so he costs his price and no more

The league's auction money is then shared out by that average over the players a draft buys, which keeps the prices in
the dollars the room really has. Each case is one player before one season: {margin, finish, worth, weekly, bid}, `weekly` his points a week."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.records import Row

FLOOR: Final = -100.0  # projected margins below this are left out: nobody bids on them, and most never play
MIN_CASES: Final = 30  # players a fit needs


def fit(cases: Sequence[Row]) -> Row | None:
    """{slope, shift, spread, players} from past projections and finishes, or None with too few of them."""
    near = [c for c in cases if c["margin"] > FLOOR]
    if len(near) < MIN_CASES:
        return None
    x, y = (np.array([c[k] for c in near], float) for k in ("margin", "finish"))
    line = stats.linregress(x, y)
    spread = float(np.std(y - line.intercept - line.slope * x, ddof=2))
    return {"slope": float(line.slope), "shift": float(line.intercept), "spread": spread, "players": len(near)}


def _z(margins: np.ndarray, model: Row) -> np.ndarray:
    return (model["shift"] + model["slope"] * margins) / max(model["spread"], 1e-9)


def odds(margin: float, model: Row) -> float:
    """The chance a player finishes above his position's replacement."""
    return float(stats.norm.cdf(_z(np.array(margin), model)))


def upside(margins: Sequence[float], model: Row) -> np.ndarray:
    """The average points above replacement over the seasons each player could have, a failed one counting nothing."""
    z = _z(np.array(margins, float), model)
    return model["spread"] * (stats.norm.pdf(z) + z * stats.norm.cdf(z))


def prices(margins: Mapping[str, float], model: Row, money: float, picks: int) -> dict[str, float]:
    """{pid: fair price}: `money` shared among the `picks` players worth the most, on the average of what each could
    turn out to be; anyone below them is priced on the same scale."""
    near = {pid: m for pid, m in margins.items() if m > FLOOR}
    average = upside(list(near.values()), model)
    total = float(np.sort(average)[::-1][:picks].sum())
    return {pid: float(v) / total * money for pid, v in zip(near, average, strict=True)} if total else {}


def _side(picks: Sequence[Row]) -> Row:
    average = lambda key: float(np.mean([c[key] for c in picks])) if picks else None  # noqa: E731
    return {"n": len(picks), "paid": average("bid"), "points": average("weekly")}


def _split(draft: Row, model: Row) -> Row:
    """A draft's buys at or under their fair price, and over it."""
    fair = prices({c["pid"]: c["margin"] for c in draft["cases"]}, model, draft["money"], draft["picks"])
    bought = [(c, fair.get(c["pid"], 0.0) >= c["bid"]) for c in draft["cases"] if c["bid"]]
    return {"under": _side([c for c, ok in bought if ok]), "over": _side([c for c, ok in bought if not ok])}


def tested(drafts: Mapping[str, Row]) -> list[Row]:
    """Each draft {cases, money, picks} priced with a line fitted on the other drafts only: what the players bought at
    or under their fair price cost and gave in points a week, and the ones bought over it."""
    out = []
    for season, d in drafts.items():
        model = fit([c for s, o in drafts.items() if s != season for c in o["cases"]])
        if model:
            out.append({"season": season, **_split(d, model)})
    return out
