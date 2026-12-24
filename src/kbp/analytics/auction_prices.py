"""Next season's auction prices: what each player is worth, what this league will likely pay for him, the walk-away
bid, and the best squad the purse buys. Rebuilt on every pull from the live projection (kbp.analytics.projection).

Worth is points above replacement under the lineup caps (one keeper and ten outfielders, at most 5 defenders,
5 midfielders and 3 forwards): the league's starting places are filled with the best projected players the caps
allow, each position's replacement is the best player left over, and the league's auction money beyond $1 a pick is
shared among the starters by how far each is above his replacement. That is what a finished season was worth. For the
season to come the walk-away bid is the fair price of kbp.analytics.auction_fair, which counts how far past projections
missed: paying more buys fewer points than the same dollars buy elsewhere.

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

from kbp.analytics import auction_curves, auction_fair, auction_late, projection
from kbp.records import Row

CAPS: Final = {"D": 5, "M": 5, "F": 3}  # most starters a line may have (wire_board.MAXPOS)
OUTFIELD: Final = 10
TIERS: Final = (5, 25, 75, 150, 300)  # upper edges of the price bands; the last band is everything above
SWITCH: Final = 40.0  # expected prices above this use the linear fit
BUFFER: Final = 1.10  # what winning a player costs over his expected price, for the squad
MIN_WEEKS: Final = 8  # weeks this season needs before it can test last summer's projection
KEEPERS: Final = 2  # keepers in the squad: one starts, one covers
KEEPERS_SHOWN: Final = 10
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


def _known_before(drafts: Sequence[Row], seasons: Mapping[str, Points], season: str, teams: int) -> tuple[dict, dict] | None:  # fmt: skip
    """What the bidders of `season` could see: ({pid: worth the season before}, {pid: price in the draft before}), or
    None without a season before it or a draft to share its money."""
    earlier = [s for s in seasons if s < season]
    picks = _drafted(drafts, season)
    if not earlier or not picks:
        return None
    prev = max(earlier)
    return worth(seasons[prev], teams, _money(picks))[0], {d["pid"]: d["bid"] for d in _drafted(drafts, prev)}


def examples(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int) -> list[Row]:
    """Every bought player of a draft with a season before it, with what the bidders could see."""
    out = []
    for s in sorted(seasons):
        if known := _known_before(drafts, seasons, s, teams):
            value, price = known
            out += [{"season": s, "prev_worth": value.get(d["pid"], 0.0), "last_price": price.get(d["pid"], 0.0),
                     "pos": d["pos"], "bid": d["bid"]} for d in _drafted(drafts, s)]  # fmt: skip
    return out


def _seen(live: Mapping[str, Row], current: Mapping[str, Row], teams: int, money: float, weeks: int) -> dict:
    """Each player's worth on what the bidders will see: this season's points so far plus the projection's rate over
    the `weeks` left."""
    final = {pid: (p["pos"], current.get(pid, {}).get("pts", 0.0) + p["ppg"] * p["avail"] * weeks)
             for pid, p in live.items()}  # fmt: skip
    return worth(final, teams, money)[0]


def _row(pid: str, p: Row, value: float, chance: float, cost: float, paid: Row | None) -> Row:
    return {
        "pid": pid, "name": p["name"], "team": p["team"], "pos": p["pos"], "points": p["points"], "ppg": p["ppg"],
        "avail": p["avail"], "note": p.get("note"), "worth": value, "odds": round(chance, 2), "walk_away": max(1, round(value)), "exp_price": cost,
        "edge": round(value - cost, 1), "last_price": paid["bid"] if paid else None,
        "last_owner": paid["manager"] if paid else None,
    }  # fmt: skip


def _margins(points: Points, repl: Mapping[str, float]) -> dict[str, float]:
    return {pid: pts - repl[pos] for pid, (pos, pts) in points.items()}


def _before(lines: Sequence[tuple[str, Mapping[str, Row], int]], i: int, teams: int) -> dict[str, Row]:
    """{pid: {pos, avail, margin}} as the projection would have put it before season `i` of `lines`, from the seasons before it."""
    prev = {pid: {"name": pid, "team": "", **v} for pid, v in lines[i - 1][1].items()}
    older = [past for _, past, _ in reversed(lines[: i - 1])]
    said = projection.project(prev, older, projection.PAST_WEEKS, projection.PAST_WEEKS)
    points = {pid: (p["pos"], p["points"]) for pid, p in said.items() if pid in lines[i][1] and p["points"] > 0}
    margins = _margins(points, worth(points, teams, 0.0)[1])
    return {pid: {"pos": said[pid]["pos"], "avail": said[pid]["avail"], "margin": m} for pid, m in margins.items()}


def past_cases(drafts: Sequence[Row], lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int) -> dict[str, Row]:  # fmt: skip
    """{season: {cases, money, picks}} for auction_fair: every player projected before a draft, against how he
    finished. `lines` is (season, its player lines, weeks played), oldest first; a season under MIN_WEEKS is left out,
    and one still going is scored at its pace so far."""
    out = {}
    for i in range(1, len(lines)):
        season, now, weeks = lines[i]
        picks = _drafted(drafts, season)
        if weeks < MIN_WEEKS or not picks:
            continue
        final = {pid: (v["pos"], v["pts"] / weeks * projection.PAST_WEEKS) for pid, v in now.items()}
        value, repl = worth(final, teams, _money(picks))
        finish, bid = _margins(final, repl), {d["pid"]: d["bid"] for d in picks}
        cases = [{"pid": pid, **c, "finish": finish[pid], "worth": value.get(pid, 0.0), "bid": bid.get(pid, 0.0)}
                 for pid, c in _before(lines, i, teams).items()]  # fmt: skip
        out[season] = {"cases": cases, "money": _money(picks), "picks": len(picks)}
    return out


def players(projected: Mapping[str, Row], current: Mapping[str, Row], last: Sequence[Row], fit: Row, model: Row,
            teams: int, money: float, weeks_left: int) -> tuple[list[Row], dict[str, float]]:  # fmt: skip
    """Every projected player priced for next season, best edge first, and each position's replacement points."""
    live = {pid: p for pid, p in projected.items() if p["points"] > 0}
    points = {pid: (p["pos"], p["points"]) for pid, p in live.items()}
    repl = worth(points, teams, money)[1]
    margins = _margins(points, repl)
    fair = auction_fair.prices(margins, model, money, len(last))
    seen = _seen(live, current, teams, money, weeks_left)
    paid = {d["pid"]: d for d in last}
    pids = list(live)
    price = expected(fit, np.array([seen.get(p, 0.0) for p in pids]),
                     np.array([paid[p]["bid"] if p in paid else 0.0 for p in pids]), [live[p]["pos"] for p in pids])  # fmt: skip
    rows = [_row(pid, live[pid], round(fair.get(pid, 0.0), 1), auction_fair.odds(margins[pid], model), float(c),
                 paid.get(pid)) for pid, c in zip(pids, price, strict=True)]  # fmt: skip
    return sorted(rows, key=lambda r: -r["edge"]), repl


POOL: Final = 250  # the most projected players the squad is chosen from (the rest cannot start)
SHOWN: Final = 150  # rows in the price list


NEW_EXAMPLES: Final = 8  # the newcomers who returned the most, listed
CHEAP: Final = 25  # newcomers at or under this price against those over it


def _played(points: Points) -> set[str]:
    return {pid for pid, (_, pts) in points.items() if pts}


def _valued(picks: Sequence[Row], w: Mapping[str, float]) -> list[Row]:
    """Each pick with its worth and its value (worth plus the $1 any pick is worth)."""
    return [{**d, "value": w.get(d["pid"], 0.0) + 1, "worth": w.get(d["pid"], 0.0)} for d in picks]


def _newcomer_season(drafts: Sequence[Row], seasons: Mapping[str, Points], prev: str, s: str, teams: int) -> Row | None:
    """One draft's newcomers (no points the season before): what the ones bought cost and returned, against the
    draft's average return, and how many of the season's starters were newcomers."""
    picks = _drafted(drafts, s)
    if not picks:
        return None
    seen = _played(seasons[prev])
    w = worth(seasons[s], teams, _money(picks))[0]
    valued = _valued(picks, w)
    new = [d for d in valued if d["pid"] not in seen]
    base = _ratio(valued) or 1.0
    found = {pid for pid, v in w.items() if v > 0} - seen
    bought = {d["pid"] for d in picks}
    return {
        "season": s, "bought": len(new), "paid": sum(d["bid"] for d in new), "rel": _rel(new, base),
        "starters": len(w), "new_starters": len(found), "new_starters_bought": len(bought.intersection(found)),
        "picks": new, "all": valued,
    }  # fmt: skip


def _rel(picks: Sequence[Row], base: float) -> float | None:
    ratio = _ratio(picks)
    return ratio / base if ratio is not None else None


def _by_pos(picks: Sequence[Row]) -> dict[str, Row]:
    out = {}
    for pos in POS:
        group = [d for d in picks if d["pos"] == pos]
        if group:
            out[pos] = {
                "n": len(group),
                "paid": round(float(np.mean([d["bid"] for d in group])), 1),
                "value": round(float(np.mean([d["value"] for d in group])), 1),
                "paid_off": round(sum(d["value"] >= d["bid"] for d in group) / len(group), 2),
            }
    return out


def _by_price(picks: Sequence[Row]) -> list[Row]:
    """Newcomers at or under CHEAP dollars against the dearer ones: count, spend, and worth returned per dollar."""
    out = []
    for label, group in ((f"$1-{CHEAP}", [d for d in picks if d["bid"] <= CHEAP]),
                         (f"${CHEAP + 1}+", [d for d in picks if d["bid"] > CHEAP])):  # fmt: skip
        if group:
            out.append(
                {
                    "band": label,
                    "n": len(group),
                    "paid": sum(d["bid"] for d in group),
                    "per_dollar": round(_ratio(group) or 0.0, 2),
                }
            )
    return out


def _best(picks: Sequence[Row], names: Mapping[str, str]) -> list[Row]:
    """The newcomers whose worth beat their price by the most."""
    best = sorted((d for d in picks if d["value"] > d["bid"]), key=lambda d: -(d["value"] - d["bid"]))[:NEW_EXAMPLES]
    return [{"season": d["season"], "name": names.get(d["pid"], d["pid"]), "pos": d["pos"], "club": d["club"],
             "bid": d["bid"], "worth": round(d["worth"]), "manager": d["manager"]} for d in best]  # fmt: skip


def _flat(rows: Sequence[Row], key: str) -> list[Row]:
    """Every season's `key` picks in one list, each marked with its season."""
    return [{**d, "season": r["season"]} for r in rows for d in r[key]]


def _per_dollar(picks: Sequence[Row]) -> float:
    return round(_ratio(picks) or 0.0, 2)


def _shown_season(r: Row) -> Row:
    return {k: v for k, v in r.items() if k not in ("picks", "all")}


def newcomers(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int, names: Mapping[str, str]) -> Row | None:
    """Players new to the league (no points the season before: signings, promoted clubs) in every draft that has a
    season before it. The projection cannot price them, having no games to project from; this is what the league's
    newcomers have cost and been worth. None without such a draft."""
    order = sorted(seasons)
    found = (_newcomer_season(drafts, seasons, prev, s, teams) for prev, s in zip(order, order[1:], strict=False))
    rows = [r for r in found if r]
    if not rows:
        return None
    picks = _flat(rows, "picks")
    return {
        "seasons": [_shown_season(r) for r in rows],
        "pos": _by_pos(picks),
        "price": _by_price(picks),
        "all_per_dollar": _per_dollar(_flat(rows, "all")),
        "best": _best(picks, names),
    }  # fmt: skip


def _stars(pool: Sequence[Row], budget: float, size: int) -> list[Row]:
    """The STARS dearest expected players, each with the best XI a squad built around him reaches."""
    out = []
    for r in sorted(pool, key=lambda r: -r["exp_price"])[:STARS]:
        forced = squad(pool, budget, size, force=[r["pid"]])
        out.append({**r, "xi_points": forced["xi_points"] if forced else None})
    return out


def _shown(rows: Sequence[Row]) -> list[Row]:
    """The outfield price list, best edge first: the SHOWN players with the highest walk-away bid or expected price."""
    outfield = [r for r in rows if r["pos"] != "G"]
    dear = sorted(outfield, key=lambda r: -max(r["worth"], r["exp_price"]))[:SHOWN]
    return sorted(dear, key=lambda r: -r["edge"])


def _keepers(rows: Sequence[Row]) -> list[Row]:
    """The KEEPERS_SHOWN best projected keepers. A team starts one, so an edge on a second is worth nothing."""
    return sorted((r for r in rows if r["pos"] == "G"), key=lambda r: -r["points"])[:KEEPERS_SHOWN]


def _size(picks: Sequence[Row]) -> int:
    """The squad size: the most players any manager bought in the draft."""
    return max(sum(1 for d in picks if d["manager"] == m) for m in {d["manager"] for d in picks})


def _learned(drafts: Sequence[Row], lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int) -> tuple[dict, Row | None]:  # fmt: skip
    """(the past cases, the line fitted on all of them)."""
    tests = past_cases(drafts, lines, teams)
    return tests, auction_fair.fit([c for t in tests.values() for c in t["cases"]])


def _listed_before(t: Row, others: Sequence[Row], market: Sequence[Row], known: Sequence[dict]) -> list[str]:
    """The late targets a past draft `t` would have had, priced from the `others` and their `market` examples."""
    model = auction_fair.fit([c for o in others for c in o["cases"]])
    if not model:  # no other draft to learn from
        return []
    cases = t["cases"]
    worth_then, price_then = (np.array([k.get(c["pid"], 0.0) for c in cases]) for k in known)
    price = expected(fit_market(market), worth_then, price_then, [c["pos"] for c in cases]).tolist()
    fair = auction_fair.prices({c["pid"]: c["margin"] for c in cases}, model, t["money"], t["picks"])
    rows = [{**c, "exp_price": p, "edge": fair.get(c["pid"], 0.0) - p} for c, p in zip(cases, price, strict=True)]
    return [r["pid"] for r in auction_late.targets(rows, auction_late.LISTED)]


def _cheap(drafts: Sequence[Row], season: str) -> list[str]:
    return [d["pid"] for d in _drafted(drafts, season) if d["bid"] <= auction_late.CHEAP]


def _late_record(drafts: Sequence[Row], seasons: Mapping[str, Points], tests: Mapping[str, Row], ex: Sequence[Row],
                 teams: int) -> list[Row]:  # fmt: skip
    """The late-targets list each past draft would have had, against every cheap buy of that draft: what each group
    came to."""
    out = []
    came = lambda pids, value: auction_late.summary([value.get(p, 0.0) for p in pids])  # noqa: E731
    for season, t in tests.items():
        others = [o for s, o in tests.items() if s != season]
        known = _known_before(drafts, seasons, season, teams)
        listed = _listed_before(t, others, [e for e in ex if e["season"] != season], known) if known else []
        if listed:
            value = worth(seasons[season], teams, t["money"])[0]
            cheap = _cheap(drafts, season)
            out.append({"season": season, "listed": came(listed, value), "cheap": came(cheap, value)})
    return out


def _worths(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int) -> dict[str, dict[str, float]]:
    """Each drafted season's {pid: worth in dollars}."""
    return {s: worth(pts, teams, _money(picks))[0] for s, pts in seasons.items() if (picks := _drafted(drafts, s))}


def _story(rows: Sequence[Row], drafts: Sequence[Row], worths: Mapping[str, Mapping[str, float]], names: Mapping[str, str],
           teams: int, size: int, budget: float, user: str) -> Row:  # fmt: skip
    """What past drafts say about this one: `curves` (kbp.analytics.auction_curves) and `late`, the plan for the end
    of the auction with next season's targets and what the live coach needs."""
    curves = auction_curves.board(drafts, worths, names, rows)
    usual = auction_curves.usual(curves["curves"], teams * size) if curves else []
    late = {
        "targets": auction_late.targets(rows, auction_late.LISTED), "hit": auction_late.HIT,
        "coach": auction_late.coach(rows, teams, size, budget, usual),
        "history": auction_late.history(drafts, worths, size, budget, user),
    }  # fmt: skip
    return {"curves": curves, "late": late}


def _usual_money(drafts: Sequence[Row]) -> float:
    return float(np.mean([_money(_drafted(drafts, s)) for s in {d["season"] for d in drafts}]))


def board(drafts: Sequence[Row], seasons: Mapping[str, Points], ahead: Row | None, current: Mapping[str, Row],
          past: Sequence[tuple[str, Mapping[str, Row]]], season: str, teams: int, budget: float,
          user: str) -> Row | None:  # fmt: skip
    """The auction price board for next season, or None without the projection, this season's draft or a draft with
    a season before it to fit prices on. `ahead` is the projection board; `past` the finished seasons' player lines,
    oldest first."""
    ex = examples(drafts, seasons, teams)
    last = _drafted(drafts, season)
    if not ahead or not ex or not last:
        return None
    lines = [(s, v, projection.PAST_WEEKS) for s, v in past] + [(season, current, ahead["through_gw"])]
    tests, model = _learned(drafts, lines, teams)
    if model is None:
        return None
    fit = fit_market(ex)
    money = _usual_money(drafts)
    rows, repl = players(ahead["players"], current, last, fit, model, teams, money,
                         ahead["season_gws"] - ahead["through_gw"])  # fmt: skip
    size = _size(last)
    pool = sorted(rows, key=lambda r: -r["points"])[:POOL]
    names = {pid: p["name"] for pid, p in ahead["players"].items()}
    story = _story(rows, drafts, _worths(drafts, seasons, teams), names, teams, size, budget, user)
    story["late"]["record"] = _late_record(drafts, seasons, tests, ex, teams)
    return {
        **story,
        "season": next_label(season), "through_gw": ahead["through_gw"], "teams": teams, "budget": budget,
        "size": size, "money": round(money), "replacement": {p: round(v) for p, v in repl.items()},
        "history": history(drafts, seasons, teams), "market": {k: fit[k] for k in ("examples", "typical_miss", "rank_corr")},
        "players": _shown(rows), "keepers": _keepers(rows), "model": model, "tested": auction_fair.tested(tests),
        "squad": squad(pool, budget, size), "stars": _stars(pool, budget, size), "buffer": BUFFER,
        "bands": list(BANDS),
        "newcomers": newcomers(drafts, seasons, teams, names),
    }  # fmt: skip
