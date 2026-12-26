"""Next season's auction, played many times: the squad each manager's habits lead to and how far that can be trusted
(kbp.analytics.auction_room). The odds are checked on the last draft, simulated from what was known before it. Beside
it, how far a drafted eleven has decided a season."""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from itertools import pairwise
from typing import Final

import numpy as np

from kbp.analytics import (
    auction_going,
    auction_room,
    auction_sales,
)
from kbp.analytics.auction_base import Base
from kbp.analytics.auction_worth import CAPS, OUTFIELD
from kbp.records import Row

SIMS: Final = 400  # auctions played on habit
CHECKS: Final = 300  # auctions played to check the odds on the last draft
SEED: Final = 2027
CORE: Final = 6  # players shown of each likely squad
BANDS: Final = (0.05, 0.1, 1.0)  # the odds checked together
PULL: Final = 0.25  # a lean, in logs, worth naming: about 1.3 times the league's share

type Weekly = Mapping[str, Mapping[str, float]]


def _picks(drafts: Sequence[Row], season: str) -> list[Row]:
    return sorted((d for d in drafts if d["season"] == season), key=lambda d: d["pick"])


def _play(
    players: Sequence[Row], market: Row, seat: Callable[[], auction_room.Table], beta: np.ndarray, times: int
) -> list[list[Row]]:
    rng = np.random.default_rng(SEED)
    return [auction_room.auction(rng, players, market, seat(), beta) for _ in range(times)]


def _odds(sims: Sequence[Sequence[Row]]) -> dict[str, Row]:
    """{pid: {price, sold, by}}: his average price, the share of auctions he is sold in, and each manager's odds."""
    sold: dict[str, list[Row]] = {}
    for sale in (s for sim in sims for s in sim if not s["pid"].startswith(auction_room.NEW)):
        sold.setdefault(sale["pid"], []).append(sale)
    n = len(sims)
    wins = {p: Counter(s["manager"] for s in v) for p, v in sold.items()}
    return {
        p: {
            "price": float(np.mean([s["bid"] for s in v])),
            "sold": len(v) / n,
            "by": {m: k / n for m, k in wins[p].items()},
        }
        for p, v in sold.items()
    }


def _bands(said: Sequence[tuple[float, bool]]) -> list[Row]:
    """How often players given a chance in each of BANDS went that way: `said` against `was`."""
    out = []
    for low, high in pairwise((0.0, *BANDS)):
        inside = np.array([(c, hit) for c, hit in said if low < c <= high], float)
        if len(inside):
            chance, was = inside.mean(axis=0).tolist()
            out.append({"low": low, "high": high, "n": len(inside), "said": chance, "was": was})
    return out


def trust(odds: Mapping[str, Row], picks: Sequence[Row], size: int) -> Row:
    """The odds against what a draft really did: how often players given each chance went that way, and how many of
    every manager's likeliest squad they bought, against sharing the same players out blindly."""
    owner = {d["pid"]: d["manager"] for d in picks}
    managers = sorted(set(owner.values()))

    def likeliest(m: str) -> list[str]:
        return sorted(odds, key=lambda p: -odds[p]["by"].get(m, 0.0))[:size]

    named = [(p, m) for m in managers for p in likeliest(m)]
    return {
        "bands": _bands([(chance, owner.get(p) == m) for p, o in odds.items() for m, chance in o["by"].items()]),
        "named": len(named),
        "right": sum(owner.get(p) == m for p, m in named),
        "blind": sum(p in owner for p, _ in named) / len(managers),
    }


def squads(odds: Mapping[str, Row], managers: Sequence[str], size: int, budget: float) -> dict[str, list[str]]:
    """One league that fits together: from the dearest down, each player goes to the manager likeliest to win him who
    still has the money and a place."""
    money = dict.fromkeys(managers, budget)
    out: dict[str, list[str]] = {m: [] for m in managers}
    for pid in sorted(odds, key=lambda p: -odds[p]["price"] * odds[p]["sold"]):
        price = max(1, round(odds[pid]["price"]))
        able = [m for m in managers if len(out[m]) < size and money[m] - price >= size - len(out[m]) - 1]
        if able:
            m = max(able, key=lambda m: odds[pid]["by"].get(m, 0.0))
            out[m].append(pid)
            money[m] -= price
    return out


def _pulls(lifts: auction_room.Lifts, clubs: set[str]) -> Row:
    """The clubs still in the league and the positions a manager leans towards, strongest first."""

    def lean(table: Mapping[str, float]) -> list[str]:
        return [k for k, v in sorted(table.items(), key=lambda kv: -kv[1]) if v >= PULL]

    return {
        "clubs": [c for c in lean(lifts["club"]) if c in clubs][:2],
        "pos": [p for p in lean(lifts["pos"]) if p != "G"][:1],
    }


def _rivals(table: auction_room.Table, beta: np.ndarray, rows: Mapping[str, Row]) -> Row:
    """What the simulator needs to say who will bid for a player: how much each pull counts, each manager's lean towards
    clubs and positions, and who owned whom."""
    clubs = {r["club"] for r in rows.values()}

    def lean(lifts: Mapping[str, float]) -> dict[str, float]:
        return {k: round(v, 3) for k, v in lifts.items()}

    pulls = {
        m: {"club": lean({k: v for k, v in p["club"].items() if k in clubs}), "pos": lean(p["pos"])}
        for m, p in table.pulls.items()
    }
    return {
        "beta": beta.tolist(),
        "middling": table.middling,
        "pulls": pulls,
        "owners": {p: m for p, m in table.owners.items() if p in rows},
    }


def eleven(points: Sequence[float], pos: Sequence[str]) -> float:
    """The points of the best legal eleven: a keeper and ten outfielders within the caps."""
    total, used = 0.0, dict.fromkeys(CAPS, 0)
    order = sorted(range(len(points)), key=lambda i: -points[i])
    keeper = next((points[i] for i in order if pos[i] == "G"), 0.0)
    for i in order:
        p = pos[i]
        if p in CAPS and used[p] < CAPS[p] and sum(used.values()) < OUTFIELD:
            used[p] += 1
            total += points[i]
    return total + keeper


def elevens(drafts: Sequence[Row], weekly: Weekly) -> dict[str, dict[str, float]]:
    """{season: {manager: points a week of the best eleven he drafted}}."""
    out: dict[str, dict[str, float]] = {}
    for season, points in weekly.items():
        picks = _picks(drafts, season)
        out[season] = {
            m: eleven(
                [points.get(d["pid"], 0.0) for d in picks if d["manager"] == m],
                [d["pos"] for d in picks if d["manager"] == m],
            )
            for m in sorted({d["manager"] for d in picks})
        }
    return out


def after(drafted: Weekly, averages: Weekly) -> list[Row]:
    """Each manager's season: the eleven he drafted, what he averaged, and so what he added after the draft."""
    return [
        {"season": s, "manager": m, "eleven": drafted[s][m], "average": avg, "added": avg - drafted[s][m]}
        for s, scores in averages.items()
        for m, avg in sorted(scores.items(), key=lambda kv: -kv[1])
        if m in drafted.get(s, {})
    ]


def _from_average(rows: Sequence[Row], key: str) -> np.ndarray:
    """Each manager's `key` against the average of his season."""
    by: dict[str, list[float]] = {}
    for r in rows:
        by.setdefault(r["season"], []).append(r[key])
    return np.array([r[key] - np.mean(by[r["season"]]) for r in rows])


def carries(seasons: Sequence[Row]) -> Row | None:
    """How much of a better drafted eleven reaches a manager's average (`slope`), the share of the differences between
    managers it explains, and what is left over (`spread`), each against his season's average."""
    x, y = _from_average(seasons, "eleven"), _from_average(seasons, "average")
    free = len(seasons) - len({r["season"] for r in seasons}) - 1
    if free < 1 or not x.any() or not y.any():
        return None
    slope = float(x @ y / (x @ x))
    left = float(((y - slope * x) ** 2).sum())
    return {"slope": slope, "explains": 1 - left / float(y @ y), "spread": float(np.sqrt(left / free))}


def _ready(rows: Sequence[Row]) -> list[Row]:
    """Next season's priced players with their club."""
    return [{**r, "club": r["team"]} for r in rows]


def _market(
    before: Mapping[str, Sequence[Row]], drafts: Sequence[Row], budget: float, opening: Sequence[Row] = ()
) -> Row:
    """What past drafts say of who is sold, when and for how much."""
    sales = [m for s, rows in before.items() for m in auction_sales.moments(drafts, s, rows, budget)]
    return auction_room.surprises(before, drafts, auction_going.learn([*sales, *opening]))


def _checked(
    before: Mapping[str, Sequence[Row]],
    drafts: Sequence[Row],
    claims: Sequence[Row],
    size: int,
    budget: float,
    opening: Sequence[Row],
) -> Row | None:
    """The last draft simulated from the ones before it, and how the odds came out. None with one draft to learn
    from."""
    *earlier, last = sorted(before)
    if not earlier:
        return None
    picks = _picks(drafts, last)
    beta = auction_room.learn([c for s in earlier for c in auction_room.choices(drafts, claims, s, size, budget)])
    market = _market({s: before[s] for s in earlier}, drafts, budget, opening)
    clubs = {d["pid"]: d["club"] for d in drafts}
    players = [{**r, "club": clubs.get(r["pid"], "")} for r in before[last]]
    seat = partial(auction_room.seated, drafts, claims, last, sorted({d["manager"] for d in picks}), size, budget)
    return {"season": last, **trust(_odds(_play(players, market, seat, beta, CHECKS)), picks, size)}


def _likely(odds: Mapping[str, Row], rows: Mapping[str, Row], table: auction_room.Table) -> list[Row]:
    """Each manager's likely squad: its dearest players with his odds of each, and his pulls. What they go
    for is told once, by the price list (auction_prices)."""
    clubs = {r["club"] for r in rows.values()}
    out = []
    for m, pids in squads(odds, table.managers, table.size, table.budget).items():
        core = [
            {"name": rows[p]["name"], "pos": rows[p]["pos"], "odds": odds[p]["by"].get(m, 0.0)} for p in pids[:CORE]
        ]
        out.append({"manager": m, "core": core, "pulls": _pulls(table.pulls[m], clubs)})
    return out


def board(
    base: Base | None,
    before: Mapping[str, Sequence[Row]],
    drafts: Sequence[Row],
    claims: Sequence[Row],
    averages: Weekly,
    upcoming: str,
    budget: float,
) -> Row | None:
    """The simulated auction, or None without prices or a past draft to learn from. `base` is auction_base.priced,
    `before` each past draft's players as priced before it, `averages` each season's {manager: points a week}."""
    if base is None or not before:
        return None
    size, weekly, last = base.size, base.weekly, max(before)
    picks = _picks(drafts, last)
    managers = sorted({d["manager"] for d in picks})
    beta = auction_room.learn([c for s in before for c in auction_room.choices(drafts, claims, s, size, budget)])
    market, players = _market(before, drafts, budget, base.opening), _ready(base.rows)
    rows = {r["pid"]: r for r in players}
    seat = partial(auction_room.seated, drafts, claims, upcoming, managers, size, budget)
    odds, seasons = _odds(_play(players, market, seat, beta, SIMS)), after(elevens(drafts, weekly), averages)
    return {
        "season": upcoming,
        "last": last,
        "sims": SIMS,
        "managers": len(managers),
        "likely": _likely(odds, rows, seat()),
        "trust": _checked(before, drafts, claims, size, budget, base.opening),
        "rivals": _rivals(seat(), beta, rows),
        "seasons": seasons,
        "carry": carries(seasons),
    }
