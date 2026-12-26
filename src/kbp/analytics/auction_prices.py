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

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from itertools import chain, pairwise
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import (
    auction_careers,
    auction_curves,
    auction_fair,
    auction_going,
    auction_grades,
    auction_ladder,
    auction_paid,
    projection,
)
from kbp.records import Row

CAPS: Final = {"D": 5, "M": 5, "F": 3}  # most starters a line may have (wire_board.MAXPOS)
OUTFIELD: Final = 10
SWITCH: Final = 40.0  # expected prices above this use the linear fit
MIN_WEEKS: Final = 8  # weeks this season needs before it can test last summer's projection
KEEPERS_SHOWN: Final = 10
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


def next_label(season: str) -> str:
    """The season after `season`: 2026-27 -> 2027-28."""
    start = int(season[:4]) + 1
    return f"{start}-{(start + 1) % 100:02d}"


def _money(picks: Sequence[Row]) -> float:
    """A draft's money for points: what it spent beyond the $1 every pick costs."""
    return sum(p["bid"] for p in picks) - len(picks)


def _drafted(drafts: Sequence[Row], season: str) -> list[Row]:
    return [d for d in drafts if d["season"] == season]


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


LEAST: Final = 1.0  # the league's lowest bid, and the only lowest price there is
FLOP: Final = 40  # a price at or over this, for a season worth nothing, makes a player a flop


def flopped(last_price: float, prev_worth: float) -> bool:
    """Whether a player cost real money at the last auction and was worth nothing: the room may drop him."""
    return last_price >= FLOP and prev_worth <= 0


def _row(pid: str, p: Row, margin: float, chance: float, cost: float, paid: Row | None, seen: float) -> Row:
    return {
        "pid": pid, "name": p["name"], "team": p["team"], "pos": p["pos"], "points": p["points"], "ppg": p["ppg"],
        "avail": p["avail"], "note": p.get("note"), "margin": margin, "odds": round(chance, 2), "exp_price": cost,
        "flop": flopped(paid["bid"] if paid else 0.0, seen), "last_price": paid["bid"] if paid else None,
        "last_owner": paid["manager"] if paid else None,
    }  # fmt: skip


def _spells(played: Mapping[str, tuple[str, float, float]], repl: Mapping[str, float]) -> dict[str, float]:
    """{pid: a season's points above a stand-in}, from {pid: (position, share of the weeks played, points a game)}. A
    week a player misses is not lost: somebody left free plays instead, for his position's replacement points."""
    weeks = projection.PAST_WEEKS
    return {pid: weeks * share * (ppg - repl[pos] / weeks) for pid, (pos, share, ppg) in played.items()}


def _ahead(said: Mapping[str, Row], points: Points, teams: int) -> tuple[dict[str, float], dict[str, float]]:
    """({pid: points above a stand-in to expect}, {position: replacement points}) from a projection: the weeks he plays
    of late, at the rate all his seasons give him."""
    repl = worth(points, teams, 0.0)[1]
    rate = lambda r: r["rate"] if "rate" in r else r["ppg"]  # noqa: E731
    return _spells({p: (said[p]["pos"], said[p]["avail"], rate(said[p])) for p in points}, repl), repl  # fmt: skip


WIDTHS: Final = (
    0.2,
    0.3,
    0.4,
    0.5,
    0.6,
    0.8,
    1.0,
    1.5,
)  # how alike two players must be to tell of each other, tried in turn


class Plays:
    """What share of the next season a player goes on to play: what past players like him did, by the share of the weeks
    they had played and their points a game, the most alike counting most. No shape is assumed, and how alike they must
    be is what tells each past player best from the others."""

    def __init__(self, like: Sequence[tuple[float, float]], then: Sequence[float]) -> None:
        x = np.array(like, float)
        self.middle, self.scale = x.mean(axis=0), np.maximum(x.std(axis=0), 1e-9)
        self.like, self.then = (x - self.middle) / self.scale, np.array(then, float)
        self.width = min(WIDTHS, key=self._miss)

    def _told(self, at: np.ndarray, width: float, but: int | None = None) -> float:
        far = ((self.like - at) ** 2).sum(axis=1)
        weight = np.exp(-(far - far.min()) / (2 * width**2))
        if but is not None:
            weight[but] = 0.0
        return float(weight @ self.then / weight.sum()) if weight.sum() > 0 else float(self.then.mean())

    def _miss(self, width: float) -> float:
        return sum((self._told(at, width, k) - self.then[k]) ** 2 for k, at in enumerate(self.like))

    def __call__(self, share: float, a_game: float) -> float:
        return self._told((np.array([share, a_game]) - self.middle) / self.scale, self.width)


def _plays_next(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row]) -> Plays | None:
    """`Plays` from every pair of seasons on file, by the players somebody had bought: those nobody wants play little one
    season and the next. None without a pair."""
    bought = {(d["season"], d["pid"]) for d in drafts}
    pairs = [
        ((mine["gp"] / weeks, mine["pts"] / mine["gp"]), then[pid]["gp"] / after)
        for (season, now, weeks), (_, then, after) in pairwise(lines)
        for pid, mine in now.items() if pid in then and mine["gp"] and (season, pid) in bought
    ]  # fmt: skip
    return Plays([like for like, _ in pairs], [then for _, then in pairs]) if pairs else None


def _rested(said: Mapping[str, Row], plays: Plays | None) -> dict[str, Row]:
    """The projection with the weeks each player should play next season, as past players like him did (`Plays`), not
    what he has missed of late; as it stands with nothing to go by. A share the manager has said he can play (`plays`)
    comes off either."""
    if plays is None:
        return {pid: {**p, "avail": p["avail"] * p.get("plays", 1.0)} for pid, p in said.items()}
    out = {}
    for pid, p in said.items():
        share = plays(p["avail"], p["ppg"]) if p["avail"] else 0.0
        out[pid] = {
            **p,
            "avail": share * p.get("plays", 1.0),
            "points": p["points"] * share / p["avail"] if p["avail"] else 0.0,
        }
    return out


def _games(lines: Sequence[tuple[str, Mapping[str, Row], int]]) -> Counter[str]:
    """{pid: the games he has on file} over some seasons."""
    out: Counter[str] = Counter()
    for _, played, _ in lines:
        out.update({pid: v["gp"] for pid, v in played.items()})
    return out


def _before(
    lines: Sequence[tuple[str, Mapping[str, Row], int]], i: int, teams: int, drafts: Sequence[Row]
) -> dict[str, Row]:
    """{pid: {pos, avail, margin, games}} as the projection would have put it before season `i` of `lines`, from the seasons before it."""
    prev = {pid: {"name": pid, "team": "", **v} for pid, v in lines[i - 1][1].items()}
    older = [past for _, past, _ in reversed(lines[: i - 1])]
    said = projection.project(prev, older, projection.PAST_WEEKS, projection.PAST_WEEKS)
    said = _rested(said, _plays_next(lines[:i], drafts))
    points = {pid: (p["pos"], p["points"]) for pid, p in said.items() if pid in lines[i][1] and p["points"] > 0}
    margins = _ahead(said, points, teams)[0]
    games = _games(lines[:i])
    return {pid: {"pos": said[pid]["pos"], "avail": said[pid]["avail"], "margin": m, "games": games[pid]} for pid, m in margins.items()}  # fmt: skip


def _finishes(now: Mapping[str, Row], weeks: int, repl: Mapping[str, float]) -> dict[str, float]:
    """What each player of a season gave above a stand-in, at its pace over a whole one."""
    played = {p: (v["pos"], v["gp"] / weeks, v["pts"] / v["gp"] if v["gp"] else 0.0) for p, v in now.items()}
    return _spells(played, repl)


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
        finish, bid = _finishes(now, weeks, repl), {d["pid"]: d["bid"] for d in picks}
        cases = [{"pid": pid, **c, "finish": finish[pid], "worth": value.get(pid, 0.0), "weekly": final[pid][1] / projection.PAST_WEEKS,
                  "bid": bid.get(pid, 0.0)}
                 for pid, c in _before(lines, i, teams, drafts).items()]  # fmt: skip
        out[season] = {"cases": cases, "money": _money(picks), "picks": len(picks)}
    return out


def first_buys(drafts: Sequence[Row], lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int) -> list[Row]:
    """The buys {bid, finish} of the first draft on file. There is no season before it to have projected anybody from, so
    it is in none of the `past_cases`, but it tells what money bought."""
    season, now, weeks = lines[0]
    picks = _drafted(drafts, season)
    final = {pid: (v["pos"], v["pts"] / weeks * projection.PAST_WEEKS) for pid, v in now.items()}
    finish = _finishes(now, weeks, worth(final, teams, 0.0)[1])
    return [{"bid": d["bid"], "finish": finish[d["pid"]]} for d in picks if d["pid"] in finish]


def _paid_before(drafts: Sequence[Row], season: str) -> dict[str, float]:
    """What the league has paid for each player in the drafts up to `season`, on average, nothing when nobody bid."""
    seasons = {d["season"] for d in drafts if d["season"] <= season}
    out: dict[str, float] = {}
    for d in (d for d in drafts if d["season"] in seasons):
        out[d["pid"]] = out.get(d["pid"], 0.0) + d["bid"] / len(seasons)
    return out


def _dearest(drafts: Sequence[Row]) -> dict[str, float]:
    """{position: the most any player there has fetched}. No keeper goes for an outfield star's price, however good."""
    return {pos: max(d["bid"] for d in drafts if d["pos"] == pos) for pos in {d["pos"] for d in drafts}}


def _weights(known: Sequence[Row]) -> dict[str, float]:
    """How much the room's side counts, learned from the drafts in `known`: in the place the `room` gives a player, what
    it would pay against his value, by the prices that were paid; and in his `fair` place, what the league had paid for
    him against his value, by the points he went on to give."""

    def case(d: Row, market: str, came: str) -> tuple[dict, dict, dict]:
        value = dict(zip([r["pid"] for r in d["rows"]], d["value"], strict=True))
        side = d["paid"] if market == "paid" else {r["pid"]: r["exp_price"] for r in d["rows"]}
        return value, {p: side.get(p, 0.0) for p in value}, {r["pid"]: r[came] for r in d["rows"] if came != "bid" or r["bid"]}  # fmt: skip

    return {"room": auction_going.best_weight([case(d, "exp_price", "bid") for d in known]),
            "fair": auction_going.best_weight([case(d, "paid", "finish") for d in known])}  # fmt: skip


def _climbed(
    rows: Sequence[Row],
    value: Mapping[str, float],
    paid: Mapping[str, float],
    curve: Row,
    sold: int,
    most: Mapping[str, float],
    weights: Mapping[str, float],
) -> list[Row]:
    """The players with their prices from the ladder `curve` of the draft before: `fair`, the rung of the place his
    value and what the league has `paid` for him over the seasons give him together, and `rung`, that of the `place`
    the room gives him, where his going price starts. A draft sells `sold` players: nobody past that place is expected to
    go for more than the least, though the price fit, learned from players who were bought, would say so. Nor does
    anybody cost more than the `most` his position has fetched. `weights` say how much the room's side counts in each
    (`_weights`)."""
    fair = auction_going.rungs(
        auction_going.blended(value, {p: paid.get(p, 0.0) for p in value}, weights["fair"]), curve
    )
    fair = {r["pid"]: min(fair[r["pid"]], most.get(r["pos"], np.inf)) for r in rows}
    place = auction_going.blended(value, {r["pid"]: r["exp_price"] for r in rows}, weights["room"])
    ladder = auction_going.rungs(place, curve)
    rung = {r["pid"]: min(ladder[r["pid"]], most.get(r["pos"], np.inf)) for r in rows}
    price = {r["pid"]: r["exp_price"] if place[r["pid"]] <= sold else LEAST for r in rows}
    return [{**r, "exp_price": price[p], "value": value[p], "fair": fair[p], "place": place[p], "rung": rung[p], "walk_away": max(1, round(fair[p])),
             "edge": round(fair[p] - price[p], 1)} for r in rows if (p := r["pid"])]  # fmt: skip


def players(projected: Mapping[str, Row], current: Mapping[str, Row], last: Sequence[Row], fit: Row, model: Row,
            teams: int, money: float, weeks_left: int, curve: Row, history: Mapping[str, float], most: Mapping[str, float],
            weights: Mapping[str, float], plays: Plays | None) -> tuple[list[Row], dict[str, float]]:  # fmt: skip
    """Every projected player priced for next season, best edge first, and each position's replacement points."""
    live = {pid: p for pid, p in _rested(projected, plays).items() if p["points"] > 0}
    points = {pid: (p["pos"], p["points"]) for pid, p in live.items()}
    margins, repl = _ahead(live, points, teams)
    value = dict(zip(margins, auction_fair.upside(list(margins.values()), model).tolist(), strict=True))
    seen = _seen(live, current, teams, money, weeks_left)
    paid = {d["pid"]: d for d in last}
    pids = list(live)
    price = expected(fit, np.array([seen.get(p, 0.0) for p in pids]),
                     np.array([paid[p]["bid"] if p in paid else 0.0 for p in pids]), [live[p]["pos"] for p in pids])  # fmt: skip
    rows = [_row(pid, live[pid], margins[pid], auction_fair.odds(margins[pid], model), float(c), paid.get(pid), seen.get(pid, 0.0))
            for pid, c in zip(pids, price, strict=True)]  # fmt: skip
    return sorted(_climbed(rows, value, history, curve, len(last), most, weights), key=lambda r: -r["edge"]), repl


SHOWN: Final = 150  # rows in the price list


def _shown(rows: Sequence[Row]) -> list[Row]:
    """The outfield price list, best edge first: the SHOWN players with the highest walk-away bid or expected price."""
    outfield = [r for r in rows if r["pos"] != "G"]
    dear = sorted(outfield, key=lambda r: -max(r["fair"], r["exp_price"]))[:SHOWN]
    return sorted(dear, key=lambda r: -r["edge"])


def _keepers(rows: Sequence[Row]) -> list[Row]:
    """The KEEPERS_SHOWN best projected keepers."""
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
    return [{**c, "exp_price": p, "last_price": last or None, "flop": flopped(last, w)} for c, p, w, last in zip(cases, price, was, paid, strict=True)]  # fmt: skip


def _learned_elsewhere(tests: Mapping[str, Row], ex: Sequence[Row], season: str) -> tuple[Row | None, list[Row]]:
    """(how projections come out, the examples of what the room pays), from every draft but the one of `season`."""
    cases = [c for s, o in tests.items() if s != season for c in o["cases"]]
    return auction_fair.fit(cases), [e for e in ex if e["season"] != season]


def _seen_before(drafts: Sequence[Row], seasons: Mapping[str, Points], tests: Mapping[str, Row], ex: Sequence[Row],
                 season: str, teams: int) -> Row | None:  # fmt: skip
    """What could be known before a past draft, learning from the other drafts only: each case of `past_cases` with its
    expected price and whether he had `flop`ped, his `value`, what had been `paid` for him, the price `curve` of the
    draft before and the `most` each position had fetched. None without another draft to learn from or one before it."""
    known = _known_before(drafts, seasons, season, teams)
    model, market = _learned_elsewhere(tests, ex, season)
    curve = auction_going.ladder(list(known[1].values())) if known else None
    if known is None or model is None or curve is None:
        return None
    rows = _as_known(tests[season]["cases"], known, fit_market(market))
    earlier = [d for d in drafts if d["season"] < season]
    return {"rows": rows, "value": auction_fair.upside([r["margin"] for r in rows], model).tolist(), "curve": curve,
            "paid": _paid_before(earlier, season), "most": _dearest(earlier), "sold": len(_drafted(drafts, season))}  # fmt: skip


def _weekly(drafts: Sequence[Row], seasons: Mapping[str, Points], season: str, weeks: int) -> dict[str, dict[str, float]]:  # fmt: skip
    """Each drafted season's {pid: points a week}; `season` is the one still going, `weeks` gameweeks in."""
    played = {s: weeks if s == season else projection.PAST_WEEKS for s in seasons if _drafted(drafts, s)}
    return {s: {pid: pts / n for pid, (_, pts) in seasons[s].items()} for s, n in played.items()}


def _usual_spent(drafts: Sequence[Row]) -> float:
    """What the room spends in an auction, on average: it has never been $10 off it."""
    return float(np.mean([sum(d["bid"] for d in _drafted(drafts, s)) for s in {d["season"] for d in drafts}]))


def _usual_money(drafts: Sequence[Row]) -> float:
    return float(np.mean([_money(_drafted(drafts, s)) for s in {d["season"] for d in drafts}]))


type Clubs = Mapping[str, Mapping[str, str]]  # {season: {pid: the club he is at when it starts}}


def _finished(current: Mapping[str, Row], live: Mapping[str, Row], left: int) -> dict[str, Row]:
    """The season still going as the bidders will see it, over: what each player has done so far, and the `left` weeks at the
    rate and the share of the weeks the projection gives him. Half a season is not a whole one: whoever has missed most of
    it so far would look finished himself."""
    rest = {pid: live[pid]["avail"] * left if pid in live else 0.0 for pid in current}
    return {pid: {**v, "pts": v["pts"] + rest[pid] * live.get(pid, {}).get("ppg", 0.0), "gp": v["gp"] + rest[pid]} for pid, v in current.items()}  # fmt: skip


def _known_to_room(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row], clubs: Clubs, season: str) -> dict[str, Row]:  # fmt: skip
    """What the room could go by before the auction of `season` (auction_paid.known)."""
    _, last, weeks = [line for line in lines if line[0] < season][-1]
    at = {**clubs.get(season, {}), **{d["pid"]: d["club"].split("/")[-1] for d in _drafted(drafts, season)}}
    return auction_paid.known(last, weeks, [d for d in drafts if d["season"] < season], at)


def _as_paid(rows: Sequence[Row], model: Row | None) -> list[Row]:
    """The players with the `rung` the managers would put them on, from what they have paid (auction_paid), and their
    `place` by it. As they stand without enough sales to learn from."""
    if model is None:
        return list(rows)
    rung = dict(zip([r["pid"] for r in rows], auction_paid.prices(rows, model), strict=True))
    place = auction_going.places(rung)
    return [{**r, "rung": rung[r["pid"]], "place": place[r["pid"]]} for r in rows]


def _opening(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row], clubs: Clubs) -> list[Row]:
    """The players of the first auction on file (auction_paid.opening); none without one."""
    season, played, weeks = lines[0]
    picks = _drafted(drafts, season)
    curve = auction_going.ladder([d["bid"] for d in picks])
    if curve is None:
        return []
    return auction_paid.opening(played, weeks, picks, lambda week: auction_going.rungs(auction_going.places(week), curve), clubs.get(season, {}))  # fmt: skip


def _opening_sales(drafts: Sequence[Row], season: str, rows: Sequence[Row], model: Row | None) -> list[Row]:
    """Its sales, to learn what the moment does from beside those of the later auctions."""
    if not rows or model is None:
        return []
    return [{**m, "opening": True} for m in moments(drafts, season, _as_paid(rows, model))]


def _by_others(stepped: Mapping[str, Sequence[Row]], opening: Sequence[Row]) -> dict[str, list[Row]]:
    """Each past draft's players with the prices the managers would pay, learned from the other drafts only."""
    others = {s: auction_paid.learn([*opening, *(r for q, rows in stepped.items() if q != s for r in rows)]) for s in stepped}  # fmt: skip
    return {s: _as_paid(rows, others[s]) for s, rows in stepped.items()}


def _before_each(drafts: Sequence[Row], seasons: Mapping[str, Points], tests: Mapping[str, Row], ex: Sequence[Row], teams: int,
                 told: Callable[[str], Mapping[str, Row]]) -> tuple[dict[str, list[Row]], dict[str, float]]:  # fmt: skip
    """({season: the players of that draft on the ladder as they could have been placed before it, with the weights of the
    other drafts}, the weights learned from them all). `told` is what else the room could go by before a season."""
    seen = {s: d for s in tests if (d := _seen_before(drafts, seasons, tests, ex, s, teams))}
    out = {}
    for s, d in seen.items():
        value = dict(zip([r["pid"] for r in d["rows"]], d["value"], strict=True))
        weights = _weights([o for q, o in seen.items() if q != s])
        out[s] = _stepped(_climbed(d["rows"], value, d["paid"], d["curve"], d["sold"], d["most"], weights), told(s))
    return out, _weights(list(seen.values()))


def _stepped(rows: Sequence[Row], known: Mapping[str, Row]) -> list[Row]:
    """The players with their rung on the ladder kept as a `step`, and what else the room goes by."""
    return [{**r, "step": r["rung"], **known[r["pid"]]} for r in rows]


def _seasons_played(lines: Sequence[tuple[str, Mapping[str, Row], int]], seasons: Mapping[str, Points]) -> dict[str, dict[str, tuple[float, float]]]:  # fmt: skip
    """Each season's {pid: (points a week, share of the weeks played)}. A player who has left the league since has
    points but no games on file: he is taken to have played every week."""
    out = {}
    for season, now, weeks in lines:
        games = {p: v["gp"] / weeks for p, v in now.items()}
        out[season] = {p: (pts / weeks, games.get(p, 1.0 if pts else 0.0)) for p, (_, pts) in seasons[season].items()}
    return out


def priced(drafts: Sequence[Row], seasons: Mapping[str, Points], ahead: Row | None, current: Mapping[str, Row],
           past: Sequence[tuple[str, Mapping[str, Row]]], season: str, teams: int, clubs: Clubs | None = None) -> Row | None:  # fmt: skip
    """Everything next season's prices rest on: the priced `rows`, each position's replacement points (`repl`), the
    `model` of how projections come out, the `fit` of what the room pays, the past cases (`tests`) and `examples`
    they were learned from, the `ladder` of the last draft's prices, each past draft's players as priced `before` it,
    what a `free` player gives (`stand_in`) and each season's points a week. None without the projection, this season's draft or a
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
    fit, money, at = fit_market(ex), _usual_money(drafts), clubs or {}
    told = lambda s: _known_to_room(lines, drafts, at, s)  # noqa: E731
    stepped, weights = _before_each(drafts, seasons, tests, ex, teams, told)
    opening = _opening(lines, drafts, at)
    room = auction_paid.learn([*opening, *chain(*stepped.values())])
    rows, repl = players(ahead["players"], current, last, fit, model, teams, money,
                         ahead["season_gws"] - ahead["through_gw"], curve, _paid_before(drafts, season), _dearest(drafts), weights,
                         _plays_next(lines, drafts))  # fmt: skip
    games = _games(lines)
    live = _rested(ahead["players"], _plays_next(lines, drafts))
    over = (season, _finished(current, live, ahead["season_gws"] - ahead["through_gw"]), projection.PAST_WEEKS)
    rows = _as_paid(_stepped(rows, _known_to_room([*lines[:-1], over], drafts, at, next_label(season))), room)
    free = _stand_in(lines, teams)
    return {
        "free": free, "before": _by_others(stepped, opening), "opening": _opening_sales(drafts, lines[0][0], opening, room), "weights": weights, "ladder": curve,
        "rows": [{**r, "games": games[r["pid"]]} for r in rows], "repl": repl, "model": model, "fit": fit, "money": money, "tests": tests, "examples": ex, "first": first_buys(drafts, lines, teams), "lines": lines,
        "histories": auction_grades.histories(_seasons_played(lines, seasons), drafts, free),
        "size": _size(last), "weekly": _weekly(drafts, seasons, season, ahead["through_gw"]),
    }  # fmt: skip


type Fresh = tuple[float, float]  # how many players without a record an auction sells, and what one goes for


def fresh_buys(drafts: Sequence[Row], before: Mapping[str, Sequence[Row]], but: str | None = None) -> Fresh:
    """The players without a record of an average past auction, but that of season `but`."""
    others = {s: {r["pid"] for r in rows} for s, rows in before.items() if s != but}
    bids = [d["bid"] for s, known in others.items() for d in _drafted(drafts, s) if d["pid"] not in known]
    return (len(bids) / len(others), float(np.mean(bids))) if bids else (0.0, 0.0)


def moments(drafts: Sequence[Row], season: str, known: Sequence[Row], purse: float | None = None, fresh: Fresh = (0.0, 0.0)) -> list[Row]:  # fmt: skip
    """Every sale of a past draft as it stood when he was named, from the players `known` before it."""
    place, rung, pos = ({r["pid"]: r[k] for r in known} for k in ("place", "rung", "pos"))
    return auction_going.moments(_drafted(drafts, season), place, rung, pos, purse, fresh)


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


def going(drafts: Sequence[Row], before: Mapping[str, Sequence[Row]], purse: float | None = None, opening: Sequence[Row] = ()) -> Row | None:  # fmt: skip
    """The going-price model (kbp.analytics.auction_going) learned from every past draft, how it did on each one it had
    not seen, and what the moment did to prices. `opening` are the sales of the first auction on file, which counts for less
    (auction_paid.OPENING). None without a past draft to learn from."""
    if not before:
        return None
    sales = {s: moments(drafts, s, rows, purse, fresh_buys(drafts, before, s)) for s, rows in before.items()}
    every = [s for v in sales.values() for s in v]
    said = {s: {r["pid"]: r["exp_price"] for r in rows} for s, rows in before.items()}
    model = auction_going.learn([*every, *opening])
    return {"model": model, "fresh": fresh_buys(drafts, before), "timing": auction_going.timing(every, model), "tested": auction_going.tested(sales, said, opening)}  # fmt: skip


def _with_grades(rows: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    grades = auction_grades.graded(rows, histories, {})
    return [{**r, "grade": grades[r["pid"]]["grade"]} for r in rows]


def _left_free(now: Mapping[str, Row], weeks: int, teams: int) -> dict[str, float]:
    """{position: the points of the best player left free} in a season as it was played, at its pace over a whole one."""
    final = {pid: (v["pos"], v["pts"] / weeks * projection.PAST_WEEKS) for pid, v in now.items()}
    return worth(final, teams, 0.0)[1]


def stand_in(base: Row) -> float:
    """The points a week the best player left free gives, over the seasons played. A projection puts everybody closer to
    the average than a season does, the free ones too, so it says too little."""
    return base["free"]


def _stand_in(lines: Sequence[tuple[str, Mapping[str, Row], int]], teams: int) -> float:
    each = [np.mean(list(_left_free(now, weeks, teams).values())) for _, now, weeks in lines]
    return float(np.mean(each)) / projection.PAST_WEEKS


def _graded_before(base: Row) -> dict[str, list[Row]]:
    """Each past draft's players as priced before it, with the grade each had by then."""
    return {s: _with_grades(rows, auction_grades.until(base["histories"], s)) for s, rows in base["before"].items()}


def came(base: Row, drafts: Sequence[Row]) -> dict[str, dict[str, float]]:
    """{season: {pid: the points a week he gave}} for every drafted season, in the ladder's own terms: what he gave above
    his position's stand-in that season, on top of a free player's points. Seasons differ in how freely points come, so
    raw points would set one season's players against another's scale."""
    out = {}
    for season, now, weeks in base["lines"]:
        repl = _left_free(now, weeks, len({d["manager"] for d in _drafted(drafts, season)}))
        out[season] = {pid: stand_in(base) + above / projection.PAST_WEEKS for pid, above in _finishes(now, weeks, repl).items()}  # fmt: skip
    return out


def newcomers(base: Row, drafts: Sequence[Row], season: str | None = None) -> Row:
    """{average, spread}: what players bought without a game in the league before gave a week, from every draft but that of
    `season`. Without two of them, a free player's points and no spread."""
    first, gave = min(d["season"] for d in drafts), came(base, drafts)
    new = [gave[d["season"]][d["pid"]] for d in drafts if d["season"] not in (first, season)
           and _unknown(d, base["histories"]) and d["pid"] in gave[d["season"]]]  # fmt: skip
    return {"average": float(np.mean(new)), "spread": float(np.std(new, ddof=1))} if len(new) > 1 else {"average": stand_in(base), "spread": 0.0}  # fmt: skip


def _bands(base: Row) -> tuple[dict[str, auction_ladder.Bands], list[Row], Row | None]:
    """({pid: his price ladder}, what each colour gave in past drafts, the model of what to expect at a price)."""
    free = stand_in(base)
    before = _graded_before(base)
    cases = [r for rows in before.values() for r in rows]
    model = auction_ladder.learn(cases, free, base["first"])
    if model is None:
        return {}, [], None
    limits = auction_going.overs([(r["fair"], r["bid"]) for r in cases if r["bid"]], auction_ladder.SHARES)
    rows = _with_grades(base["rows"], base["histories"])
    ladders = {r["pid"]: auction_ladder.bands(r, model, limits) for r in rows}
    return ladders, auction_ladder.tested(before, free, base["first"]), model


def _rows_for(base: Row, before: Mapping[str, list[Row]], season: str) -> list[Row] | None:
    """The graded players of the auction of `season`: as known before a past one, or as they stand now for the next."""
    if season in before:
        return before[season]
    return _with_grades(base["rows"], base["histories"]) if season == next_label(base["lines"][-1][0]) else None


def on_the_day(base: Row, drafts: Sequence[Row], season: str, purse: float | None = None) -> Row | None:
    """What could be said of every player on the day of the auction of `season`, one on file or the next one, learned
    from the other drafts only: the graded `rows`, what to expect of a player at a price (`model`), the `ladders`, the
    `going` price and what players new to the league gave (`newcomer`). None when that auction cannot be priced."""
    before = _graded_before(base)
    rows = _rows_for(base, before, season)
    before.pop(season, None)
    cases = list(chain(*before.values()))
    model = auction_ladder.learn(cases, stand_in(base), base["first"])
    if rows is None or model is None:
        return None
    limits = auction_going.overs([(r["fair"], r["bid"]) for r in cases if r["bid"]], auction_ladder.SHARES)
    return {
        "rows": rows, "model": model, "ladders": {r["pid"]: auction_ladder.bands(r, model, limits) for r in rows},
        "going": auction_going.learn([*chain(*(moments(drafts, s, v, purse) for s, v in before.items())), *base["opening"]]),
        "newcomer": newcomers(base, drafts, season), "purse": purse, "fresh": fresh_buys(drafts, before),
    }  # fmt: skip


def _at_the_start(rows: Sequence[Row], learned: Row, sold: int, spends: Row) -> dict[str, Row]:
    """{pid: how the room stands for him before the first sale}, as auction_going.price takes it."""
    purses, rungs = [spends["purse"] - (sold / spends["teams"] - 1)] * spends["teams"], [r["rung"] for r in rows]
    anew = lambda r: auction_going.anew(r["rung"], rungs, spends["purse"] * spends["teams"], sold, learned["fresh"])  # noqa: E731
    return {r["pid"]: {"purses": purses, "anew": anew(r)} for r in rows}


def _goes(rows: Sequence[Row], learned: Row | None, sold: int, spends: Row) -> dict[str, float]:
    """{pid: what he should go for at his likeliest moment}, the highest placed being named first, so that those who are
    sold cost what the room `spends` ({money, purse, teams}) less what players without a record take of it
    (auction_going.coming). His rung alone without a past draft to learn the moments from."""
    if learned is None:
        return {r["pid"]: r["rung"] for r in rows}
    model, over = learned["model"], auction_going.above((r["pid"], r["pos"], r["rung"]) for r in rows)
    stands, (new, each) = _at_the_start(rows, learned, sold, spends), learned["fresh"]
    latest = {r["pid"]: auction_going.latest(model["named_at"], r["rung"]) for r in rows}

    def prices(at: Mapping[str, float]) -> dict[str, float]:
        return {p: auction_going.named(model, r["rung"], over[p], min(at[p], latest[p]), stands[p]) for r in rows for p in [r["pid"]]}  # fmt: skip

    def total(at: Mapping[str, float]) -> float:
        return sum(sorted(prices(at).values(), reverse=True)[: max(round(sold - new), 1)])

    return prices(
        auction_going.coming({r["pid"]: r["place"] / sold for r in rows}, total, spends["money"] - new * each)
    )


def _told(careers: Mapping[str, Row], grades: Mapping[str, Row], ladders: Mapping[str, auction_ladder.Bands]) -> dict[str, Row]:  # fmt: skip
    """{pid: his grade, what to know of him, his seasons, his career and his price ladder}."""
    return {
        p: {**{k: g[k] for k in ("grade", "avoid", "check", "seasons")}, "bands": ladders[p], "career": careers.get(p)}
        for p, g in grades.items() if p in ladders
    }  # fmt: skip


ZONES: Final = (1, 25, 60, 200, 260, 320)  # the prices, each up to the next, whose past buys are told together


def _gave(came: Sequence[float], low: int, high: float) -> Row:
    return {"from": low, "to": None if high == float("inf") else high, "n": len(came),
            "star": float(np.mean([p >= auction_curves.STAR for p in came])),
            "poor": float(np.mean([p < auction_grades.STEADY for p in came]))}  # fmt: skip


def zones(histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    """What past buys in each of ZONES gave: how many there were, and the shares that gave a star's season and less than
    a steady starter's, missed weeks filled."""
    buys = [(s["bid"], s["filled"]) for mine in histories.values() for s in mine if s["bid"] is not None]
    held = [([p for bid, p in buys if a <= bid < b], a, b) for a, b in zip(ZONES, (*ZONES[1:], float("inf")), strict=True)]  # fmt: skip
    return [_gave(*zone) for zone in held if zone[0]]


def _unknown(d: Row, histories: Mapping[str, Sequence[Row]]) -> bool:
    """Whether a buy had no game in the league in any season before."""
    return not any(s["share"] for s in histories.get(d["pid"], []) if s["season"] < d["season"])


def _came_good(buys: Sequence[Row]) -> Row:
    return {"n": len(buys), "beat": sum(b["over"] >= 0 for b in buys), "star": sum(b["filled"] >= auction_curves.STAR for b in buys),
            "steady": sum(b["filled"] >= auction_grades.STEADY for b in buys)}  # fmt: skip


def _new_buys(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    """Every buy of a player without a game in the league before: {bid, filled, over}, `over` against what his price
    usually buys. The first draft is left out: nobody has a season before it."""
    first, model = min(d["season"] for d in drafts), auction_grades.usual_buys(histories)
    came = {(p, s["season"]): s["filled"] for p, mine in histories.items() for s in mine}
    new = [(d["bid"], came[key]) for d in drafts if d["season"] > first and _unknown(d, histories)
           and (key := (d["pid"], d["season"])) in came]  # fmt: skip
    return [{"bid": bid, "filled": gave, "over": gave - auction_curves.usually(model, bid)} for bid, gave in new]


def unknown_buys(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> Row | None:
    """What players without a game in the league before went for in past drafts (the `middle` price, and the `low` and
    `high` that half of them were between) and what they gave: in all, for up to CHEAP and for more. None without any.
    They get no colour: no way of giving them one from so few buys held in both drafts it could be tried on."""
    buys = _new_buys(drafts, histories)
    if not buys:
        return None
    low, middle, high = np.percentile([b["bid"] for b in buys], [25, 50, 75]).tolist()
    return {"low": low, "middle": middle, "high": high, "most": max(b["bid"] for b in buys), **_came_good(buys),
            "cheap": _came_good([b for b in buys if b["bid"] <= auction_curves.CHEAP]),
            "dear": _came_good([b for b in buys if b["bid"] > auction_curves.CHEAP])}  # fmt: skip


def last_big(drafts: Sequence[Row]) -> dict[str, int]:
    """{season: the pick at which its last player at auction_curves.BIG or more was sold}."""
    out: dict[str, int] = {}
    for d in (d for d in drafts if d["bid"] >= auction_curves.BIG):
        out[d["season"]] = max(out.get(d["season"], 0), d["pick"])
    return out


def _told_by_price(buys: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> float | None:
    """How far the price of these buys told the points each gave: a rank correlation, None with too few."""
    came = {(p, s["season"]): s["filled"] for p, mine in histories.items() for s in mine}
    paid = [(d["bid"], came[key]) for d in buys if (key := (d["pid"], d["season"])) in came]
    return float(stats.spearmanr(paid).statistic) if len({b for b, _ in paid}) > 2 else None


def keepers_bought(drafts: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> Row:
    """What managers did about keepers: how many squads bought none, one, two..., what the ones after a squad's first cost,
    and how far a keeper's price `tells` his points."""
    squads: dict[tuple[str, str], list[Row]] = {(d["season"], d["manager"]): [] for d in drafts}
    keepers = sorted((d for d in drafts if d["pos"] == "G"), key=lambda d: d["pick"])
    for d in keepers:
        squads[d["season"], d["manager"]].append(d)
    counts = Counter(len(held) for held in squads.values())
    return {"squads": len(squads), "counts": [{"keepers": n, "squads": counts[n]} for n in sorted(counts)],
            "later": [d["bid"] for held in squads.values() for d in held[1:]], "tells": _told_by_price(keepers, histories)}  # fmt: skip


def coach(rows: Sequence[Row], teams: int, size: int, budget: float, learned: Row | None, facts: Row) -> Row:
    """What the simulator's live coach needs: the auction's size, every player's prices, how prices move as it goes, and
    the `facts` of past auctions it tells."""
    model = learned and {**{k: learned["model"][k] for k in ("beta", "crowd", "chase", "phases", "top", "caps", "named_at", "still")},
                         "parts": auction_going.middles(), "fresh": learned["fresh"], "anew": auction_going.ANEW, "stars": auction_going.STARS, "late": auction_going.LATE, "star": auction_going.STAR,
                         "unspent": learned["unspent"]}  # fmt: skip
    return {
        "total": teams * size, "size": size, "xi": OUTFIELD + 1, "budget": budget, "going": model, "tiers": learned["model"]["tiers"] if learned else [],
        "players": {r["pid"]: {"walk": r["walk_away"], "exp": r["exp_price"], "rung": r["rung"],
                                "week": r["points"] / projection.PAST_WEEKS, "margin": r["margin"] / projection.PAST_WEEKS, "games": r["games"]} for r in rows},
        "star": auction_curves.STAR, "steady": auction_grades.STEADY, "cheap": auction_curves.CHEAP, "big": auction_curves.BIG, **facts,
    }  # fmt: skip


def bought(drafts: Sequence[Row]) -> dict[str, list[Row]]:
    """{pid: every price he has gone for}, the latest auction first, whether or not he then had a game."""
    out: dict[str, list[Row]] = {}
    for d in sorted(drafts, key=lambda d: d["season"], reverse=True):
        out.setdefault(d["pid"], []).append({"season": d["season"], "bid": d["bid"]})
    return out


def _by_room(rows: Sequence[Row], ladders: Mapping[str, auction_ladder.Bands], costs: Mapping[str, float]) -> list[Row]:
    """The price list's players with their ladder, what they should go for and the colour they have there, those with
    the most room under the price they are good for first."""
    told = []
    for r in (r for r in rows if r["pid"] in ladders):
        ladder, goes = ladders[r["pid"]], costs[r["pid"]]
        told.append({**r, "bands": ladder, "goes": goes, "level": auction_ladder.level(ladder, goes),
                     "good": auction_ladder.good_to(ladder), "room": auction_ladder.good_to(ladder) - goes})  # fmt: skip
    return sorted(told, key=lambda r: -r["room"])


def _careers(ahead: Row, lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row]) -> Row:
    """The stage of every career (auction_careers), with what the manager has said of a player."""
    said = {pid: p["career"] for pid, p in ahead["players"].items() if p.get("career")}
    return auction_careers.board(lines, drafts, said)


def board(drafts: Sequence[Row], seasons: Mapping[str, Points], ahead: Row | None, current: Mapping[str, Row],
          past: Sequence[tuple[str, Mapping[str, Row]]], season: str, teams: int, budget: float,
          idle: Mapping[str, int], clubs: Clubs | None = None) -> Row | None:  # fmt: skip
    """The auction price board for next season, or None when there is nothing to price it on (`priced`). `ahead` is the
    projection board; `past` the finished seasons' player lines, oldest first; `idle` the gameweeks since each player
    last had a game."""
    base = priced(drafts, seasons, ahead, current, past, season, teams, clubs)
    if not base or not ahead:
        return None
    rows, model, fit, size, weekly = (base[k] for k in ("rows", "model", "fit", "size", "weekly"))
    names = {pid: p["name"] for pid, p in ahead["players"].items()}
    learned = going(drafts, base["before"], budget, base["opening"])
    grades = auction_grades.graded(rows, base["histories"], idle)
    ladders, coloured, model_at = _bands(base)
    usual = _usual_spent(drafts)
    learned = learned and {**learned, "unspent": teams * budget - usual}
    costs = _goes(rows, learned, teams * size, {"money": usual, "purse": budget, "teams": teams})
    careers = _careers(ahead, base["lines"], drafts)
    facts = {"bought": bought(drafts), "zones": zones(base["histories"]), "last_big": last_big(drafts),
             "keepers": keepers_bought(drafts, base["histories"]), "unknown": unknown_buys(drafts, base["histories"]),
             "newcomer": newcomers(base, drafts), "expects": model_at}  # fmt: skip
    return {
        "curves": auction_curves.board(drafts, weekly, names), "coach": coach(rows, teams, size, budget, learned, facts),
        "grades": {"players": _told(careers["players"], grades, ladders)} if ladders else None, "coloured": coloured, "careers": {k: careers[k] for k in ("counts", "swing")},
        "going": learned, "ladders": _ladders(drafts), "dearest": DEAREST, "first": FIRST, "weights": base["weights"],
        "season": next_label(season), "through_gw": ahead["through_gw"], "teams": teams, "budget": budget,
        "size": size, "money": round(base["money"]), "replacement": {p: round(v) for p, v in base["repl"].items()},
        "market": {k: fit[k] for k in ("examples", "typical_miss", "rank_corr")},
        "players": _by_room(_shown(rows), ladders, costs), "keepers": _by_room(_keepers(rows), ladders, costs), "model": model,
    }  # fmt: skip
