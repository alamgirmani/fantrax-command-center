"""What a player goes for, built down from the top of the room: the going price and the fair price of one curve.

Line the players of a draft up from the dearest down and the price falls along the same curve every year:

  price of the k-th dearest = 1 + start * exp(-(k / pace) ** shape)

So the stars' going price is the top of that ladder and everybody else takes the rung he belongs on. A player's `fair`
price is the rung of his place in our projection; his going price starts from the rung of the place the room gives him
(what the managers have paid for players like him, auction_paid) and then moves with the auction (`price`):

- the later he is named, the less he goes for: purses and places have run down;
- how many better players of his kind are still to come is counted too, and on the auctions so far moves the price by
  next to nothing. There is no premium on the last good one. Midfielders and forwards are one kind, because a player's
  label moves between the two from season to season.

- the fewer managers can still pay his price, the less he goes for: every sale takes a bidder's money, so it moves the
  price of everybody still to come.

- for the best few still there, as long as the room splurges (RESTART), what it has left counts as if an auction started
  now (`anew`): nobody saves, since the season has money of its own. Early overspending makes the stars still to come
  cheaper, and saving makes them dearer.

All but three numbers of that (ANEW, STARS, RESTART) are fitted on every past sale. How much money the room has left in
all, and how far prices have run ahead so far, were tested as well and told nothing more on both auctions; who wins is
another matter (kbp.analytics.auction_room)."""

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from itertools import pairwise
from typing import Final

import numpy as np
from scipy import optimize, stats

from kbp.analytics import auction_paid
from kbp.analytics.auction_curves import fit, price_at
from kbp.records import Row

HOLD: Final = 0.003  # how hard the fit holds each effect of the moment towards nothing
REACH: Final = 75  # the moment takes a price no further over its rung than this % of the overs of his tier went
WHEN: Final = (
    0,
    1 / 6,
    1 / 2,
    5 / 6,
    1.01,
)  # the parts of an auction: the opening, the first half, the second, the end
EVEN: Final = 0.5  # two sides count alike until past drafts tell them apart
FOLDS: Final = 5  # parts the sales are dealt into, so that each is priced by a model that has not seen it
ANEW: Final = 0.3  # how much the price of an auction started now with what is left counts for the STARS best left
STARS: Final = 3
RESTART: Final = 0.55  # of the room's money gone: until then it splurges as if each sale began a new auction
LATE: Final = (0.2, 2.0)  # where `coming` looks
STEPS: Final = 30
LEAST: Final = 30  # sales it takes to tell what a bidder fewer does
SEED: Final = 3
NEAR: Final = 15  # the past sales nearest in rung whose surprises a player shares
STAR: Final = 150  # a sale at or over this takes a star of his position off the board
SPENT: Final = 20  # parts of an auction that `_spent` follows the money over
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
    """How much the room's side should count in `blended`, from past drafts of (value, market, what came true): the
    weight whose places agree best with the outcome. EVEN with nothing to learn from."""
    if not cases:
        return EVEN

    def agrees(
        weight: float, value: Mapping[str, float], market: Mapping[str, float], came: Mapping[str, float]
    ) -> float:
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


def whole(x: float) -> int:
    """The nearest whole number, a half going up, as the draft-day simulator rounds."""
    return math.floor(x + 0.5)


def anew(
    rung: float, left: Iterable[float], money: float, places: int, fresh: tuple[float, float] = (0.0, 0.0)
) -> dict[str, float]:
    """What a player on `rung` is worth if an auction started now with what remains, the league manager's own theory:
    the `money` the room has left, beyond $1 for every place still to fill, is shared among the best players still there
    (`left`, himself among them), as many as there are `places`, by their rungs. Part of it is kept for the players
    without a record who are still to come: `fresh` is how many, and what one goes for. With it his `rank` among those
    left."""
    new, each = fresh
    dear = sorted(left, reverse=True)
    share = rung / sum(dear[: max(whole(places - new), 1)])
    return {"price": 1 + max(money - places - new * each, 1.0) * share, "rank": 1 + sum(r > rung for r in dear)}


class _Room:
    """What the managers of a past auction had left as it went, each keeping $1 for every other place."""

    def __init__(self, picks: Sequence[Row], purse: float, fresh: tuple[float, float]) -> None:
        held = Counter(d["manager"] for d in picks)
        self.size, self.money, self.bought = max(held.values()), dict.fromkeys(held, purse), Counter[str]()
        self.fresh, self.start = fresh, purse * len(held)

    def now(self, rung: float, left: Iterable[float]) -> Row:
        """How the room stands for a player on `rung`: what each manager can pay, the share of all its money that is
        `gone`, and his price in an auction started `anew`."""
        spare = {m: self.size - 1 - self.bought[m] for m in self.money}
        places = sum(max(n + 1, 0) for n in spare.values())
        return {
            "purses": [self.money[m] - n if n >= 0 else 0.0 for m, n in spare.items()],
            "gone": 1 - sum(self.money.values()) / self.start,
            "anew": anew(rung, left, sum(self.money.values()), places, self.fresh),
        }

    def sell(self, d: Row, known: bool) -> None:
        self.money[d["manager"]] -= d["bid"]
        self.bought[d["manager"]] += 1
        if not known:
            self.fresh = (max(self.fresh[0] - 1, 0.0), self.fresh[1])


def moments(
    picks: Sequence[Row],
    place: Mapping[str, int],
    rung: Mapping[str, float],
    pos: Mapping[str, str],
    purse: float | None = None,
    fresh: tuple[float, float] = (0.0, 0.0),
) -> list[Row]:
    """Every sale of a past draft as it stood when he was named: how far in (`stage`, 0 to 1), how many `better`
    players of his kind were still to come and how many of its stars had `gone`, whether the last one of his position
    was a star (`chased`), his place and rung, and the price; with the `purse` everybody started with, also how the
    `room` stood (`_Room.now`), `fresh` as in `anew`."""
    at = {**pos, **{d["pid"]: d["pos"] for d in picks}}
    left, out, gone, went = dict(rung), [], dict.fromkeys("GDMF", 0), dict.fromkeys("GDMF", 0.0)
    over = above((p, at[p], r) for p, r in rung.items())
    room = _Room(picks, purse, fresh) if purse else None
    for n, d in enumerate(sorted(picks, key=lambda d: d["pick"]), 1):
        stands = room.now(left[d["pid"]], left.values()) if room and d["pid"] in left else None
        own = left.pop(d["pid"], None)
        if own is not None:
            ahead = better(((at[p], r) for p, r in left.items()), d["pos"], own)
            out.append(
                {
                    "pid": d["pid"],
                    "pos": d["pos"],
                    "stage": n / len(picks),
                    "better": ahead,
                    "above": over[d["pid"]],
                    "gone": gone[d["pos"]],
                    "place": place[d["pid"]],
                    "rung": own,
                    "bid": d["bid"],
                    "room": stands,
                    "chased": went[d["pos"]] >= STAR,
                }
            )
        gone[d["pos"]] += d["bid"] >= STAR
        went[d["pos"]] = d["bid"]
        if room:
            room.sell(d, own is not None)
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
    """{tiers, over}: for each group of `tiers`, how many dollars over what they should have cost players went, from
    past (should, paid): of those who went over at all, the dollars that each of the `shares` (in %) stayed within. A
    cheap player can go for five times his price and a star never does, so it is dollars by tier and not a multiple. A
    tier without sales takes them all."""
    splits = tiers([paid for _, paid in sales])
    past = [(tier(should, splits), paid - should) for should, paid in sales if paid > should]
    return {"tiers": splits, "over": [_shares_of(past, k, shares) for k in range(len(splits) + 1)]}


def _effects(stage: float, ahead: float) -> np.ndarray:
    return np.array([1.0, stage, np.log1p(ahead)])


def _still(sales: Sequence[Row]) -> list[float]:
    """The share of a player's betters still to come when he is named: all of them before the first sale, then for each
    of the WHEN parts of an auction."""

    def share(a: float, b: float) -> list[float]:
        return [s["better"] / s["above"] for s in sales if a <= s["stage"] < b and s["above"]]

    return [1.0, *(float(np.mean(share(a, b) or [0.0])) for a, b in pairwise(WHEN))]


def latest(named_at: Sequence[Sequence[float]], rung: float) -> float:
    """The furthest into an auction anybody as dear as this has been named, from past (rung, stage), the dearest first:
    past that his price is anybody's guess. The dearest of them stands for one dearer than all."""
    return max([stage for r, stage in named_at if r >= rung] or [stage for _, stage in named_at[:1]], default=1.0)


def _moment(sales: Sequence[Row]) -> Row:
    """What the moment does to the price, from past sales, fitted to the dollars (auction_paid.fit), so what it says
    adds up to what was paid: `beta` is a start, how far in, how many better ones are still to come, and how much of a
    dear player's lead over a cheap one the moment takes back. With it what was left over (`noise`: the rung and the
    miss of each), the `top` price anybody has paid and how many dollars over his rung a player of each tier can be
    taken (`caps`)."""
    rung, bid = (np.array([s[k] for s in sales], float) for k in ("rung", "bid"))
    x = np.array([[*_effects(s["stage"], s["better"])[1:], np.log(s["rung"])] for s in sales])
    middle, scale, held = auction_paid.fit(x, bid, np.log(rung), HOLD, auction_paid.says(sales))
    slope = held[1:] / scale
    beta = [float(held[0] - slope @ middle), *slope.tolist()]
    said = np.exp(beta[0] + x @ slope + np.log(rung))
    reach = overs(list(zip(rung.tolist(), bid.tolist(), strict=True)), [REACH])
    return {
        "beta": beta,
        "noise": np.column_stack([rung, np.log(bid / said)]).tolist(),
        "sales": len(sales),
        "top": float(bid.max()),
        "still": _still(sales),
        "named_at": sorted(([s["rung"], s["stage"]] for s in sales), reverse=True),
        "tiers": reach["tiers"],
        "caps": [c for (c,) in reach["over"]],
        "crowd": 0.0,
    }


def _still_in(purses: Sequence[float], price: float) -> float:
    """The share of the room, a seat added, that can still pay `price`: 1 while everybody can."""
    return (sum(p >= price for p in purses) + 1) / (len(purses) + 1)


def _unseen(sales: Sequence[Row]) -> list[tuple[Row, float]]:
    """Every sale with the price told by a model of the others: the sales are dealt into FOLDS, each priced by the rest.
    A model asked about sales it has learned from has already made up for whatever else moved them."""
    deal, out = np.random.default_rng(SEED).integers(0, FOLDS, len(sales)), []
    for k in range(FOLDS):
        model = _moment([s for s, f in zip(sales, deal, strict=True) if f != k])
        out += [
            (s, price(model, s["rung"], s["stage"], s["better"])) for s, f in zip(sales, deal, strict=True) if f == k
        ]
    return out


def _crowd(sales: Sequence[Row]) -> float:
    """How far a price falls as managers drop out who can no longer pay it: the power of the share still in it that
    comes nearest to the dollars paid. Every sale takes a bidder's money, so each one moves the prices of all to come.
    Learned on either past auction alone it is about 0.8 and 0.3, and prices the other one better."""
    known = [s for s in sales if s.get("room")]
    if len(known) < LEAST:
        return 0.0
    told = _unseen(known)
    said, paid = np.array([p for _, p in told]), np.array([s["bid"] for s, _ in told], float)
    seats = np.log([_still_in(s["room"]["purses"], p) for s, p in told])

    def off(k: float) -> float:
        return float((said * np.exp(k * seats) - paid * k * seats).sum())

    return float(optimize.minimize_scalar(off, bounds=(0, 4), method="bounded").x)


def _chase(told: Sequence[tuple[Row, float]]) -> float:
    """What the next player of a position fetches after a star of it has gone, as a share of what is said: whoever
    missed out still wants one. Small (5 to 12%), and mostly the opening's frenzy at first sight, but there in all three
    auctions."""
    say, paid, said = (
        auction_paid.says([s for s, _ in told]),
        *(np.array(x, float) for x in zip(*((s["bid"], p) for s, p in told), strict=True)),
    )
    after = np.array([bool(s.get("chased")) for s, _ in told])
    if after.sum() < NEAR or not (~after).any():
        return 1.0

    def ratio(k: np.ndarray) -> float:
        return float((paid * say)[k].sum() / (said * say)[k].sum())

    return ratio(after) / ratio(~after)


def _phases(told: Sequence[tuple[Row, float]]) -> list[list[float]]:
    """How far prices land from what is said, by the part of the auction (WHEN): [its end, the share of the price a
    quarter of the sales came under, the share a quarter came over]. The opening is a frenzy, but a predictable one; in
    the middle managers are choosy, and as many are splurged on as go for next to nothing."""

    def ratio(a: float, b: float) -> list[float]:
        return [s["bid"] / p for s, p in told if a <= s["stage"] < b]

    every = [s["bid"] / p for s, p in told]
    return [[b, *np.percentile(ratio(a, b) or every, [25, 75]).tolist()] for a, b in pairwise(WHEN)]


def _spent(sales: Sequence[Row]) -> list[list[float]]:
    """How the money goes in an auction that runs as past ones did: [stages, the share gone by each]. Evenly without a
    past one to tell."""
    known = [(s["stage"], s["room"]["gone"]) for s in sales if s.get("room")]
    if not known:
        return [[0.0, 1.0], [0.0, 1.0]]
    parts = [[x for x in known if k / SPENT < x[0] <= (k + 1) / SPENT] for k in range(SPENT)]
    middle = [np.mean(p, axis=0).tolist() for p in parts if p]
    stages, gone = zip([min(known)[0], 0.0], *middle, strict=True)
    return [list(stages), np.maximum.accumulate(gone).tolist()]


def learn(sales: Sequence[Row]) -> Row:
    """The going price from past sales: what the moment does (`_moment`), what each manager who drops out does
    (`crowd`), how far prices land from it in each part of an auction (`phases`), and how fast the money goes
    (`spent`)."""
    told = _unseen(sales)
    return {
        **_moment(sales),
        "crowd": _crowd(sales),
        "chase": _chase(told),
        "phases": _phases(told),
        "spent": _spent(sales),
    }


def price(model: Row, rung: float, stage: float, ahead: float, room: Row | None = None, chased: bool = False) -> float:
    """The going price of a player on `rung` named at `stage` of the auction with `ahead` better ones still to come,
    and, knowing how the `room` stands (`_Room.now`), with as many managers in it as can still pay. For the best STARS
    left the price of an auction started anew counts for ANEW of it, and for less the further down he is, until
    RESTART of the money is gone: nobody saves before that. `chased` is whether the last one of his position was
    a star (`_chase`)."""
    *moment, lead = model["beta"]
    moved = rung ** (1 + lead) * float(
        np.exp(_effects(min(stage, latest(model["named_at"], rung)), ahead) @ np.array(moment))
    )
    said = max(1.0, min(moved, rung + model["caps"][tier(rung, model["tiers"])]) * (model["chase"] if chased else 1.0))
    if room is None:
        return said
    seen, started = max(1.0, said * _still_in(room["purses"], said) ** model["crowd"]), room["anew"]
    if room["gone"] >= RESTART:
        return seen
    weight = ANEW * min(1.0, STARS / started["rank"])
    return float(seen ** (1 - weight) * max(started["price"], 1.0) ** weight)


def middles() -> list[float]:
    """The start of an auction and the middle of each of its WHEN parts: where `_still` holds."""
    return [0.0, *((a + b) / 2 for a, b in pairwise(WHEN))]


def named(model: Row, rung: float, over: int, stage: float, room: Row | None = None) -> float:
    """What a player on `rung` should go for if he is named at `stage` of an auction that has run as past ones did, with
    `over` better players of his kind in it at the start."""
    if room is not None:
        room = {**room, "gone": float(np.interp(stage, *model["spent"]))}
    return price(model, rung, stage, over * float(np.interp(stage, middles(), model["still"])), room)


def coming(place: Mapping[str, int], total: Callable[[Mapping[str, float]], float], money: float) -> dict[str, float]:
    """The stage each player should come up at, by his `place` (as a share of the sales, 0 to 1): the dearest first, but
    never in perfect order. How far the rest come up later than their place is what makes the list cost the `money` the
    room spends (`total` prices it): it cannot cost more, and has never cost much less."""

    def at(late: float) -> dict[str, float]:
        return {pid: min(p, 1.0) ** late for pid, p in place.items()}

    low, high = LATE
    for _ in range(STEPS):
        middle = (low + high) / 2
        low, high = (middle, high) if total(at(middle)) < money else (low, middle)
    return at((low + high) / 2)


def surprise(rng: np.random.Generator, model: Row, rung: float) -> float:
    """What one sale might come to over the going price: a past miss of a player on about the same rung."""
    steps, misses = np.array(model["noise"]).T
    near = np.argsort(np.abs(np.log(steps / rung)), kind="stable")[:NEAR]
    return float(np.exp(misses[int(rng.choice(near))]))


def _said(model: Row, sales: Sequence[Row]) -> np.ndarray:
    return np.array(
        [price(model, s["rung"], s["stage"], s["better"], s.get("room"), bool(s.get("chased"))) for s in sales]
    )


def _groups(sales: Sequence[Row], key: str, edges: Sequence[float], model: Row) -> list[Row]:
    """The sales whose `key` falls from each edge up to the next, what they cost and what the model says."""
    out = []
    for a, b in pairwise(edges):
        g = [s for s in sales if a <= s[key] < b]
        if g:
            out.append(
                {
                    "from": a,
                    "to": b,
                    "n": len(g),
                    "rung": float(np.mean([s["rung"] for s in g])),
                    "said": float(_said(model, g).mean()),
                    "paid": float(np.mean([s["bid"] for s in g])),
                }
            )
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
    return {
        "season": season,
        "n": len(mine),
        "miss": float(np.abs(said - paid).mean()),
        "old_miss": float(np.abs(old - paid).mean()),
        "stars": stars,
    }


def tested(
    sales: Mapping[str, Sequence[Row]], before: Mapping[str, Mapping[str, float]], opening: Sequence[Row] = ()
) -> list[Row]:
    """Each past draft priced as it went, by a model learned on the others only, against the price expected `before`
    it: the average miss of both, and what was paid for the stars against what each said. `opening` are the sales of the
    first auction, which has nothing before it to be tested on."""
    others = {k: [s for q, v in sales.items() if q != k for s in v] for k in sales}
    return [_record(k, mine, learn([*others[k], *opening]), before[k]) for k, mine in sales.items() if others[k]]
