"""Where each player stands on the ladder of a draft's prices: by his value, by what the league has paid for him and by
what the room is expected to pay, for the next draft and, learned from the other drafts only, for each past one."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from kbp.analytics import (
    auction_cases,
    auction_fair,
    auction_going,
    auction_market,
    auction_worth,
)
from kbp.analytics.auction_given import Given
from kbp.records import Row

LEAST: Final = 1.0  # the league's lowest bid, and the only lowest price there is


@dataclass(frozen=True)
class Known:
    """What can be known before a draft: the players with the price to expect (`rows`), the `value` of each, what the
    league has `paid` for them, the price `curve` of the draft before, the `most` each position has fetched and how many
    players the draft sells (`sold`)."""

    rows: Sequence[Row]
    value: Mapping[str, float]
    paid: Mapping[str, float]
    curve: Row
    most: Mapping[str, float]
    sold: int


@dataclass(frozen=True)
class Learned:
    """What past drafts teach: how projections come out (`model`), what the room pays (`fit`), the `money` a draft has
    for points, the price `curve` of the last one and how much the room's side counts (`weights`)."""

    model: Row
    fit: Row
    money: float
    curve: Row
    weights: Mapping[str, float]


def paid_before(drafts: Sequence[Row], season: str) -> dict[str, float]:
    """What the league has paid for each player in the drafts up to `season`, on average, nothing when nobody bid."""
    seasons = {d["season"] for d in drafts if d["season"] <= season}
    out: dict[str, float] = {}
    for d in (d for d in drafts if d["season"] in seasons):
        out[d["pid"]] = out.get(d["pid"], 0.0) + d["bid"] / len(seasons)
    return out


def dearest(drafts: Sequence[Row]) -> dict[str, float]:
    """{position: the most any player there has fetched}. No keeper goes for an outfield star's price, however good."""
    return {pos: max(d["bid"] for d in drafts if d["pos"] == pos) for pos in {d["pos"] for d in drafts}}


def weights(known: Sequence[Known]) -> dict[str, float]:
    """How much the room's side counts, learned from the drafts in `known`: in the place the `room` gives a player, what
    it would pay against his value, by the prices that were paid; and in his `fair` place, what the league had paid for
    him against his value, by the points he went on to give."""

    def case(d: Known, market: str, came: str) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
        side = d.paid if market == "paid" else {r["pid"]: r["exp_price"] for r in d.rows}
        return (
            dict(d.value),
            {p: side.get(p, 0.0) for p in d.value},
            {r["pid"]: r[came] for r in d.rows if came != "bid" or r["bid"]},
        )

    return {
        "room": auction_going.best_weight([case(d, "exp_price", "bid") for d in known]),
        "fair": auction_going.best_weight([case(d, "paid", "finish") for d in known]),
    }


def _climbed(known: Known, sides: Mapping[str, float]) -> list[Row]:
    """The players with their prices from the ladder of the draft before: `fair`, the rung of the place his value and
    what the league has paid for him over the seasons give him together, and `rung`, that of the `place` the room gives
    him, where his going price starts. Nobody past the last place a draft sells is expected to go for more than the
    least, though the price fit, learned from players who were bought, would say so. Nor does anybody cost more than the
    most his position has fetched. `sides` says how much the room's side counts in each (`weights`)."""
    rows, value = known.rows, known.value

    def rungs(place: Mapping[str, int]) -> dict[str, float]:
        ladder = auction_going.rungs(place, known.curve)
        return {r["pid"]: min(ladder[r["pid"]], known.most.get(r["pos"], np.inf)) for r in rows}

    fair = rungs(auction_going.blended(value, {p: known.paid.get(p, 0.0) for p in value}, sides["fair"]))
    place = auction_going.blended(value, {r["pid"]: r["exp_price"] for r in rows}, sides["room"])
    rung = rungs(place)
    price = {r["pid"]: r["exp_price"] if place[r["pid"]] <= known.sold else LEAST for r in rows}
    return [
        {
            **r,
            "exp_price": price[p],
            "value": value[p],
            "fair": fair[p],
            "place": place[p],
            "rung": rung[p],
            "walk_away": max(1, round(fair[p])),
            "edge": round(fair[p] - price[p], 1),
        }
        for r in rows
        if (p := r["pid"])
    ]


UNSOLD: Final[Row] = {"bid": None, "manager": None}


def _expected(given: Given, live: Mapping[str, Row], learned: Learned) -> dict[str, Row]:
    """{pid: the price to expect, what he last went for and to whom, and whether he `flop`ped since}."""
    seen = auction_market.seen(live, given.current, given.teams, learned.money, given.weeks_left)
    last = dict.fromkeys(live, UNSOLD) | {d["pid"]: d for d in given.last}
    worth = np.array([seen.get(pid, 0.0) for pid in live])
    paid = np.array([last[pid]["bid"] or 0.0 for pid in live])
    price = auction_market.expected(learned.fit, worth, paid, [p["pos"] for p in live.values()])
    return {
        pid: {
            "exp_price": float(cost),
            "flop": auction_market.flopped(bid, was),
            "last_price": last[pid]["bid"],
            "last_owner": last[pid]["manager"],
        }
        for pid, cost, bid, was in zip(live, price, paid, worth, strict=True)
    }


def players(given: Given, projected: Mapping[str, Row], learned: Learned) -> tuple[list[Row], dict[str, float]]:
    """Every `projected` player priced for next season, best edge first, and each position's replacement points."""
    live = {pid: p for pid, p in projected.items() if p["points"] > 0}
    points = {pid: (p["pos"], p["points"]) for pid, p in live.items()}
    margins, repl = auction_cases.ahead(live, points, given.teams)
    expected = _expected(given, live, learned)
    rows = [
        {
            "pid": pid,
            **{k: p[k] for k in ("name", "team", "pos", "points", "ppg", "avail")},
            "note": p.get("note"),
            "margin": margins[pid],
            "told": [p["ppg"], min(p["avail"], 1.0) * p["plays"]] if p.get("told") else None,
            "odds": round(auction_fair.odds(margins[pid], learned.model), 2),
            **expected[pid],
        }
        for pid, p in live.items()
    ]
    known = Known(
        rows=rows,
        value=dict(zip(margins, auction_fair.upside(list(margins.values()), learned.model).tolist(), strict=True)),
        paid=paid_before(given.drafts, given.season),
        curve=learned.curve,
        most=dearest(given.drafts),
        sold=len(given.last),
    )
    return sorted(_climbed(known, learned.weights), key=lambda r: -r["edge"]), repl


def _as_known(cases: Sequence[Row], known: tuple[dict[str, float], dict[str, float]], market: Row) -> list[Row]:
    """Past cases with the price to expect from what the bidders could see (`known`: worth, last price)."""
    was, paid = ([k.get(c["pid"], 0.0) for c in cases] for k in known)
    price = auction_market.expected(market, np.array(was), np.array(paid), [c["pos"] for c in cases]).tolist()
    return [
        {**c, "exp_price": p, "last_price": last or None, "flop": auction_market.flopped(last, w)}
        for c, p, w, last in zip(cases, price, was, paid, strict=True)
    ]


def _learned_elsewhere(tests: Mapping[str, Row], ex: Sequence[Row], season: str) -> tuple[Row | None, list[Row]]:
    """(how projections come out, the examples of what the room pays), from every draft but the one of `season`."""
    cases = [c for s, o in tests.items() if s != season for c in o["cases"]]
    return auction_fair.fit(cases), [e for e in ex if e["season"] != season]


def _seen_before(
    given: Given, tests: Mapping[str, Row], ex: Sequence[Row], season: str, curve: Row | None = None
) -> Known | None:
    """What could be known before the past draft of `season`, learning from the other drafts only: the cases of
    `past_cases` with their expected price and whether each had `flop`ped. None without another draft to learn from, or
    one before it to take the prices' ladder from (`curve` stands in for the first)."""
    known = auction_market.known_before(given.drafts, given.seasons, season, given.teams)
    model, market = _learned_elsewhere(tests, ex, season)
    curve = (auction_going.ladder(list(known[1].values())) if known else None) or curve
    if known is None or model is None or curve is None:
        return None
    rows = _as_known(tests[season]["cases"], known, auction_market.fit_market(market))
    earlier = [d for d in given.drafts if d["season"] < season]
    value = auction_fair.upside([r["margin"] for r in rows], model).tolist()
    return Known(
        rows=rows,
        value=dict(zip([r["pid"] for r in rows], value, strict=True)),
        paid=paid_before(earlier, season),
        curve=curve,
        most=dearest(earlier),
        sold=len(auction_worth.drafted(given.drafts, season)),
    )


def next_ladder(given: Given) -> Row | None:
    """The ladder of the auction after the first one, which stands in for one before it: prices have run alike from year
    to year."""
    _, *later = sorted({d["season"] for d in given.drafts})
    return auction_going.ladder([d["bid"] for d in auction_worth.drafted(given.drafts, later[0])]) if later else None


def opened(given: Given, tests: Mapping[str, Row], ex: Sequence[Row], seen: Mapping[str, Known]) -> list[Row]:
    """The players of the first auction on file as they could have been placed before it, from the seasons before it,
    and learned from the later ones. None without a season before it or an auction after."""
    curve, first = next_ladder(given), given.lines[0]
    if not given.earlier or curve is None:
        return []
    case = auction_cases.past_cases(given.drafts, [*given.earlier, first], given.teams)
    points = {p.season: {pid: (v["pos"], v["pts"]) for pid, v in p.players.items()} for p in given.earlier}
    then = replace(given, seasons={**points, **given.seasons})
    known = _seen_before(then, {**tests, **case}, ex, first.season, curve) if case else None
    return _climbed(known, weights(list(seen.values()))) if known else []


def before_each(
    given: Given, tests: Mapping[str, Row], ex: Sequence[Row], told: Callable[[str], Mapping[str, Row]]
) -> tuple[dict[str, list[Row]], dict[str, Known]]:
    """({season: the players of that draft on the ladder as they could have been placed before it, with the weights of
    the other drafts}, what could be known before each). `told` is what else the room could go by before a season."""
    seen = {s: d for s in tests if (d := _seen_before(given, tests, ex, s))}
    out = {}
    for s, known in seen.items():
        out[s] = stepped(_climbed(known, weights([o for q, o in seen.items() if q != s])), told(s))
    return out, seen


def stepped(rows: Sequence[Row], known: Mapping[str, Row]) -> list[Row]:
    """The players with their rung on the ladder kept as a `step`, and what else the room goes by."""
    return [{**r, "step": r["rung"], **known[r["pid"]]} for r in rows]
