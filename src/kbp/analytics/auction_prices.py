"""Next season's auction prices: what each player is worth, what this league will likely pay for him, the walk-away
bid, and the best squad the purse buys. Rebuilt on every pull from the live projection (kbp.analytics.projection).

Worth is points above replacement under the lineup caps (one keeper and ten outfielders, at most 5 defenders,
5 midfielders and 3 forwards): the league's starting places are filled with the best projected players the caps
allow, each position's replacement is the best player left over, and the league's auction money beyond $1 a pick is
shared among the starters by how far each is above his replacement. Worth is the walk-away bid: paying more buys
fewer points than the same dollars buy elsewhere.

The expected price is fitted on every draft that has a season before it, from what the bidders could see then: the
player's worth on the season before's points, what he cost in that draft, and his position. Two fits, because the
league's bids span $1 to $500: a log one for the cheap end and a linear one for anyone it puts above SWITCH dollars
(the log fit pulls star prices far too low).

Why it pays (docs/research/scripts/auction_value.py): in each of 2024-25, 2025-26 and this season so far, bought
players returned their price in worth by tier and position in the same order: $6-25 buys about 2.2-3.6 times the
season's average return, $151+ buys about 0.3-0.8 times; defenders 1.6-2.3 times, forwards 0.6-0.9 times. Of this
season's picks, the quarter the pre-season projection rated worst value returned 0.40 of their price in worth over
GW1-13, against the league's 0.77."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from kbp.records import Row

CAPS: Final = {"D": 5, "M": 5, "F": 3}  # most starters a line may have (wire_board.MAXPOS)
OUTFIELD: Final = 10
TIERS: Final = (5, 25, 75, 150, 300)  # upper edges of the price bands; the last band is everything above
SWITCH: Final = 40.0  # expected prices above this use the linear fit
BUFFER: Final = 1.10  # what winning a player costs over his expected price, for the squad
KEEPERS: Final = 2  # keepers in the squad: one starts, one covers
STARS: Final = 3  # the dearest expected players whose cost to the squad is shown
POS: Final = ("G", "D", "M", "F")

type Points = Mapping[str, tuple[str, float]]  # pid -> (position, season points)


def _starters(points: Points, teams: int) -> set[str]:
    """The league's starting places filled with the best players the caps allow: a keeper and ten outfielders a team."""
    ranked = sorted(points, key=lambda pid: -points[pid][1])
    starters = [pid for pid in ranked if points[pid][0] == "G"][:teams]
    used = dict.fromkeys(CAPS, 0)
    for pid in ranked:
        pos = points[pid][0]
        if pos in CAPS and used[pos] < CAPS[pos] * teams and sum(used.values()) < OUTFIELD * teams:
            used[pos] += 1
            starters.append(pid)
    return set(starters)


def _best_left(points: Points, starters: set[str], pos: str) -> float:
    return max((pts for pid, (p, pts) in points.items() if p == pos and pid not in starters), default=0.0)


def worth(points: Points, teams: int, money: float) -> tuple[dict[str, float], dict[str, float]]:
    """({pid: worth in dollars}, {position: replacement points}) for one season's points."""
    starters = _starters(points, teams)
    repl = {p: _best_left(points, starters, p) for p in POS}
    above = {pid: max(points[pid][1] - repl[points[pid][0]], 0.0) for pid in starters}
    total = sum(above.values())
    return {pid: (v / total * money if total else 0.0) for pid, v in above.items()}, repl


def band(bid: float) -> str:
    """The price band a bid falls in: $1-5, $6-25, ..., $301+."""
    low = 1
    for top in TIERS:
        if bid <= top:
            return f"${low}-{top}"
        low = top + 1
    return f"${low}+"


BANDS: Final = tuple(band(t) for t in TIERS) + (band(TIERS[-1] + 1),)


def _ratio(picks: Sequence[Row]) -> float | None:
    paid = sum(p["bid"] for p in picks)
    return sum(p["value"] for p in picks) / paid if paid else None


def returns(picks: Sequence[Row]) -> Row:
    """How a draft's buys paid back, each {bid, pos, value} (value: worth plus the $1 any pick is worth): the
    average return, and each band's and position's return relative to it (above 1 beat the market)."""
    base = _ratio(picks) or 1.0
    rel = lambda group: r / base if (r := _ratio(group)) is not None else None  # noqa: E731
    return {
        "picks": len(picks),
        "base": round(base, 2),
        "bands": {b: rel([p for p in picks if band(p["bid"]) == b]) for b in BANDS},
        "pos": {pos: rel([p for p in picks if p["pos"] == pos]) for pos in POS},
    }


def _features(prev_worth: np.ndarray, last_price: np.ndarray, pos: Sequence[str], log: bool) -> np.ndarray:
    f = np.log1p if log else (lambda x: x)
    dummies = [np.array([p == q for p in pos], float) for q in ("D", "F", "G")]
    return np.column_stack([np.ones(len(pos)), f(prev_worth), f(last_price), *dummies])


def fit_market(examples: Sequence[Row]) -> Row:
    """The two price fits from bought players with a season before them, each {prev_worth, last_price, pos, bid}."""
    w = np.array([e["prev_worth"] for e in examples], float)
    p = np.array([e["last_price"] for e in examples], float)
    pos = [e["pos"] for e in examples]
    bid = np.array([e["bid"] for e in examples], float)
    log_beta = np.linalg.lstsq(_features(w, p, pos, log=True), np.log1p(bid), rcond=None)[0]
    lin_beta = np.linalg.lstsq(_features(w, p, pos, log=False), bid, rcond=None)[0]
    pred = expected({"log": log_beta.tolist(), "lin": lin_beta.tolist()}, w, p, pos)
    rank = lambda x: np.argsort(np.argsort(x))  # noqa: E731
    return {
        "log": log_beta.tolist(),
        "lin": lin_beta.tolist(),
        "examples": len(examples),
        "typical_miss": round(float(np.median(np.abs(pred - bid))), 1),
        "rank_corr": round(float(np.corrcoef(rank(pred), rank(bid))[0, 1]), 2),
    }


def expected(fit: Row, prev_worth: np.ndarray, last_price: np.ndarray, pos: Sequence[str]) -> np.ndarray:
    """Expected prices: the log fit, or the linear fit wherever it says more than SWITCH; never below $1."""
    log = np.expm1(_features(prev_worth, last_price, pos, log=True) @ np.array(fit["log"]))
    lin = _features(prev_worth, last_price, pos, log=False) @ np.array(fit["lin"])
    return np.maximum(1.0, np.round(np.where(lin >= SWITCH, lin, log)))


def _constraints(price: np.ndarray, pos: np.ndarray, forced: np.ndarray, budget: float, size: int) -> list[Row]:
    """The squad's rules, each {a: coefficients over (bought, starts), low, high}."""
    n = len(price)
    z, one, keeper = np.zeros(n), np.ones(n), (pos == "G") * 1.0
    rules = [
        (price, z, 0, budget), (one, z, size, size), (z, one, OUTFIELD + 1, OUTFIELD + 1),
        (z, keeper, 1, 1), (keeper, z, KEEPERS, KEEPERS),
        *((z, (pos == p) * 1.0, 0, cap) for p, cap in CAPS.items()),
        *((row, z, 1, 1) for row in np.eye(n)[forced]),
    ]  # fmt: skip
    return [{"a": np.concatenate([x, s]), "low": lo, "high": hi} for x, s, lo, hi in rules]


def squad(rows: Sequence[Row], budget: float, size: int, force: Sequence[str] = ()) -> Row | None:
    """The squad of `size` that buys the most projected XI points at expected prices plus BUFFER: a keeper and ten
    outfielders within the caps start, a second keeper covers, the rest is the cheapest depth. `force` buys players
    whatever they cost. None when no squad fits the purse."""
    n = len(rows)
    price = np.ceil(np.array([r["exp_price"] for r in rows]) * BUFFER)
    pts = np.array([r["points"] for r in rows])
    forced = np.array([r["pid"] in force for r in rows], bool)
    rules = _constraints(price, np.array([r["pos"] for r in rows]), forced, budget, size)
    res = milp(
        np.concatenate([-0.01 * pts, -pts]),
        constraints=[
            LinearConstraint(np.array([c["a"] for c in rules]), [c["low"] for c in rules], [c["high"] for c in rules]),
            LinearConstraint(np.hstack([-np.eye(n), np.eye(n)]), -np.inf, 0),  # start only a player bought
        ],
        integrality=np.ones(2 * n),
        bounds=Bounds(0, 1),
    )
    if res.x is None:
        return None
    bought, starts = res.x[:n] > 0.5, res.x[n:] > 0.5
    picks = [{**rows[i], "pay": float(price[i]), "starts": bool(starts[i])} for i in np.flatnonzero(bought).tolist()]
    picks.sort(key=lambda r: (not r["starts"], POS.index(r["pos"]), -r["points"]))
    return {"players": picks, "xi_points": round(float(pts[starts].sum()), 1), "spent": int(price[bought].sum())}


def next_label(season: str) -> str:
    """The season after `season`: 2026-27 -> 2027-28."""
    start = int(season[:4]) + 1
    return f"{start}-{(start + 1) % 100:02d}"


def _money(picks: Sequence[Row]) -> float:
    """A draft's money for points: what it spent beyond the $1 every pick costs."""
    return sum(p["bid"] for p in picks) - len(picks)


def _drafted(drafts: Sequence[Row], season: str) -> list[Row]:
    return [d for d in drafts if d["season"] == season]


def history(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int) -> list[Row]:
    """Each draft's returns (`returns`), priced on the points its season scored (this season: so far)."""
    out = []
    for s, pts in seasons.items():
        if picks := _drafted(drafts, s):
            w = worth(pts, teams, _money(picks))[0]
            out.append({"season": s, **returns([{**d, "value": w.get(d["pid"], 0.0) + 1} for d in picks])})
    return out


def examples(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int) -> list[Row]:
    """Every bought player of a draft with a season before it, with what the bidders could see."""
    out = []
    order = sorted(seasons)
    for prev, s in zip(order, order[1:], strict=False):
        before = {d["pid"]: d["bid"] for d in _drafted(drafts, prev)}
        if picks := _drafted(drafts, s):
            w = worth(seasons[prev], teams, _money(picks))[0]
            out += [{"prev_worth": w.get(d["pid"], 0.0), "last_price": before.get(d["pid"], 0.0), "pos": d["pos"],
                     "bid": d["bid"]} for d in picks]  # fmt: skip
    return out


def _seen(live: Mapping[str, Row], current: Mapping[str, Row], teams: int, money: float, weeks: int) -> dict:
    """Each player's worth on what the bidders will see: this season's points so far plus the projection's rate over
    the `weeks` left."""
    final = {pid: (p["pos"], current.get(pid, {}).get("pts", 0.0) + p["ppg"] * p["avail"] * weeks)
             for pid, p in live.items()}  # fmt: skip
    return worth(final, teams, money)[0]


def _row(pid: str, p: Row, value: float, cost: float, paid: Row | None) -> Row:
    return {
        "pid": pid, "name": p["name"], "team": p["team"], "pos": p["pos"], "points": p["points"], "ppg": p["ppg"],
        "avail": p["avail"], "worth": value, "walk_away": max(1, round(value)), "exp_price": cost,
        "edge": round(value - cost, 1), "last_price": paid["bid"] if paid else None,
        "last_owner": paid["manager"] if paid else None,
    }  # fmt: skip


def players(projected: Mapping[str, Row], current: Mapping[str, Row], last: Sequence[Row], fit: Row, teams: int,
            money: float, weeks_left: int) -> tuple[list[Row], dict[str, float]]:  # fmt: skip
    """Every projected player priced for next season, best edge first, and each position's replacement points."""
    live = {pid: p for pid, p in projected.items() if p["points"] > 0}
    nxt, repl = worth({pid: (p["pos"], p["points"]) for pid, p in live.items()}, teams, money)
    seen = _seen(live, current, teams, money, weeks_left)
    paid = {d["pid"]: d for d in last}
    pids = list(live)
    price = expected(fit, np.array([seen.get(p, 0.0) for p in pids]),
                     np.array([paid[p]["bid"] if p in paid else 0.0 for p in pids]), [live[p]["pos"] for p in pids])  # fmt: skip
    rows = [_row(pid, live[pid], round(nxt.get(pid, 0.0), 1), float(c), paid.get(pid))
            for pid, c in zip(pids, price, strict=True)]  # fmt: skip
    return sorted(rows, key=lambda r: -r["edge"]), repl


POOL: Final = 250  # the most projected players the squad is chosen from (the rest cannot start)
SHOWN: Final = 150  # rows in the price list


def _stars(pool: Sequence[Row], budget: float, size: int) -> list[Row]:
    """The STARS dearest expected players, each with the best XI a squad built around him reaches."""
    out = []
    for r in sorted(pool, key=lambda r: -r["exp_price"])[:STARS]:
        forced = squad(pool, budget, size, force=[r["pid"]])
        out.append({**r, "xi_points": forced["xi_points"] if forced else None})
    return out


def _shown(rows: Sequence[Row]) -> list[Row]:
    """The price list: everyone worth a dollar or expected to go for SWITCH / 2 or more, at most SHOWN of them."""
    return [r for r in rows if r["worth"] > 0 or r["exp_price"] >= SWITCH / 2][:SHOWN]


def _size(picks: Sequence[Row]) -> int:
    """The squad size: the most players any manager bought in the draft."""
    return max(sum(1 for d in picks if d["manager"] == m) for m in {d["manager"] for d in picks})


def board(drafts: Sequence[Row], seasons: Mapping[str, Points], projection: Row | None, current: Mapping[str, Row],
          season: str, teams: int, budget: float) -> Row | None:  # fmt: skip
    """The auction price board for next season, or None without the projection, this season's draft or a draft with
    a season before it to fit prices on."""
    ex = examples(drafts, seasons, teams)
    last = _drafted(drafts, season)
    if not projection or not ex or not last:
        return None
    fit = fit_market(ex)
    money = float(np.mean([_money(_drafted(drafts, s)) for s in {d["season"] for d in drafts}]))
    rows, repl = players(projection["players"], current, last, fit, teams, money,
                         projection["season_gws"] - projection["through_gw"])  # fmt: skip
    size = _size(last)
    pool = sorted(rows, key=lambda r: -r["points"])[:POOL]
    return {
        "season": next_label(season), "through_gw": projection["through_gw"], "teams": teams, "budget": budget,
        "size": size, "money": round(money), "replacement": {p: round(v) for p, v in repl.items()},
        "history": history(drafts, seasons, teams), "market": {k: fit[k] for k in ("examples", "typical_miss", "rank_corr")},
        "players": _shown(rows),
        "squad": squad(pool, budget, size), "stars": _stars(pool, budget, size), "buffer": BUFFER,
        "bands": list(BANDS),
    }  # fmt: skip
