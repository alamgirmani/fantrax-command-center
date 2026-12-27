"""The worth model: what a player should give next season and what that is worth, from what players have done and never
from what anybody paid. The room model (kbp.analytics.auction_going) says what he will cost; this one what he should.

  gives    points a week above the best free player of his position. Learned from every pair of seasons on file, one
           after the other: what each gave against his season before (points a game, steadied by his games, the share of
           it he played, the luck in it), the three before that, and his position. How far he may land from it is
           learned too, from how much of him had been seen.
  value    his average over the seasons he could have, a failed one counting nothing: he is dropped, and a free player
           takes his place
  price    the money the room spends beyond $1 a place, shared by value among as many players as it buys

An auction on file is judged from the seasons before it alone (`told`), as its managers could have been. On the three of
them the model ranked what bought players then gave at 0.47, the price paid at 0.37 (1 is perfect)."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import auction_worth
from kbp.analytics.auction_given import Played
from kbp.analytics.projection import PAST_WEEKS
from kbp.records import Row

STEADY: Final = 6.0  # games of a free player added to a season's points a game
BACK: Final = 3  # seasons before the last that count
SEEN: Final = 8  # games in an older season for it to count
HOLD: Final = 2.0  # how hard the fit holds each thing known towards counting for nothing
MIN_PAIRS: Final = 30  # players seen in two seasons running that it takes to learn from
LEAST_MISS: Final = 0.5  # points a week: nobody is surer than this
LINES: Final = ("G", "D", "F")  # set against midfielders

type Season = Mapping[str, Row]  # pid -> {pos, over: points a game above a free player, share, games}


def level(played: Played) -> float:
    """The points of an average game of the season: some seasons give more of them than others."""
    pts, games = (sum(r[k] for r in played.players.values()) for k in ("pts", "gp"))
    return float(pts / games) if games else 0.0


def free_players(played: Sequence[Played], teams: int) -> dict[str, float]:
    """{position: how far the best player left free was from an average game}, over the seasons `played`: one season
    alone is one player, and swings."""
    each = [(auction_worth.left_free(p.players, p.weeks, teams), level(p)) for p in played]
    return {q: float(np.mean([free[q] / PAST_WEEKS - usual for free, usual in each])) for q in auction_worth.POS}


def season(played: Played, free: Mapping[str, float]) -> dict[str, Row]:
    """A season as the model reads it: everybody who played, against a free player of his position."""
    usual = level(played)
    return {
        pid: {
            "pos": r["pos"],
            "over": r["pts"] / r["gp"] - usual - free[r["pos"]],
            "share": min(r["gp"] / played.weeks, 1.0),
            "games": r["gp"],
        }
        for pid, r in played.players.items()
        if r["gp"]
    }


def _steadied(r: Row) -> float:
    return float(r["over"] * r["games"] / (r["games"] + STEADY))


NOBODY: Final = {"over": 0.0, "share": 0.0, "games": 0.0}  # a season he was not in


def _older(pid: str, seasons: Sequence[Season]) -> list[float]:
    """[his steadied points a game over the last BACK of the `seasons` that count, the share he played, whether there is
    none]."""
    mine = [s[pid] for s in seasons if pid in s and s[pid]["games"] >= SEEN][-BACK:]
    if not mine:
        return [0.0, 0.0, 1.0]
    return [float(np.mean([_steadied(r) for r in mine])), float(np.mean([r["share"] for r in mine])), 0.0]


def known(pid: str, pos: str, before: Sequence[Season], luck: Mapping[str, float]) -> list[float]:
    """What is known of a player from the seasons `before`, oldest first, with the `luck` in the last of them."""
    last = before[-1].get(pid, NOBODY)
    gave = _steadied(last)
    return [
        gave,
        last["share"],
        float(pid not in before[-1]),
        luck.get(pid, 0.0),
        *_older(pid, before[:-1]),
        *(float(pos == q) for q in LINES),
        gave * (pos == "G"),  # a keeper's own record tells less
    ]


def _seen(x: np.ndarray) -> np.ndarray:
    """How much of a player has been seen, from `known`: the share of the last season and of those before it."""
    return np.log1p(PAST_WEEKS * (x[..., 1] + x[..., 5]))


def learn(seasons: Sequence[Season], lucks: Sequence[Mapping[str, float]]) -> Row | None:
    """The model from every season but the first, each told by those before it. None with too few players."""
    x, y = [], []
    for k in range(1, len(seasons)):
        for pid, r in seasons[k].items():
            x.append(known(pid, r["pos"], seasons[:k], lucks[k - 1]))
            y.append(r["share"] * r["over"])
    if len(x) < MIN_PAIRS:
        return None
    rows, gave = np.array(x), np.array(y)
    middle, scale = rows.mean(axis=0), rows.std(axis=0) + 1e-9
    z = np.column_stack([np.ones(len(rows)), (rows - middle) / scale])
    held = np.diag([0.0, *[HOLD] * rows.shape[1]])
    beta = np.linalg.solve(z.T @ z + held, z.T @ gave)
    off = np.abs(gave - z @ beta) * np.sqrt(np.pi / 2)  # the spread a normal curve has for such an average miss
    seen = _seen(rows)
    slope, start = np.polyfit(seen, off, 1) if np.ptp(seen) > 1e-9 else (0.0, off.mean())
    weights = beta[1:] / scale
    return {
        "start": float(beta[0] - weights @ middle),
        "weights": weights.tolist(),
        "miss": [float(start), float(slope)],
        "pairs": len(rows),
    }


def gives(model: Row, x: Sequence[float]) -> tuple[float, float]:
    """(points a week above a free player to expect, how far he may land from it) for a player `known` as `x`."""
    start, slope = model["miss"]
    row = np.array(x)
    return float(model["start"] + row @ np.array(model["weights"])), max(float(start + slope * _seen(row)), LEAST_MISS)


def upside(over: float, miss: float) -> float:
    """The points a week above a free player on average, a season under him counting nothing."""
    z = over / miss
    return float(miss * (stats.norm.pdf(z) + z * stats.norm.cdf(z)))


def prices(values: Mapping[str, float], money: float, sold: int) -> dict[str, float]:
    """{pid: his rational price}: $1 and his share, by value, of the `money` beyond $1 for each of the `sold` places."""
    dear = sum(sorted(values.values(), reverse=True)[:sold])
    return {p: 1 + (max(money - sold, 0.0) * v / dear if dear else 0.0) for p, v in values.items()}


def _expects(r: Row, model: Row, before: Sequence[Season], luck: Mapping[str, float], free: Row) -> tuple[float, float]:
    """`gives` for one player; what the league manager says of next season stands over what he has done."""
    x = known(r["pid"], r["pos"], before, luck)
    over, miss = gives(model, x)
    if r.get("told"):
        rate, share = r["told"]
        over = share * (rate - free[r["pos"]])
    return over, miss


def told(
    rows: Sequence[Row], played: Sequence[Played], luck: Mapping[str, Mapping[str, float]], teams: int, room: Row
) -> dict[str, Row]:
    """{pid: {over, miss, price}} for the players of an auction, from the seasons `played` before it, oldest first: the
    points a week above a free player to expect, how far off that may be, and the rational price. `room` is the
    {money, sold} of the auction. Empty before there is enough."""
    if not played:
        return {}
    free = free_players(played, teams)
    seasons, lucks = [season(p, free) for p in played], [luck.get(p.season, {}) for p in played]
    model = learn(seasons, lucks)
    if model is None:
        return {}
    bar = {q: level(played[-1]) + v for q, v in free.items()}
    each = {r["pid"]: _expects(r, model, seasons, lucks[-1], bar) for r in rows}
    price = prices({p: upside(*e) for p, e in each.items()}, room["money"], room["sold"])
    return {p: {"over": over, "miss": miss, "price": price[p]} for p, (over, miss) in each.items()}


def landed(buys: Sequence[tuple[Row, float]]) -> Row:
    """How the players bought in past auctions came out against what was told of them, from (told, points a week above a
    free player): {short: how far under it on average, wider: how many times as far apart}. Some never played, and what
    the room knew of them is not on file."""
    if len(buys) < MIN_PAIRS:
        return {"short": 0.0, "wider": 1.0}
    off = np.array([gave - r["over"] for r, gave in buys])
    return {"short": float(-off.mean()), "wider": float(off.std() / np.mean([r["miss"] for r, _ in buys]))}


def settled(r: Row, past: Row, stand_in: float) -> Row:
    """What to say of a player `told`, corrected by how such players have `landed`: {price, week: points a week to
    expect, a free player giving `stand_in`, miss, flop}. His price stays as it was: it only sets one against
    another."""
    over, miss = r["over"] - past["short"], r["miss"] * past["wider"]
    flop = float(stats.norm.cdf(-over / miss))
    return {"price": r["price"], "week": stand_in + over, "miss": miss, "flop": flop}
