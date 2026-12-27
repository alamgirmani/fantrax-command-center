"""The report on a finished auction: every manager's squad, judged by what could be known on the day.

Each buy is set against what such a player was going for at that moment (auction_going.price) and against the most he
was good for (auction_ladder). A squad gets no place in a table. What the model expects of a player has matched what he
gave about as well in both seasons it can be tried on, but squads leave an auction close together and one squad's luck
is larger than the gaps between them. So each gets the range its points should fall in and its `chances` against the
others, for the best eleven and for all the players it bought: DRAWS seasons are played, every player landing as far
from what is expected of him as players with his games on file have. `held` says how that went in past seasons.

What to expect of a player is the ladder's own view of him at the price he fetched. A player without games on file is
given what past newcomers gave, and is counted. Nothing that happened after the auction is used for any of it.

`looking_back` is the other half, once the season has been played or part of it: what every squad and buy went on to
give. The first auction on file has only that half, with no season before it to judge anybody by."""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics import (
    auction_base,
    auction_curves,
    auction_going,
    auction_grades,
    auction_ladder,
    auction_rungs,
    auction_worth,
)
from kbp.analytics.auction_base import Base, Day
from kbp.analytics.projection import PAST_WEEKS
from kbp.records import Row

LINES: Final = ("G", "D", "M", "F")
FEWEST: Final = {"G": 1, "D": 3, "M": 3, "F": 1}  # the fewest of each line a side may field
TOLD: Final = 3  # best and dearest buys named for each manager
LEFT: Final = 15  # players nobody bought that are listed
DRAWS: Final = 2000  # seasons played to see how the squads might come out
SEED: Final = 18
RANGE: Final = (10, 90)  # the part of them a range covers, in %
TOP: Final = 3  # places the chance is told for


def _buys(picks: Sequence[Row], day: Day) -> list[Row]:
    """Every sale in order: what he was `going` for then, the most he was `good` for, his `limit` and both in words
    (`worth`), his colour and his points a `week`."""
    known = {r["pid"]: r for r in day.rows}
    place, rung, pos = ({p: r[k] for p, r in known.items()} for k in ("place", "rung", "pos"))

    def price(m: Row) -> float:
        return auction_going.price(day.going, m["rung"], m["stage"], m["better"], m["room"], m["chased"])

    going = {m["pid"]: price(m) for m in auction_going.moments(picks, place, rung, pos, day.purse, day.fresh)}
    out = []
    for d in sorted(picks, key=lambda d: d["pick"]):
        r = known.get(d["pid"])
        told = {
            "new": True,
            "going": None,
            "good": None,
            "limit": None,
            "worth": None,
            "level": None,
            "grade": None,
            "week": day.newcomer["average"],
            "miss": day.newcomer["spread"],
        }
        if r:
            ladder = day.ladders[d["pid"]]
            told = {
                "new": False,
                "going": going[d["pid"]],
                "good": auction_ladder.good_to(ladder),
                "limit": auction_ladder.limit(ladder),
                "worth": auction_ladder.worth(ladder),
                "level": auction_ladder.level(ladder, d["bid"]),
                "grade": r["grade"],
                "week": auction_ladder.expected(r, day.model, d["bid"]),
                "miss": auction_ladder.miss(r, day.model),
            }
        out.append({**d, **told})
    return out


def side(squad: Sequence[Row]) -> list[Row]:
    """The best legal eleven of a squad: a keeper and ten outfielders, the fewest of each line first. Without a keeper
    it is ten men."""
    best = sorted(squad, key=lambda b: -b["week"])
    lines = {q: [b for b in best if b["pos"] == q] for q in LINES}
    chosen = [b for q in LINES for b in lines[q][: FEWEST[q]]]
    spare = [b for q, most in auction_worth.CAPS.items() for b in lines[q][FEWEST[q] : most]]
    open_places = auction_worth.OUTFIELD - sum(b["pos"] != "G" for b in chosen)
    return chosen + sorted(spare, key=lambda b: -b["week"])[:open_places]


def _past(buy: Row) -> float:
    """The dollars a buy went past his limit (auction_ladder.limit), the least bid being free of blame."""
    return 0.0 if buy["new"] else max(buy["bid"] - max(buy["limit"], auction_rungs.LEAST), 0.0)


def _money(squad: Sequence[Row], budget: float) -> Row:
    """What a squad cost: spent and left, against the going prices, past its players' limits, on its
    dearest."""
    spent, past = sum(b["bid"] for b in squad), [_past(b) for b in squad]
    return {
        "spent": spent,
        "left": budget - spent,
        "over": sum(b["bid"] - b["going"] for b in squad if not b["new"]),
        "past": sum(past),
        "n_past": sum(p > 0 for p in past),
        "top": sum(sorted((b["bid"] for b in squad), reverse=True)[:TOLD]) / spent if spent else 0.0,
    }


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
        "manager": manager,
        "squad": sorted(squad, key=lambda b: (LINES.index(b["pos"]), -b["bid"])),
        "players": len(squad),
        **_money(squad, budget),
        **_count(squad),
        "eleven": sum(b["week"] for b in eleven),
        "eleven_pids": [b["pid"] for b in eleven],
        "lines": _lines(eleven),
        "missing": _missing(squad),
        "best": bargains[:TOLD],
        "dearest": sorted((b for b in squad if _past(b)), key=_past, reverse=True)[:TOLD],
    }


def _elevens(weeks: np.ndarray, pos: Sequence[str]) -> np.ndarray:
    """The points of the best legal eleven (`side`) in each row of `weeks`, a column for each player of a squad."""
    line = {q: -np.sort(-weeks[:, [p == q for p in pos]], axis=1) for q in LINES}
    base = [line[q][:, : FEWEST[q]] for q in LINES]
    spare = np.concatenate([line[q][:, FEWEST[q] : most] for q, most in auction_worth.CAPS.items()], axis=1)
    places = auction_worth.OUTFIELD - sum(b.shape[1] for b in base[1:])
    return np.concatenate(base, axis=1).sum(axis=1) + (-np.sort(-spare, axis=1))[:, :places].sum(axis=1)


def _told(totals: np.ndarray) -> list[Row]:
    """For each squad (a row of `totals`, a column for each season played): the range and the chances."""
    place = (-totals).argsort(axis=0).argsort(axis=0)
    low, high = np.percentile(totals, RANGE, axis=1)
    return [
        {
            "said": float(mine.mean()),
            "low": float(a),
            "high": float(b),
            "best": float((p == 0).mean()),
            "top": float((p < TOP).mean()),
        }
        for mine, a, b, p in zip(totals, low, high, place, strict=True)
    ]


def _played(squad: Sequence[Row], rng: np.random.Generator) -> np.ndarray:
    """What each player of a squad gives a week in each of DRAWS seasons."""
    week, miss = (np.array([b[k] for b in squad]) for k in ("week", "miss"))
    return week + miss * rng.standard_normal((DRAWS, len(week)))


def _against(s: Row, usual: Mapping[str, float]) -> Row:
    """A squad's starters line by line against the league's average, with its `strong` and `weak` line."""
    off = {q: s["lines"][q] - usual[q] for q in LINES}
    return {"against": off, "strong": max(LINES, key=off.__getitem__), "weak": min(LINES, key=off.__getitem__)}


def chances(squads: list[Row]) -> list[Row]:
    """The squads with the range and the chances of their `eleven` and of `all` they bought, the best squad first, and
    each line set against the league's average."""
    rng = np.random.default_rng(SEED)
    drawn = [_played(s["squad"], rng) for s in squads]
    elevens = _told(np.array([_elevens(d, [b["pos"] for b in s["squad"]]) for d, s in zip(drawn, squads, strict=True)]))
    whole = _told(np.array([d.sum(axis=1) for d in drawn]))
    usual = {q: float(np.mean([s["lines"][q] for s in squads])) for q in LINES}
    out = [
        {**s, "chances": {"eleven": e, "all": a}, **_against(s, usual)}
        for s, e, a in zip(squads, elevens, whole, strict=True)
    ]
    return sorted(out, key=lambda s: -s["chances"]["all"]["said"])


def _unsold(day: Day, sold: set[str], names: Mapping[str, str]) -> list[Row]:
    """Everybody nobody bought, by what he should give for the least bid."""
    free = [
        {
            "pid": r["pid"],
            "name": names.get(r["pid"], r["pid"]),
            "pos": r["pos"],
            "grade": r["grade"],
            "good": auction_ladder.good_to(day.ladders[r["pid"]]),
            "week": auction_ladder.expected(r, day.model, auction_rungs.LEAST),
        }
        for r in day.rows
        if r["pid"] not in sold
    ]
    return sorted(free, key=lambda r: -r["week"])


def _left(best: Sequence[Row], since: Mapping[str, Row] | None) -> Row:
    """The first of the unsold (`left`): whom to look at on waivers. `since` {pid: {games, gave}} is what came of them
    once the season is on: those without a game would only take the places of others, so they are named apart (`idle`).
    Why they did not play is not on file: some had left, some were injured."""
    if since is None:
        return {"left": best[:LEFT], "idle": []}
    left: list[Row] = []
    idle: list[str] = []
    for r in best:
        came = since.get(r["pid"], {"games": 0})
        if came["games"]:
            left.append({**r, **came})
        else:
            idle.append(r["name"])
        if len(left) == LEFT:
            break
    return {"left": left, "idle": idle}


def _since(base: Base, came: Mapping[str, Mapping[str, float]], season: str) -> dict[str, Row] | None:
    """{pid: {games, gave}}: the games of everybody in `season` and the points a week he gave, or None before it
    starts."""
    now = {s: lines for s, lines, _ in base.lines}.get(season)
    if now is None or season not in came:
        return None
    return {pid: {"games": round(r["gp"]), "gave": came[season][pid]} for pid, r in now.items() if pid in came[season]}


def _gave(squad: Sequence[Row], came: Mapping[str, float], stand_in: float) -> dict[str, float]:
    """What a squad went on to give a week: its best eleven, and everybody in it."""
    week = np.array([came.get(b["pid"], stand_in) for b in squad])
    return {"eleven": float(_elevens(week[None], [b["pos"] for b in squad])[0]), "all": float(week.sum())}


def held(past: Mapping[str, Row], came: Mapping[str, Mapping[str, float]], stand_in: float) -> list[Row]:
    """How past reports held, for the `eleven` and for `all`: how many squads landed in their range (`inside`), and how
    far their order matched the one they came out in (`match`): 1 the same, 0 chance, below 0 the wrong way round.
    `came` is auction_base.came."""
    out = []
    for season, report in past.items():
        squads = report["squads"]
        gave = [_gave(s["squad"], came[season], stand_in) for s in squads]
        row: Row = {"season": season, "squads": len(squads)}
        for key in ("eleven", "all"):
            told = [s["chances"][key] for s in squads]
            inside = sum(t["low"] <= g[key] <= t["high"] for t, g in zip(told, gave, strict=True))
            match = float(stats.spearmanr([t["said"] for t in told], [g[key] for g in gave]).statistic)
            row[key] = {"inside": inside, "match": match}
        out.append(row)
    return out


def _hindsight(manager: str, squad: Sequence[Row], budget: float) -> Row:
    """What a squad cost and gave, with the buys that gave the most beyond what their price usually buys, and those that
    fell the furthest short of it among the ones that cost real money (over auction_curves.CHEAP). Nobody is both."""
    order, spent = sorted(squad, key=lambda b: -b["over"]), sum(b["bid"] for b in squad)
    gave, dear = {b["pid"]: b["gave"] for b in squad}, [b for b in order if b["bid"] > auction_curves.CHEAP]
    return {
        "manager": manager,
        "players": len(squad),
        "spent": spent,
        "left": budget - spent,
        **_gave(squad, gave, 0.0),
        "best": [b for b in order if b["over"] > 0][:TOLD],
        "worst": [b for b in reversed(dear) if b["over"] < 0][:TOLD],
    }


def looking_back(
    picks: Sequence[Row], came: Mapping[str, float], stand_in: float, usual: Row, budget: float
) -> list[Row]:
    """What each squad's players went on to give a week, whoever held them by then and with a stand-in for the weeks
    they missed, the best squad first; `over` is a buy's points beyond what its price usually buys (`usual`)."""
    buys = []
    for d in picks:
        gave = came.get(d["pid"], stand_in)
        buys.append({**d, "gave": gave, "over": gave - auction_curves.usually(usual, d["bid"])})
    squads = [_hindsight(m, [b for b in buys if b["manager"] == m], budget) for m in {b["manager"] for b in buys}]
    return sorted(squads, key=lambda s: (-s["all"], s["manager"]))


def usual(drafts: Sequence[Row], came: Mapping[str, Mapping[str, float]], stand_in: float) -> Row:
    """What a price usually buys, over every auction on file."""
    buys = [(d["bid"], came[d["season"]].get(d["pid"], stand_in)) for d in drafts if d["season"] in came]
    return auction_curves.rate([b for b, _ in buys], [g for _, g in buys])


def _others(base: Base, drafts: Sequence[Row], season: str, budget: float, names: Mapping[str, str]) -> dict[str, Row]:
    """The reports on the auctions on file but that of `season`, each as it would have been told on its day."""
    sold = {s: [d for d in drafts if d["season"] == s] for s in base.days if s != season}
    told = {
        s: board(auction_base.on_the_day(base, drafts, s, budget), sales, s, budget, names) for s, sales in sold.items()
    }
    return {s: r for s, r in told.items() if r}


def full(
    base: Base, drafts: Sequence[Row], picks: Sequence[Row], season: str, budget: float, names: Mapping[str, str]
) -> Row | None:
    """The whole report on one auction: what could be said on the day, how such reports `held` in the other seasons, and
    what came of it (`back`, over so many `weeks` while the season is going). None when neither half can be told."""
    came, free = auction_base.came(base, drafts), base.stand_in
    day, since = auction_base.on_the_day(base, drafts, season, budget), _since(base, came, season)
    now = board(day, picks, season, budget, names, since)
    back = looking_back(picks, came[season], free, usual(drafts, came, free), budget) if season in came else None
    if not now and not back:
        return None
    facts = {"season": season, "sold": len(picks), "spent": sum(d["bid"] for d in picks), "top": TOP, "squads": []}
    weeks = {s: n for s, _, n in base.lines}.get(season)
    return {
        **facts,
        **(now or {}),
        "back": back,
        "cheap": auction_curves.CHEAP,
        "weeks": weeks if weeks != PAST_WEEKS else None,
        "held": held(_others(base, drafts, season, budget, names), came, free),
    }


def board(
    day: Day | None,
    picks: Sequence[Row],
    season: str,
    budget: float,
    names: Mapping[str, str],
    since: Mapping[str, Row] | None = None,
) -> Row | None:
    """The report on the auction `picks` {pick, pid, name, pos, manager, bid}, or None when it cannot be priced. `day`
    is auction_base.on_the_day, and `since` is what came of the players nobody bought."""
    if day is None or not picks:
        return None
    buys = _buys(picks, day)
    managers = sorted({b["manager"] for b in buys})
    squads = chances([_squad(m, [b for b in buys if b["manager"] == m], budget) for m in managers])
    return {
        "season": season,
        "squads": squads,
        "sold": len(buys),
        **_left(_unsold(day, {b["pid"] for b in buys}, names), since),
        **{k: sum(s[k] for s in squads) for k in ("spent", "over", "new")},
        "star": auction_curves.STAR,
        "steady": auction_grades.STEADY,
        "top": TOP,
    }
