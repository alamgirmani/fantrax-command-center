"""Next season's auction, played many times: the squad each manager's habits lead to, how far that can be trusted, and
what bidding by a plan would do instead (kbp.analytics.auction_room, kbp.analytics.auction_plan).

The odds are checked on the last draft, simulated from what was known before it. The plan is judged on the drafts that
really happened, never on the simulated ones: there the projections are right by construction, so any plan built on
them looks far better than it is. Its gain is then turned into a chance of the best season by how much a better
drafted eleven has been worth: seasons are mostly decided after the draft."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from itertools import pairwise
from typing import Final

import numpy as np
from scipy import integrate, stats

from kbp.analytics import auction_going, auction_grades, auction_plan, auction_prices, auction_room
from kbp.analytics.auction_curves import CHEAP, DEAR
from kbp.analytics.projection import PAST_WEEKS
from kbp.records import Row

SIMS: Final = 400  # auctions played on habit
CHECKS: Final = 300  # auctions played to check the odds on the last draft
PLANS: Final = 40  # auctions with one manager on the plan
SEED: Final = 2027
STAR: Final = 250  # above this a player is one of the few a purse can hold
CORE: Final = 6  # players shown of each likely squad
TARGETS: Final = 20
CAPPED: Final = ("overpaid", "unproven")  # the grades a plan never pays more than CHEAP for
LISTED: Final = 30  # players shown with their going prices
MOMENTS: Final = (5, 20, 45, 90)  # the picks their price is given at
PLAYED: Final = 60  # sales shown of the auction played out
BANDS: Final = (0.05, 0.1, 1.0)  # the odds checked together
PULL: Final = 0.25  # a lean, in logs, worth naming: about 1.3 times the league's share
FALLBACK: Final = 60  # a player who cost this much could have been somebody else
ALIKE: Final = 0.8  # another player rated at least this much of his value was as good a guess before the draft
SPLIT: Final = (STAR, DEAR, CHEAP, 0)

type Weekly = Mapping[str, Mapping[str, float]]


def _picks(drafts: Sequence[Row], season: str) -> list[Row]:
    return sorted((d for d in drafts if d["season"] == season), key=lambda d: d["pick"])


def _play(players: Sequence[Row], market: Row, table_of: tuple, beta: np.ndarray, times: int) -> list[list[Row]]:
    rng = np.random.default_rng(SEED)
    return [auction_room.auction(rng, players, market, auction_room.seated(*table_of), beta) for _ in range(times)]


def _spread(sales: Sequence[Row]) -> Row:
    """One player's sales over the auctions played: what he went for and when he came up."""
    bids = [s["bid"] for s in sales]
    low, middle, high = np.quantile(bids, [0.1, 0.5, 0.9]).tolist()
    return {
        "price": float(np.mean(bids)),
        "low": low,
        "middle": middle,
        "high": high,
        "pick": float(np.median([s["pick"] for s in sales])),
    }


def _odds(sims: Sequence[Sequence[Row]]) -> dict[str, Row]:
    """{pid: {price, middle, low, high, pick, sold, by}}: the average and middle price, where four in five prices fall,
    the middle pick he comes up at, the share of auctions he is sold in, and each manager's odds."""
    sold: dict[str, list[Row]] = {}
    for sale in (s for sim in sims for s in sim if not s["pid"].startswith(auction_room.NEW)):
        sold.setdefault(sale["pid"], []).append(sale)
    n = len(sims)
    wins = {p: Counter(s["manager"] for s in v) for p, v in sold.items()}
    return {
        p: {**_spread(v), "sold": len(v) / n, "by": {m: k / n for m, k in wins[p].items()}} for p, v in sold.items()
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
    likeliest = lambda m: sorted(odds, key=lambda p: -odds[p]["by"].get(m, 0.0))[:size]  # noqa: E731
    named = [(p, m) for m in managers for p in likeliest(m)]
    return {
        "bands": _bands([(chance, owner.get(p) == m) for p, o in odds.items() for m, chance in o["by"].items()]),
        "named": len(named), "right": sum(owner.get(p) == m for p, m in named),
        "blind": sum(p in owner for p, _ in named) / len(managers),
    }  # fmt: skip


def _going(rows: Mapping[str, Row], odds: Mapping[str, Row], going: Row, total: int) -> list[Row]:
    """The LISTED highest on the ladder: the fair price, the rung each starts from, what he went for over the auctions
    played, and what he would fetch named at each pick of MOMENTS with nobody better of his position to come."""
    top = sorted(rows.values(), key=lambda r: -r["rung"])[:LISTED]
    return [{
        **{k: r[k] for k in ("name", "pos", "team", "fair", "rung", "week")},
        **{k: odds[r["pid"]][k] for k in ("middle", "low", "high", "pick")},
        "at": [auction_going.price(going, r["rung"], n / total, 0) for n in MOMENTS],
    } for r in top if r["pid"] in odds]  # fmt: skip


def _script(sim: Sequence[Row], rows: Mapping[str, Row], purse: float) -> list[Row]:
    """One auction played out: its first PLAYED sales, with the rung and fair price of each and what the room has left."""
    out = []
    for s in sim[:PLAYED]:
        purse -= s["bid"]
        r = rows.get(s["pid"], {})
        out.append({"pick": s["pick"], "name": r.get("name"), "pos": s["pos"], "manager": s["manager"], "bid": s["bid"],
                    "rung": r.get("rung"), "fair": r.get("fair"), "left": purse})  # fmt: skip
    return out


def squads(odds: Mapping[str, Row], managers: Sequence[str], size: int, budget: float) -> dict[str, list[str]]:
    """One league that fits together: from the dearest down, each player goes to the manager likeliest to win him who
    still has the money and a place."""
    money, out = dict.fromkeys(managers, budget), {m: [] for m in managers}  # type: ignore[var-annotated]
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
    lean = lambda table: [k for k, v in sorted(table.items(), key=lambda kv: -kv[1]) if v >= PULL]  # noqa: E731
    return {
        "clubs": [c for c in lean(lifts["club"]) if c in clubs][:2],
        "pos": [p for p in lean(lifts["pos"]) if p != "G"][:1],
    }


def _split(bids: Iterable[float]) -> list[int]:
    """How many bids fall above STAR, above DEAR, above CHEAP and below."""
    tops = [*SPLIT[:-1][::-1]]
    counts = Counter(len(SPLIT) - 1 - int(np.searchsorted(tops, b, "left")) for b in bids)
    return [counts[k] for k in range(len(SPLIT))]


def _with_plan(players: Sequence[Row], market: Row, table_of: tuple, beta: np.ndarray, manager: str, size: int, budget: float) -> list[list[Row]]:  # fmt: skip
    """The squads `manager` ends up with on the plan, over PLANS auctions."""
    rng, out = np.random.default_rng(SEED), []
    for k in range(PLANS):
        plan = auction_plan.Planner(size, budget, auction_plan.MARKUPS[k % len(auction_plan.MARKUPS)])
        table = auction_room.seated(*table_of)
        sales = auction_room.auction(rng, players, market, table, beta, manager, plan.wants)
        out.append([s for s in sales if s["manager"] == manager])
    return out


def _targets(bought: Sequence[Sequence[Row]], rows: Mapping[str, Row], odds: Mapping[str, Row]) -> list[Row]:
    """The players the plan buys most often, with what it paid and what the room usually pays."""
    paid: dict[str, list[int]] = {}
    for s in (s for squad in bought for s in squad if s["pid"] in rows):
        paid.setdefault(s["pid"], []).append(s["bid"])
    best = sorted(paid, key=lambda p: (-len(paid[p]), p))[:TARGETS]
    return [{
        **{k: rows[p][k] for k in ("pid", "name", "pos", "team", "walk_away", "week")}, "often": len(paid[p]) / len(bought),
        "paid": float(np.mean(paid[p])), "usual": odds[p]["price"] if p in odds else None,
    } for p in best]  # fmt: skip


def _rivals(table: auction_room.Table, beta: np.ndarray, rows: Mapping[str, Row]) -> Row:
    """What the simulator needs to say who will bid for a player: how much each pull counts, each manager's lean towards
    clubs and positions, and who owned whom."""
    clubs = {r["club"] for r in rows.values()}
    lean = lambda lifts: {k: round(v, 3) for k, v in lifts.items()}  # noqa: E731
    pulls = {m: {"club": lean({k: v for k, v in p["club"].items() if k in clubs}), "pos": lean(p["pos"])} for m, p in table.pulls.items()}  # fmt: skip
    return {
        "beta": beta.tolist(),
        "middling": auction_room.MIDDLING,
        "pulls": pulls,
        "owners": {p: m for p, m in table.owners.items() if p in rows},
    }


def _planned(bought: Sequence[Sequence[Row]], rows: Mapping[str, Row], odds: Mapping[str, Row]) -> Row:
    splits = [_split(s["bid"] for s in squad) for squad in bought]
    return {"targets": _targets(bought, rows, odds), "split": np.mean(splits, axis=0).tolist()}


def elevens(drafts: Sequence[Row], weekly: Weekly) -> dict[str, dict[str, float]]:
    """{season: {manager: points a week of the best eleven he drafted}}."""
    out: dict[str, dict[str, float]] = {}
    for season, points in weekly.items():
        picks = _picks(drafts, season)
        out[season] = {
            m: auction_plan.squad_points([d for d in picks if d["manager"] == m], points)
            for m in sorted({d["manager"] for d in picks})
        }
    return out


def _settled(rows: Sequence[Row], histories: Mapping[str, Sequence[Row]], season: str) -> list[Row]:
    """The players as a plan should see them before `season`: one who has not proved himself yet, or has cost more than
    he gave, is worth a cheap bid at most (`cap`). Nobody is capped while the league is too young to grade."""
    earlier = auction_grades.until(histories, season)
    if len({r["season"] for mine in earlier.values() for r in mine}) < auction_grades.SEASONS:
        return list(rows)
    model = auction_grades.usual_buys(earlier)
    capped = lambda pid: auction_grades.grade(earlier.get(pid, []), model) in CAPPED  # noqa: E731
    return [{**r, "cap": CHEAP} if capped(r["pid"]) else r for r in rows]


def _replays(before: Mapping[str, Sequence[Row]], drafts: Sequence[Row], weekly: Weekly, drafted: Weekly, user: str, size: int, budget: float) -> list[Row]:  # fmt: skip
    """What the plan would have drafted in the user's place in each past draft, under every markup."""
    out = []
    for season, known in before.items():
        picks, real = _picks(drafts, season), drafted[season]
        tries = [auction_plan.replay(picks, known, user, size, budget, k) for k in auction_plan.MARKUPS]
        points = [auction_plan.squad_points(t, weekly[season]) for t in tries]
        out.append({
            "season": season, "low": min(points), "high": max(points), "mean": float(np.mean(points)),
            "yours": real.get(user), "league": float(np.mean(list(real.values()))), "best": max(real.values()),
        })  # fmt: skip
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


def chance(gain: float, carry: Row, managers: int) -> float:
    """The chance of the league's best average for a manager who drafts `gain` points a week more than the rest."""
    lead = carry["slope"] * gain / carry["spread"]
    best = lambda z: stats.norm.pdf(z - lead) * stats.norm.cdf(z) ** (managers - 1)  # noqa: E731
    return float(integrate.quad(best, -8, 8 + max(lead, 0))[0])


def _options(mine: Sequence[Row], picks: Sequence[Row], value: Mapping[str, float]) -> Iterable[tuple[Row, Row]]:
    """Every (player bought, player who could have been): one who cost real money, and one who came up later, cost
    less, went to somebody else and was rated about as highly before the draft."""
    for d in (d for d in mine if d["bid"] >= FALLBACK and d["pid"] in value):
        for o in picks:
            later = o["pick"] > d["pick"] and o["bid"] < d["bid"] and o["manager"] != d["manager"]
            if later and value.get(o["pid"], 0.0) >= ALIKE * value[d["pid"]]:
                yield d, o


def _swap(mine: Sequence[Row], picks: Sequence[Row], value: Mapping[str, float], weekly: Mapping[str, float]) -> Row | None:  # fmt: skip
    """The one change that would have helped a manager's eleven most, if any."""
    points = lambda squad: auction_plan.squad_points(squad, weekly)  # noqa: E731
    side = lambda x: {"name": x["name"], "bid": x["bid"], "points": weekly.get(x["pid"], 0.0)}  # noqa: E731
    tries = [(points([*(x for x in mine if x is not d), o]), d, o) for d, o in _options(mine, picks, value)]
    best = max(tries, key=lambda t: t[0], default=None)
    if best is None or best[0] <= points(mine):
        return None
    return {"manager": mine[0]["manager"], "had": side(best[1]), "could": side(best[2]), "gain": best[0] - points(mine)}


def _swaps(picks: Sequence[Row], known: Sequence[Row], weekly: Mapping[str, float]) -> list[Row]:
    value = {r["pid"]: r["value"] for r in known}
    teams = [[d for d in picks if d["manager"] == m] for m in sorted({d["manager"] for d in picks})]
    return sorted(filter(None, (_swap(s, picks, value, weekly) for s in teams)), key=lambda r: -r["gain"])


def _ready(rows: Sequence[Row]) -> list[Row]:
    """Next season's priced players with their club and points a week."""
    return [{**r, "club": r["team"], "week": r["points"] / PAST_WEEKS} for r in rows]


def _market(before: Mapping[str, Sequence[Row]], drafts: Sequence[Row]) -> Row:
    """What past drafts say of who is sold, when and for how much."""
    sales = [m for s, rows in before.items() for m in auction_prices.moments(drafts, s, rows)]
    return auction_room.surprises(before, drafts, auction_going.learn(sales))


def _checked(before: Mapping[str, Sequence[Row]], drafts: Sequence[Row], claims: Sequence[Row], size: int, budget: float) -> Row | None:  # fmt: skip
    """The last draft simulated from the ones before it, and how the odds came out. None with one draft to learn from."""
    *earlier, last = sorted(before)
    if not earlier:
        return None
    picks = _picks(drafts, last)
    beta = auction_room.learn([c for s in earlier for c in auction_room.choices(drafts, claims, s, size, budget)])
    market = _market({s: before[s] for s in earlier}, drafts)
    clubs = {d["pid"]: d["club"] for d in drafts}
    players = [{**r, "club": clubs.get(r["pid"], "")} for r in before[last]]
    table_of = (drafts, claims, last, sorted({d["manager"] for d in picks}), size, budget)
    return {"season": last, **trust(_odds(_play(players, market, table_of, beta, CHECKS)), picks, size)}


def _likely(odds: Mapping[str, Row], rows: Mapping[str, Row], table: auction_room.Table) -> list[Row]:
    """Each manager's likely squad: its dearest players with his odds of each, how its prices split, and his pulls."""
    clubs = {r["club"] for r in rows.values()}
    out = []
    for m, pids in squads(odds, table.managers, table.size, table.budget).items():
        core = [{"name": rows[p]["name"], "pos": rows[p]["pos"], **{k: odds[p][k] for k in ("price", "low", "high")}, "odds": odds[p]["by"].get(m, 0.0)}
                for p in pids[:CORE]]  # fmt: skip
        out.append({"manager": m, "core": core, "pulls": _pulls(table.pulls[m], clubs)})
    return out


def _verdict(before: Mapping[str, Sequence[Row]], drafts: Sequence[Row], weekly: Weekly, averages: Weekly, user: str, size: int, budget: float) -> Row:  # fmt: skip
    """The plan on the drafts that really happened, and what its gain is worth over a season."""
    drafted = elevens(drafts, weekly)
    seasons, replays = after(drafted, averages), _replays(before, drafts, weekly, drafted, user, size, budget)
    gain, carry = float(np.mean([r["mean"] - r["league"] for r in replays])), carries(seasons)
    managers = len(drafted[max(drafted)])
    return {"replays": replays, "seasons": seasons, "gain": gain, "carry": carry,
            "chance": chance(gain, carry, managers) if carry else None}  # fmt: skip


def board(base: Row | None, before: Mapping[str, Sequence[Row]], drafts: Sequence[Row], claims: Sequence[Row],
          averages: Weekly, upcoming: str, user: str, budget: float) -> Row | None:  # fmt: skip
    """The simulated auction, or None without prices or a past draft to learn from. `base` is auction_prices.priced,
    `before` each past draft's players as priced before it, `averages` each season's {manager: points a week}."""
    if not base or not before:
        return None
    size, weekly, last = base["size"], base["weekly"], max(before)
    picks = _picks(drafts, last)
    managers = sorted({d["manager"] for d in picks})
    beta = auction_room.learn([c for s in before for c in auction_room.choices(drafts, claims, s, size, budget)])
    market, players = _market(before, drafts), _ready(base["rows"])
    rows, table_of = {r["pid"]: r for r in players}, (drafts, claims, upcoming, managers, size, budget)
    sims, purse = _play(players, market, table_of, beta, SIMS), len(managers) * budget
    odds = _odds(sims)
    return {
        "going": _going(rows, odds, market["going"], len(managers) * size), "moments": MOMENTS, "script": _script(sims[0], rows, purse),
        "season": upcoming, "last": last, "sims": SIMS, "plans": PLANS, "managers": len(managers), "limits": SPLIT,
        "likely": _likely(odds, rows, auction_room.seated(*table_of)), "trust": _checked(before, drafts, claims, size, budget),
        **_planned(_with_plan(_settled(players, base["histories"], upcoming), market, table_of, beta, user, size, budget), rows, odds),
        "your_split": _split(d["bid"] for d in picks if d["manager"] == user),
        "swaps": _swaps(picks, before[last], weekly[last]),
        "rivals": _rivals(auction_room.seated(*table_of), beta, rows),
        **_verdict({s: _settled(known, base["histories"], s) for s, known in before.items()}, drafts, weekly, averages, user, size, budget),
    }  # fmt: skip
