"""The report on a finished auction: every manager's squad, judged by what could be known on the day.

Each buy is set against what such a player was going for at that moment (auction_going.price) and against the most he
was good for (auction_ladder), and each squad by the points a week its best eleven should give, line by line against
the league's average. What to expect of a player is the ladder's own view of him at the price he fetched. A player
without games on file is given what past newcomers gave on average, and is counted, so a squad full of them can be read
with care. Nothing that happened after the auction is used."""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import auction_curves, auction_going, auction_grades, auction_ladder, auction_prices
from kbp.records import Row

LINES: Final = ("G", "D", "M", "F")
FEWEST: Final = {"G": 1, "D": 3, "M": 3, "F": 1}  # the fewest of each line a side may field
TOLD: Final = 3  # best and dearest buys named for each manager
LEFT: Final = 15  # players nobody bought that are listed


def _buys(picks: Sequence[Row], day: Row) -> list[Row]:
    """Every sale in order: what he was `going` for then, the most he was `good` for, his colour and his points a `week`."""
    known = {r["pid"]: r for r in day["rows"]}
    place, rung, pos = ({p: r[k] for p, r in known.items()} for k in ("place", "rung", "pos"))
    price = lambda m: auction_going.price(day["going"], m["rung"], m["stage"], m["better"])  # noqa: E731
    going = {m["pid"]: price(m) for m in auction_going.moments(picks, place, rung, pos)}
    newcomer = day["unknown"]["average"] if day["unknown"] else day["stand_in"]
    out = []
    for d in sorted(picks, key=lambda d: d["pick"]):
        r = known.get(d["pid"])
        told = {"new": True, "going": None, "good": None, "level": None, "grade": None, "week": newcomer}
        if r:
            ladder = day["ladders"][d["pid"]]
            told = {"new": False, "going": going[d["pid"]], "good": auction_ladder.good_to(ladder), "level": auction_ladder.level(ladder, d["bid"]),
                    "grade": r["grade"], "week": auction_ladder.expected(r, day["model"], d["bid"])}  # fmt: skip
        out.append({**d, **told})
    return out


def side(squad: Sequence[Row]) -> list[Row]:
    """The best legal eleven of a squad: a keeper and ten outfielders, the fewest of each line first. Without a keeper it
    is ten men."""
    best = sorted(squad, key=lambda b: -b["week"])
    lines = {q: [b for b in best if b["pos"] == q] for q in LINES}
    chosen = [b for q in LINES for b in lines[q][: FEWEST[q]]]
    spare = [b for q, most in auction_prices.CAPS.items() for b in lines[q][FEWEST[q] : most]]
    open_places = auction_prices.OUTFIELD - sum(b["pos"] != "G" for b in chosen)
    return chosen + sorted(spare, key=lambda b: -b["week"])[:open_places]


def _past(buy: Row) -> float:
    """The dollars a buy went past the most he was good for, the least bid being free of blame."""
    return 0.0 if buy["new"] else max(buy["bid"] - max(buy["good"], auction_prices.LEAST), 0.0)


def _money(squad: Sequence[Row], budget: float) -> Row:
    """What a squad cost: spent and left, against the going prices, past what its players were good for, on its dearest."""
    spent, past = sum(b["bid"] for b in squad), [_past(b) for b in squad]
    return {
        "spent": spent, "left": budget - spent, "over": sum(b["bid"] - b["going"] for b in squad if not b["new"]),
        "past": sum(past), "n_past": sum(p > 0 for p in past),
        "top": sum(sorted((b["bid"] for b in squad), reverse=True)[:TOLD]) / spent if spent else 0.0,
    }  # fmt: skip


def _lines(eleven: Sequence[Row]) -> dict[str, float]:
    """The points a week each starter gives, line by line."""
    weeks = {q: [b["week"] for b in eleven if b["pos"] == q] for q in LINES}
    return {q: float(np.mean(w)) if w else 0.0 for q, w in weeks.items()}


def _count(squad: Sequence[Row]) -> dict[str, int]:
    """How many of a squad have no record, should give a star's points, or a steady starter's or more."""
    return {
        "new": sum(b["new"] for b in squad),
        "stars": sum(b["week"] >= auction_curves.STAR for b in squad),
        "steady": sum(b["week"] >= auction_grades.STEADY for b in squad),
    }


def _missing(squad: Sequence[Row]) -> list[str]:
    """The starters a squad is short of."""
    held = Counter(b["pos"] for b in squad)
    return [q for q in LINES for _ in range(max(FEWEST[q] - held[q], 0))]


def _squad(manager: str, squad: Sequence[Row], budget: float) -> Row:
    eleven = side(squad)
    bargains = sorted((b for b in squad if not b["new"] and b["good"] > b["bid"]), key=lambda b: b["bid"] - b["good"])
    return {
        "manager": manager, "squad": sorted(squad, key=lambda b: (LINES.index(b["pos"]), -b["bid"])), "players": len(squad),
        **_money(squad, budget), **_count(squad),
        "eleven": sum(b["week"] for b in eleven), "eleven_pids": [b["pid"] for b in eleven], "lines": _lines(eleven), "missing": _missing(squad),
        "best": bargains[:TOLD], "dearest": sorted((b for b in squad if _past(b)), key=_past, reverse=True)[:TOLD],
    }  # fmt: skip


def _ranked(squads: list[Row]) -> list[Row]:
    """The squads by their best eleven, each line set against the league's average."""
    usual = {q: float(np.mean([s["lines"][q] for s in squads])) for q in LINES}
    squads.sort(key=lambda s: -s["eleven"])
    for rank, s in enumerate(squads, 1):
        against = {q: s["lines"][q] - usual[q] for q in LINES}
        s |= {"rank": rank, "against": against, "strong": max(LINES, key=against.__getitem__), "weak": min(LINES, key=against.__getitem__)}  # fmt: skip
    return squads


def _left(day: Row, sold: set[str], names: Mapping[str, str]) -> list[Row]:
    """The best players nobody bought, by what they should give for the least bid: whom to look at on waivers first."""
    free = [{"pid": r["pid"], "name": names.get(r["pid"], r["pid"]), "pos": r["pos"], "grade": r["grade"],
             "good": auction_ladder.good_to(day["ladders"][r["pid"]]), "week": auction_ladder.expected(r, day["model"], auction_prices.LEAST)}
            for r in day["rows"] if r["pid"] not in sold]  # fmt: skip
    return sorted(free, key=lambda r: -r["week"])[:LEFT]


def held(ranked: Mapping[str, Row], came: Mapping[str, Mapping[str, float]]) -> list[Row]:
    """Whether the order of past reports held: for each season, how far the squads' best elevens as told matched the ones
    they gave (`came`, {season: {manager: points a week}}), 1 for the same order, 0 for none."""
    out = []
    for season, report in ranked.items():
        said = [(s["eleven"], came[season][s["manager"]]) for s in report["squads"]]
        out.append({"season": season, "match": float(stats.spearmanr(said).statistic)})
    return out


def board(day: Row | None, picks: Sequence[Row], season: str, budget: float, names: Mapping[str, str]) -> Row | None:
    """The report on the auction `picks` {pick, pid, name, pos, manager, bid}, or None when it cannot be priced. `day` is
    auction_prices.on_the_day."""
    if day is None or not picks:
        return None
    buys = _buys(picks, day)
    managers = sorted({b["manager"] for b in buys})
    squads = _ranked([_squad(m, [b for b in buys if b["manager"] == m], budget) for m in managers])
    return {
        "season": season, "squads": squads, "sold": len(buys), "left": _left(day, {b["pid"] for b in buys}, names),
        **{k: sum(s[k] for s in squads) for k in ("spent", "over", "new")}, "star": auction_curves.STAR, "steady": auction_grades.STEADY,
    }  # fmt: skip
