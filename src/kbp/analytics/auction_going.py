"""What a player goes for, built down from the top of the room: the going price and the fair price of one curve.

Line the players of a draft up from the dearest down and the price falls along the same curve every year:

  price of the k-th dearest = 1 + start * exp(-(k / pace) ** shape)

So the stars' going price is the top of that ladder and everybody else takes the rung he belongs on. A player's `fair`
price is the rung of his place in our projection; his going price starts from the rung of the place the room gives him
(mostly what it could see: last season, last price) and then moves with the auction (`price`):

- the later he is named, the less he goes for: purses and places have run down;
- the more better players of his kind are still to come, the more he goes for: he is named early for his place. There
  is no premium on the last good one. Midfielders and forwards are one kind, because a player's label moves between
  the two from season to season.

Both effects are fitted on every past sale. What the room has left to spend, the clubs managers lean towards and a
past owner at the table were tested as well and told nothing more about the price once these two were counted; they
limit what can be paid and say who wins (kbp.analytics.auction_room)."""

from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics.auction_curves import fit, price_at
from kbp.records import Row

RIDGE: Final = 3.0  # how hard the fit holds each effect towards nothing
WEIGHT: Final = 200.0  # a sale counts by the rung he stood on, up to this many dollars
REACH: Final = 75  # the moment takes a price no further over its rung than this % of the overs of his tier went
WHEN: Final = (
    0,
    1 / 6,
    1 / 2,
    5 / 6,
    1.01,
)  # the parts of an auction: the opening, the first half, the second, the end
EVEN: Final = 0.5  # two sides count alike until past drafts tell them apart
NEAR: Final = 15  # the past sales nearest in rung whose surprises a player shares
STAR: Final = 150  # a sale at or over this takes a star of his position off the board
SHOWN: Final = 40  # rungs at or over this are shown in the tables: below it everybody is cheap
STAGES: Final = (0, 1 / 12, 1 / 6, 1 / 4, 1 / 3, 1 / 2, 1.01)
GONE: Final = (0, 2, 5, 8, 1000)  # stars of a position already sold, grouped from each of these up


def ladder(bids: Sequence[float]) -> Row | None:
    """The curve of one draft's prices from the dearest down, or None with too few."""
    return fit([{"pick": k, "bid": b} for k, b in enumerate(sorted(bids, reverse=True), 1)], may_rise=False)


def places(score: Mapping[str, float]) -> dict[str, int]:
    """Each player's place, the highest score first."""
    return {p: k for k, p in enumerate(sorted(score, key=lambda p: (-score[p], p)), 1)}


def rungs(place: Mapping[str, int], curve: Row) -> dict[str, float]:
    """The price on the ladder at each player's place."""
    return dict(zip(place, price_at(curve, list(place.values())), strict=True))


def blended(value: Mapping[str, float], market: Mapping[str, float], weight: float) -> dict[str, int]:
    """The place of each player when his place by `market` counts for `weight` and his place by `value` for the rest.
    Level players share a place, so everybody never bid on stands together."""
    ours, theirs = (stats.rankdata([-score[p] for p in value]) for score in (value, market))
    return places(dict(zip(value, -(weight * np.log(theirs) + (1 - weight) * np.log(ours)), strict=True)))


def best_weight(cases: Sequence[tuple[Mapping[str, float], Mapping[str, float], Mapping[str, float]]]) -> float:
    """How much the room's side should count in `blended`, from past drafts of (value, market, what came true): the weight
    whose places agree best with the outcome. EVEN with nothing to learn from."""
    if not cases:
        return EVEN

    def agrees(weight: float, value: Mapping[str, float], market: Mapping[str, float], came: Mapping[str, float]) -> float:  # fmt: skip
        place = blended(value, market, weight)
        return float(stats.spearmanr([-place[p] for p in came], list(came.values())).statistic)

    return max(np.linspace(0, 1, 21).tolist(), key=lambda w: float(np.mean([agrees(w, *c) for c in cases])))


def above(rows: Iterable[tuple[str, str, float]]) -> dict[str, int]:
    """How many of the players (pid, position, rung) are of each one's kind and on his rung or a higher one."""
    everybody = list(rows)
    kinds = {k: np.sort([r for _, p, r in everybody if kind(p) == k]) for k in {kind(p) for _, p, _ in everybody}}
    return {pid: int(len(v := kinds[kind(p)]) - np.searchsorted(v, r)) - 1 for pid, p, r in everybody}


def kind(pos: str) -> str:
    """The players who stand in for each other: keepers, defenders, and everybody further forward."""
    return pos if pos in ("G", "D") else "A"


def better(left: Iterable[tuple[str, float]], pos: str, rung: float) -> int:
    """How many of the players `left`, as (position, rung), are of the same kind and on his rung or a higher one."""
    return sum(r >= rung and kind(p) == kind(pos) for p, r in left)


def moments(picks: Sequence[Row], place: Mapping[str, int], rung: Mapping[str, float], pos: Mapping[str, str]) -> list[Row]:  # fmt: skip
    """Every sale of a past draft as it stood when he was named: how far in (`stage`, 0 to 1), how many `better`
    players of his kind were still to come and how many of its stars had `gone`, his place and rung, and the price."""
    at = {**pos, **{d["pid"]: d["pos"] for d in picks}}
    left, out, gone = dict(rung), [], dict.fromkeys("GDMF", 0)
    over = above((p, at[p], r) for p, r in rung.items())
    for n, d in enumerate(sorted(picks, key=lambda d: d["pick"]), 1):
        own = left.pop(d["pid"], None)
        if own is not None:
            ahead = better(((at[p], r) for p, r in left.items()), d["pos"], own)
            out.append({"pid": d["pid"], "pos": d["pos"], "stage": n / len(picks), "better": ahead, "above": over[d["pid"]], "gone": gone[d["pos"]],
                        "place": place[d["pid"]], "rung": own, "bid": d["bid"]})  # fmt: skip
        gone[d["pos"]] += d["bid"] >= STAR
    return out


def tiers(prices: Sequence[float]) -> list[float]:
    """The prices that split past sales into four groups of about the same size, the cheapest up to the first."""
    return sorted(set(np.percentile(prices, [25, 50, 75]).round().tolist())) if len(prices) else []


def tier(value: float, splits: Sequence[float]) -> int:
    """Which group of `tiers` a price falls in: 0 for the cheapest."""
    return sum(value > t for t in splits)


def _shares_of(past: Sequence[tuple[int, float]], k: int, shares: Sequence[float]) -> list[float]:
    """The dollars over that each of the `shares` of tier `k` stayed within, of all tiers when it has none."""
    group = [o for t, o in past if t == k] or [o for _, o in past] or [0.0]
    return [float(v) for v in np.percentile(group, shares).round()]


def overs(sales: Sequence[tuple[float, float]], shares: Sequence[float]) -> Row:
    """{tiers, over}: for each group of `tiers`, how many dollars over what they should have cost players went, from past
    (should, paid): of those who went over at all, the dollars that each of the `shares` (in %) stayed within. A cheap
    player can go for five times his price and a star never does, so it is dollars by tier and not a multiple. A tier
    without sales takes them all."""
    splits = tiers([paid for _, paid in sales])
    past = [(tier(should, splits), paid - should) for should, paid in sales if paid > should]
    return {"tiers": splits, "over": [_shares_of(past, k, shares) for k in range(len(splits) + 1)]}


def _effects(stage: float, ahead: float) -> np.ndarray:
    return np.array([1.0, stage, np.log1p(ahead)])


def _still(sales: Sequence[Row]) -> list[float]:
    """The share of a player's betters still to come when he is named: all of them before the first sale, then for each of
    the WHEN parts of an auction."""
    share = lambda a, b: [s["better"] / s["above"] for s in sales if a <= s["stage"] < b and s["above"]]  # noqa: E731
    return [1.0, *(float(np.mean(share(a, b) or [0.0])) for a, b in pairwise(WHEN))]


def latest(named_at: Sequence[Sequence[float]], rung: float) -> float:
    """The furthest into an auction anybody as dear as this has been named, from past (rung, stage), the dearest first:
    past that his price is anybody's guess. The dearest of them stands for one dearer than all."""
    return max([stage for r, stage in named_at if r >= rung] or [stage for _, stage in named_at[:1]], default=1.0)


def learn(sales: Sequence[Row]) -> Row:
    """What the moment does to the price, from past sales: a weighted ridge line on the log of price over rung, with
    what it left over (`noise`: the rung and the miss of each), the `top` price anybody has paid and how many dollars over
    his rung a player of each tier can be taken (`caps`)."""
    x = np.array([_effects(s["stage"], s["better"]) for s in sales])
    y = np.log([s["bid"] / s["rung"] for s in sales])
    w = np.minimum([s["rung"] for s in sales], WEIGHT)
    spread = np.append(1.0, x[:, 1:].std(axis=0) + 1e-9)
    hold = np.diag([0.0, *[RIDGE * float(np.sqrt(w).mean()) ** 2] * (x.shape[1] - 1)])
    middle = np.append(0.0, x[:, 1:].mean(axis=0))
    z = (x - middle) / spread
    beta = np.linalg.solve(z.T @ (z * w[:, None]) + hold, z.T @ (y * w)) / spread
    beta[0] -= float(beta[1:] @ middle[1:])
    off = y - x @ beta
    reach = overs([(s["rung"], s["bid"]) for s in sales], [REACH])
    noise = [[s["rung"], float(e)] for s, e in zip(sales, off, strict=True)]
    return {"beta": beta.tolist(), "noise": noise, "sales": len(sales), "top": max(s["bid"] for s in sales),
            "still": _still(sales), "named_at": sorted(([s["rung"], s["stage"]] for s in sales), reverse=True),
            "tiers": reach["tiers"], "caps": [c for (c,) in reach["over"]]}  # fmt: skip


def price(model: Row, rung: float, stage: float, ahead: float) -> float:
    """The going price of a player on `rung` named at `stage` of the auction with `ahead` better ones still to come."""
    moved = rung * float(np.exp(_effects(min(stage, latest(model["named_at"], rung)), ahead) @ np.array(model["beta"])))
    return max(1.0, min(moved, rung + model["caps"][tier(rung, model["tiers"])]))


def middles() -> list[float]:
    """The start of an auction and the middle of each of its WHEN parts: where `_still` holds."""
    return [0.0, *((a + b) / 2 for a, b in pairwise(WHEN))]


def named(model: Row, rung: float, over: int, stage: float) -> float:
    """What a player on `rung` should go for if he is named at `stage` of an auction that has run as past ones did, with
    `over` better players of his kind in it at the start."""
    return price(model, rung, stage, over * float(np.interp(stage, middles(), model["still"])))


def surprise(rng: np.random.Generator, model: Row, rung: float) -> float:
    """What one sale might come to over the going price: a past miss of a player on about the same rung."""
    steps, misses = np.array(model["noise"]).T
    near = np.argsort(np.abs(np.log(steps / rung)), kind="stable")[:NEAR]
    return float(np.exp(misses[int(rng.choice(near))]))


def _said(model: Row, sales: Sequence[Row]) -> np.ndarray:
    return np.array([price(model, s["rung"], s["stage"], s["better"]) for s in sales])


def _groups(sales: Sequence[Row], key: str, edges: Sequence[float], model: Row) -> list[Row]:
    """The sales whose `key` falls from each edge up to the next, what they cost and what the model says."""
    out = []
    for a, b in pairwise(edges):
        g = [s for s in sales if a <= s[key] < b]
        if g:
            out.append({"from": a, "to": b, "n": len(g), "rung": float(np.mean([s["rung"] for s in g])),
                        "said": float(_said(model, g).mean()), "paid": float(np.mean([s["bid"] for s in g]))})  # fmt: skip
    return out


def timing(sales: Sequence[Row], model: Row) -> dict[str, list[Row]]:
    """What the moment did to the players on a rung of SHOWN or more: by how far in they were named, and, for
    midfielders and forwards, by how many stars of their position had gone. Each group's average rung, the price the
    model says and the price paid."""
    dear = [s for s in sales if s["rung"] >= SHOWN]
    line = [s for s in dear if s["pos"] in ("M", "F")]
    return {"stages": _groups(dear, "stage", STAGES, model), "gone": _groups(line, "gone", GONE, model)}


def _record(season: str, mine: Sequence[Row], model: Row, before: Mapping[str, float]) -> Row:
    paid, said = np.array([s["bid"] for s in mine]), _said(model, mine)
    old, star = np.array([before[s["pid"]] for s in mine]), paid >= STAR
    stars = [float(x[star].mean()) if star.any() else None for x in (paid, said, old)]
    return {"season": season, "n": len(mine), "miss": float(np.abs(said - paid).mean()),
            "old_miss": float(np.abs(old - paid).mean()), "stars": stars}  # fmt: skip


def tested(sales: Mapping[str, Sequence[Row]], before: Mapping[str, Mapping[str, float]]) -> list[Row]:
    """Each past draft priced as it went, by a model learned on the others only, against the price expected `before`
    it: the average miss of both, and what was paid for the stars against what each said."""
    others = {k: [s for q, v in sales.items() if q != k for s in v] for k in sales}
    return [_record(k, mine, learn(others[k]), before[k]) for k, mine in sales.items() if others[k]]
