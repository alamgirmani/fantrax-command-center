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

from kbp.analytics import auction_curves, auction_fair, auction_going, auction_late, projection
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


def _gave(picks: Sequence[Row]) -> Row | None:
    """What a set of buys, each {bid, weekly}, cost and gave on average in points a week. None without any."""
    if not picks:
        return None
    paid, points = (float(np.mean([p[k] for p in picks])) for k in ("bid", "weekly"))
    return {"n": len(picks), "paid": paid, "points": points}


def returns(picks: Sequence[Row]) -> Row:
    """What a draft's buys gave, each {bid, pos, weekly}: every one, and by price band and position."""
    return {
        "picks": len(picks),
        "all": _gave(picks),
        "bands": {b: _gave([p for p in picks if band(p["bid"]) == b]) for b in BANDS},
        "pos": {pos: _gave([p for p in picks if p["pos"] == pos]) for pos in POS},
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


def _with_points(picks: Sequence[Row], weekly: Mapping[str, float]) -> list[Row]:
    return [{**d, "weekly": weekly.get(d["pid"], 0.0)} for d in picks]


def history(drafts: Sequence[Row], weekly: Mapping[str, Mapping[str, float]]) -> list[Row]:
    """What each draft's buys gave (`returns`), this season so far."""
    return [{"season": s, **returns(_with_points(p, pts))} for s, pts in weekly.items() if (p := _drafted(drafts, s))]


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


FLOP: Final = 40  # a price at or over this, for a season worth nothing, makes a player a flop


def flopped(last_price: float, prev_worth: float) -> bool:
    """Whether a player cost real money at the last auction and was worth nothing: the room may drop him."""
    return last_price >= FLOP and prev_worth <= 0


def _row(pid: str, p: Row, chance: float, cost: float, paid: Row | None, seen: float) -> Row:
    return {
        "pid": pid, "name": p["name"], "team": p["team"], "pos": p["pos"], "points": p["points"], "ppg": p["ppg"],
        "avail": p["avail"], "note": p.get("note"), "odds": round(chance, 2), "exp_price": cost,
        "flop": flopped(paid["bid"] if paid else 0.0, seen), "last_price": paid["bid"] if paid else None,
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
        cases = [{"pid": pid, **c, "finish": finish[pid], "worth": value.get(pid, 0.0), "weekly": final[pid][1] / projection.PAST_WEEKS,
                  "bid": bid.get(pid, 0.0)}
                 for pid, c in _before(lines, i, teams).items()]  # fmt: skip
        out[season] = {"cases": cases, "money": _money(picks), "picks": len(picks)}
    return out


def _climbed(rows: Sequence[Row], value: Mapping[str, float], curve: Row) -> list[Row]:
    """The players with their prices from the ladder `curve` of the draft before: `fair`, the rung of each one's place
    in our projection, and `rung`, that of the `place` the room gives him, where his going price starts."""
    fair = auction_going.rungs(auction_going.places(value), curve)
    place = auction_going.room_places({r["pid"]: r["exp_price"] for r in rows}, value)
    rung = auction_going.rungs(place, curve)
    return [{**r, "value": value[p], "fair": fair[p], "place": place[p], "rung": rung[p], "walk_away": max(1, round(fair[p])),
             "edge": round(fair[p] - r["exp_price"], 1)} for r in rows if (p := r["pid"])]  # fmt: skip


def players(projected: Mapping[str, Row], current: Mapping[str, Row], last: Sequence[Row], fit: Row, model: Row,
            teams: int, money: float, weeks_left: int, curve: Row) -> tuple[list[Row], dict[str, float]]:  # fmt: skip
    """Every projected player priced for next season, best edge first, and each position's replacement points."""
    live = {pid: p for pid, p in projected.items() if p["points"] > 0}
    points = {pid: (p["pos"], p["points"]) for pid, p in live.items()}
    repl = worth(points, teams, money)[1]
    margins = _margins(points, repl)
    value = dict(zip(margins, auction_fair.upside(list(margins.values()), model).tolist(), strict=True))
    seen = _seen(live, current, teams, money, weeks_left)
    paid = {d["pid"]: d for d in last}
    pids = list(live)
    price = expected(fit, np.array([seen.get(p, 0.0) for p in pids]),
                     np.array([paid[p]["bid"] if p in paid else 0.0 for p in pids]), [live[p]["pos"] for p in pids])  # fmt: skip
    rows = [_row(pid, live[pid], auction_fair.odds(margins[pid], model), float(c), paid.get(pid), seen.get(pid, 0.0))
            for pid, c in zip(pids, price, strict=True)]  # fmt: skip
    return sorted(_climbed(rows, value, curve), key=lambda r: -r["edge"]), repl


POOL: Final = 250  # the most projected players the squad is chosen from (the rest cannot start)
SHOWN: Final = 150  # rows in the price list


NEW_EXAMPLES: Final = 8  # the newcomers who returned the most, listed
CHEAP: Final = 25  # newcomers at or under this price against those over it


def _played(points: Points) -> set[str]:
    return {pid for pid, (_, pts) in points.items() if pts}


def _newcomer_season(drafts: Sequence[Row], seasons: Mapping[str, Points], prev: str, s: str, teams: int,
                     weekly: Mapping[str, float]) -> Row | None:  # fmt: skip
    """One draft's newcomers (no points the season before): what the ones bought cost and gave, and how many of the
    season's starters were newcomers."""
    picks = _drafted(drafts, s)
    if not picks:
        return None
    seen = _played(seasons[prev])
    w = worth(seasons[s], teams, _money(picks))[0]
    every = _with_points(picks, weekly)
    new = [d for d in every if d["pid"] not in seen]
    found = {pid for pid, v in w.items() if v > 0} - seen
    bought = {d["pid"] for d in picks}
    return {
        "season": s, "bought": len(new), "paid": sum(d["bid"] for d in new), "gave": _gave(new),
        "starters": len(w), "new_starters": len(found), "new_starters_bought": len(bought.intersection(found)),
        "picks": new, "all": every,
    }  # fmt: skip


def _by_pos(picks: Sequence[Row]) -> dict[str, Row]:
    found = {pos: _gave([d for d in picks if d["pos"] == pos]) for pos in POS}
    return {pos: g for pos, g in found.items() if g}


def _by_price(picks: Sequence[Row]) -> list[Row]:
    """Newcomers at or under CHEAP dollars against the dearer ones: how many, what they cost and what they gave."""
    bands = ((f"$1-{CHEAP}", [d for d in picks if d["bid"] <= CHEAP]), (f"${CHEAP + 1}+", [d for d in picks if d["bid"] > CHEAP]))  # fmt: skip
    return [{"band": label, **g} for label, group in bands if (g := _gave(group))]


def _best(picks: Sequence[Row], names: Mapping[str, str]) -> list[Row]:
    """The cheap newcomers who gave the most points."""
    best = sorted((d for d in picks if d["bid"] <= CHEAP and d["weekly"] > 0), key=lambda d: -d["weekly"])[
        :NEW_EXAMPLES
    ]
    return [{**{k: d[k] for k in ("season", "pos", "club", "bid", "weekly", "manager")},
             "name": names.get(d["pid"], d["pid"])} for d in best]  # fmt: skip


def _flat(rows: Sequence[Row], key: str) -> list[Row]:
    """Every season's `key` picks in one list, each marked with its season."""
    return [{**d, "season": r["season"]} for r in rows for d in r[key]]


def _shown_season(r: Row) -> Row:
    return {k: v for k, v in r.items() if k not in ("picks", "all")}


def newcomers(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int, names: Mapping[str, str],
              weekly: Mapping[str, Mapping[str, float]]) -> Row | None:  # fmt: skip
    """Players new to the league (no points the season before: signings, promoted clubs) in every draft that has a
    season before it. The projection cannot price them, having no games to project from; this is what the league's
    newcomers have cost and given. None without such a draft."""
    order = sorted(seasons)
    found = (
        _newcomer_season(drafts, seasons, prev, s, teams, weekly.get(s, {}))
        for prev, s in zip(order, order[1:], strict=False)
    )
    rows = [r for r in found if r]
    if not rows:
        return None
    picks = _flat(rows, "picks")
    return {
        "seasons": [_shown_season(r) for r in rows],
        "pos": _by_pos(picks),
        "price": _by_price(picks),
        "all": _gave(_flat(rows, "all")),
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
    dear = sorted(outfield, key=lambda r: -max(r["fair"], r["exp_price"]))[:SHOWN]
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


def _as_known(cases: Sequence[Row], known: tuple[dict, dict], market: Row) -> list[Row]:
    """Past cases with the price to expect from what the bidders could see (`known`: worth, last price)."""
    was, paid = ([k.get(c["pid"], 0.0) for c in cases] for k in known)
    price = expected(market, np.array(was), np.array(paid), [c["pos"] for c in cases]).tolist()
    return [{**c, "exp_price": p, "flop": flopped(last, w)} for c, p, w, last in zip(cases, price, was, paid, strict=True)]  # fmt: skip


def _learned_elsewhere(tests: Mapping[str, Row], ex: Sequence[Row], season: str) -> tuple[Row | None, list[Row]]:
    """(how projections come out, the examples of what the room pays), from every draft but the one of `season`."""
    cases = [c for s, o in tests.items() if s != season for c in o["cases"]]
    return auction_fair.fit(cases), [e for e in ex if e["season"] != season]


def before_draft(drafts: Sequence[Row], seasons: Mapping[str, Points], tests: Mapping[str, Row], ex: Sequence[Row],
                 season: str, teams: int) -> list[Row]:  # fmt: skip
    """The players of a past draft as they could have been priced before it: each case of `past_cases` with its
    expected price and whether he had `flop`ped, learning from the other drafts only, and his prices on the ladder of
    the draft before (`_climbed`). Empty without another draft to learn from or one before it."""
    known = _known_before(drafts, seasons, season, teams)
    model, market = _learned_elsewhere(tests, ex, season)
    curve = auction_going.ladder(list(known[1].values())) if known else None
    if known is None or model is None or curve is None:
        return []
    rows = _as_known(tests[season]["cases"], known, fit_market(market))
    value = auction_fair.upside([r["margin"] for r in rows], model).tolist()
    return _climbed(rows, dict(zip([r["pid"] for r in rows], value, strict=True)), curve)


def _cheap(drafts: Sequence[Row], season: str) -> list[str]:
    return [d["pid"] for d in _drafted(drafts, season) if d["bid"] <= auction_late.CHEAP]


def _late_record(drafts: Sequence[Row], before: Mapping[str, Sequence[Row]], weekly: Mapping[str, Mapping[str, float]]) -> list[Row]:  # fmt: skip
    """The late-targets list each past draft would have had, against every cheap buy of that draft: the points a week
    each group gave."""
    came = lambda pids, points: auction_late.summary([points.get(p, 0.0) for p in pids])  # noqa: E731
    return [{
        "season": season,
        "listed": came([r["pid"] for r in auction_late.targets(rows, auction_late.LISTED)], weekly[season]),
        "cheap": came(_cheap(drafts, season), weekly[season]),
    } for season, rows in before.items()]  # fmt: skip


def _weekly(drafts: Sequence[Row], seasons: Mapping[str, Points], season: str, weeks: int) -> dict[str, dict[str, float]]:  # fmt: skip
    """Each drafted season's {pid: points a week}; `season` is the one still going, `weeks` gameweeks in."""
    played = {s: weeks if s == season else projection.PAST_WEEKS for s in seasons if _drafted(drafts, s)}
    return {s: {pid: pts / n for pid, (_, pts) in seasons[s].items()} for s, n in played.items()}


def _story(rows: Sequence[Row], drafts: Sequence[Row], weekly: Mapping[str, Mapping[str, float]], names: Mapping[str, str],
           teams: int, size: int, budget: float, user: str) -> Row:  # fmt: skip
    """What past drafts say about this one: `curves` (kbp.analytics.auction_curves) and `late`, the plan for the end
    of the auction with next season's targets and what the live coach needs."""
    curves = auction_curves.board(drafts, weekly, names, rows)
    usual = auction_curves.usual(curves["curves"], teams * size) if curves else []
    late = {
        "targets": auction_late.targets(rows, auction_late.LISTED), "hit": auction_late.STAR,
        "coach": auction_late.coach(rows, teams, size, budget, usual),
        "history": auction_late.history(drafts, weekly, size, budget, user),
    }  # fmt: skip
    return {"curves": curves, "late": late}


def _usual_money(drafts: Sequence[Row]) -> float:
    return float(np.mean([_money(_drafted(drafts, s)) for s in {d["season"] for d in drafts}]))


def _before_each(drafts: Sequence[Row], seasons: Mapping[str, Points], tests: Mapping[str, Row], ex: Sequence[Row], teams: int) -> dict[str, list[Row]]:  # fmt: skip
    """`before_draft` for every past draft that has one."""
    rows = {s: before_draft(drafts, seasons, tests, ex, s, teams) for s in tests}
    return {s: r for s, r in rows.items() if r}


def priced(drafts: Sequence[Row], seasons: Mapping[str, Points], ahead: Row | None, current: Mapping[str, Row],
           past: Sequence[tuple[str, Mapping[str, Row]]], season: str, teams: int) -> Row | None:  # fmt: skip
    """Everything next season's prices rest on: the priced `rows`, each position's replacement points (`repl`), the
    `model` of how projections come out, the `fit` of what the room pays, the past cases (`tests`) and `examples`
    they were learned from, the `ladder` of the last draft's prices, each past draft's players as priced `before` it,
    and each season's points a week. None without the projection, this season's draft or a
    draft with a season before it to fit prices on."""
    ex = examples(drafts, seasons, teams)
    last = _drafted(drafts, season)
    if not ahead or not ex or not last:
        return None
    lines = [(s, v, projection.PAST_WEEKS) for s, v in past] + [(season, current, ahead["through_gw"])]
    tests, model = _learned(drafts, lines, teams)
    curve = auction_going.ladder([d["bid"] for d in last])
    if model is None or curve is None:
        return None
    fit, money = fit_market(ex), _usual_money(drafts)
    rows, repl = players(ahead["players"], current, last, fit, model, teams, money,
                         ahead["season_gws"] - ahead["through_gw"], curve)  # fmt: skip
    return {
        "before": _before_each(drafts, seasons, tests, ex, teams), "ladder": curve,
        "rows": rows, "repl": repl, "model": model, "fit": fit, "money": money, "tests": tests, "examples": ex,
        "size": _size(last), "weekly": _weekly(drafts, seasons, season, ahead["through_gw"]),
    }  # fmt: skip


def moments(drafts: Sequence[Row], season: str, known: Sequence[Row]) -> list[Row]:
    """Every sale of a past draft as it stood when he was named, from the players `known` before it."""
    place, rung, pos = ({r["pid"]: r[k] for r in known} for k in ("place", "rung", "pos"))
    return auction_going.moments(_drafted(drafts, season), place, rung, pos)


DEAREST: Final = 15  # players whose place in the running order is shown
FIRST: Final = 30  # and the opening picks the cheap ones are counted in


def _ladders(drafts: Sequence[Row]) -> list[Row]:
    """Each draft's prices from the dearest down, with the curve through them."""
    out = []
    for season in sorted({d["season"] for d in drafts}):
        picks = _drafted(drafts, season)
        bids = sorted((d["bid"] for d in picks), reverse=True)
        dear = sorted(picks, key=lambda d: -d["bid"])[:DEAREST]
        out.append({
            "season": season, "bids": bids, "curve": auction_going.ladder(bids),
            "named": float(np.mean([d["pick"] for d in dear])),  # when the dearest came up, on average
            "cheap": sum(d["bid"] <= auction_curves.DEAR for d in picks if d["pick"] <= FIRST),
        })  # fmt: skip
    return [r for r in out if r["curve"]]


def going(drafts: Sequence[Row], before: Mapping[str, Sequence[Row]]) -> Row | None:
    """The going-price model (kbp.analytics.auction_going) learned from every past draft, how it did on each one it had
    not seen, and what the moment did to prices. None without a past draft to learn from."""
    if not before:
        return None
    sales = {s: moments(drafts, s, rows) for s, rows in before.items()}
    every = [s for v in sales.values() for s in v]
    said = {s: {r["pid"]: r["exp_price"] for r in rows} for s, rows in before.items()}
    model = auction_going.learn(every)
    return {"model": model, "timing": auction_going.timing(every, model), "tested": auction_going.tested(sales, said)}  # fmt: skip


def board(drafts: Sequence[Row], seasons: Mapping[str, Points], ahead: Row | None, current: Mapping[str, Row],
          past: Sequence[tuple[str, Mapping[str, Row]]], season: str, teams: int, budget: float,
          user: str) -> Row | None:  # fmt: skip
    """The auction price board for next season, or None when there is nothing to price it on (`priced`). `ahead` is the
    projection board; `past` the finished seasons' player lines, oldest first."""
    base = priced(drafts, seasons, ahead, current, past, season, teams)
    if not base or not ahead:
        return None
    rows, model, fit, size, weekly = (base[k] for k in ("rows", "model", "fit", "size", "weekly"))
    pool = sorted(rows, key=lambda r: -r["points"])[:POOL]
    names = {pid: p["name"] for pid, p in ahead["players"].items()}
    story = _story(rows, drafts, weekly, names, teams, size, budget, user)
    learned = going(drafts, base["before"])
    story["late"]["coach"]["going"] = learned and {k: learned["model"][k] for k in ("beta", "top")}
    story["late"]["record"] = _late_record(drafts, base["before"], weekly)
    return {
        **story, "going": learned, "ladders": _ladders(drafts), "dearest": DEAREST, "first": FIRST,
        "season": next_label(season), "through_gw": ahead["through_gw"], "teams": teams, "budget": budget,
        "size": size, "money": round(base["money"]), "replacement": {p: round(v) for p, v in base["repl"].items()},
        "history": history(drafts, weekly), "market": {k: fit[k] for k in ("examples", "typical_miss", "rank_corr")},
        "players": _shown(rows), "keepers": _keepers(rows), "model": model, "tested": auction_fair.tested(base["before"]),
        "squad": squad(pool, budget, size), "stars": _stars(pool, budget, size), "buffer": BUFFER,
        "bands": list(BANDS),
        "newcomers": newcomers(drafts, seasons, teams, names, weekly),
    }  # fmt: skip
