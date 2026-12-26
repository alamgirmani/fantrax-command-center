"""Where each player stands on the ladder of a draft's prices: by his value, by what the league has paid for him and by
what the room is expected to pay, for the next draft and, learned from the other drafts only, for each past one."""

from collections.abc import Callable, Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics import (
    auction_cases,
    auction_fair,
    auction_going,
    auction_market,
    auction_plays,
    auction_worth,
)
from kbp.analytics.auction_plays import Plays
from kbp.analytics.auction_worth import Points
from kbp.records import Row

LEAST: Final = 1.0  # the league's lowest bid, and the only lowest price there is


def _row(pid: str, p: Row, margin: float, chance: float, cost: float, paid: Row | None, seen: float) -> Row:
    return {
        "pid": pid,
        "name": p["name"],
        "team": p["team"],
        "pos": p["pos"],
        "points": p["points"],
        "ppg": p["ppg"],
        "avail": p["avail"],
        "note": p.get("note"),
        "margin": margin,
        "odds": round(chance, 2),
        "exp_price": cost,
        "flop": auction_market.flopped(paid["bid"] if paid else 0.0, seen),
        "last_price": paid["bid"] if paid else None,
        "last_owner": paid["manager"] if paid else None,
    }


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


def _weights(known: Sequence[Row]) -> dict[str, float]:
    """How much the room's side counts, learned from the drafts in `known`: in the place the `room` gives a player, what
    it would pay against his value, by the prices that were paid; and in his `fair` place, what the league had paid for
    him against his value, by the points he went on to give."""

    def case(d: Row, market: str, came: str) -> tuple[dict, dict, dict]:
        value = dict(zip([r["pid"] for r in d["rows"]], d["value"], strict=True))
        side = d["paid"] if market == "paid" else {r["pid"]: r["exp_price"] for r in d["rows"]}
        return (
            value,
            {p: side.get(p, 0.0) for p in value},
            {r["pid"]: r[came] for r in d["rows"] if came != "bid" or r["bid"]},
        )

    return {
        "room": auction_going.best_weight([case(d, "exp_price", "bid") for d in known]),
        "fair": auction_going.best_weight([case(d, "paid", "finish") for d in known]),
    }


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
    the room gives him, where his going price starts. A draft sells `sold` players: nobody past that place is expected
    to go for more than the least, though the price fit, learned from players who were bought, would say so. Nor does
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


def players(
    projected: Mapping[str, Row],
    current: Mapping[str, Row],
    last: Sequence[Row],
    fit: Row,
    model: Row,
    teams: int,
    money: float,
    weeks_left: int,
    curve: Row,
    history: Mapping[str, float],
    most: Mapping[str, float],
    weights: Mapping[str, float],
    plays: Plays | None,
) -> tuple[list[Row], dict[str, float]]:
    """Every projected player priced for next season, best edge first, and each position's replacement points."""
    live = {pid: p for pid, p in auction_plays.rested(projected, plays).items() if p["points"] > 0}
    points = {pid: (p["pos"], p["points"]) for pid, p in live.items()}
    margins, repl = auction_cases.ahead(live, points, teams)
    value = dict(zip(margins, auction_fair.upside(list(margins.values()), model).tolist(), strict=True))
    seen = auction_market.seen(live, current, teams, money, weeks_left)
    paid = {d["pid"]: d for d in last}
    pids = list(live)
    price = auction_market.expected(
        fit,
        np.array([seen.get(p, 0.0) for p in pids]),
        np.array([paid[p]["bid"] if p in paid else 0.0 for p in pids]),
        [live[p]["pos"] for p in pids],
    )
    rows = [
        _row(
            pid,
            live[pid],
            margins[pid],
            auction_fair.odds(margins[pid], model),
            float(c),
            paid.get(pid),
            seen.get(pid, 0.0),
        )
        for pid, c in zip(pids, price, strict=True)
    ]
    return sorted(_climbed(rows, value, history, curve, len(last), most, weights), key=lambda r: -r["edge"]), repl


def _as_known(cases: Sequence[Row], known: tuple[dict, dict], market: Row) -> list[Row]:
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
    drafts: Sequence[Row],
    seasons: Mapping[str, Points],
    tests: Mapping[str, Row],
    ex: Sequence[Row],
    season: str,
    teams: int,
) -> Row | None:
    """What could be known before a past draft, learning from the other drafts only: each case of `past_cases` with its
    expected price and whether he had `flop`ped, his `value`, what had been `paid` for him, the price `curve` of the
    draft before and the `most` each position had fetched. None without another draft to learn from or one before it."""
    known = auction_market.known_before(drafts, seasons, season, teams)
    model, market = _learned_elsewhere(tests, ex, season)
    curve = auction_going.ladder(list(known[1].values())) if known else None
    if known is None or model is None or curve is None:
        return None
    rows = _as_known(tests[season]["cases"], known, auction_market.fit_market(market))
    earlier = [d for d in drafts if d["season"] < season]
    return {
        "rows": rows,
        "value": auction_fair.upside([r["margin"] for r in rows], model).tolist(),
        "curve": curve,
        "paid": paid_before(earlier, season),
        "most": dearest(earlier),
        "sold": len(auction_worth.drafted(drafts, season)),
    }


def before_each(
    drafts: Sequence[Row],
    seasons: Mapping[str, Points],
    tests: Mapping[str, Row],
    ex: Sequence[Row],
    teams: int,
    told: Callable[[str], Mapping[str, Row]],
) -> tuple[dict[str, list[Row]], dict[str, float]]:
    """({season: the players of that draft on the ladder as they could have been placed before it, with the weights of
    the other drafts}, the weights learned from them all). `told` is what else the room could go by before a season."""
    seen = {s: d for s in tests if (d := _seen_before(drafts, seasons, tests, ex, s, teams))}
    out = {}
    for s, d in seen.items():
        value = dict(zip([r["pid"] for r in d["rows"]], d["value"], strict=True))
        weights = _weights([o for q, o in seen.items() if q != s])
        out[s] = stepped(_climbed(d["rows"], value, d["paid"], d["curve"], d["sold"], d["most"], weights), told(s))
    return out, _weights(list(seen.values()))


def stepped(rows: Sequence[Row], known: Mapping[str, Row]) -> list[Row]:
    """The players with their rung on the ladder kept as a `step`, and what else the room goes by."""
    return [{**r, "step": r["rung"], **known[r["pid"]]} for r in rows]
