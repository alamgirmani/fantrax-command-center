"""Everything the auction boards rest on, worked out once (`priced`), and what it says of one auction (`on_the_day`)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import chain

import numpy as np

from kbp import season_name
from kbp.analytics import (
    auction_cases,
    auction_facts,
    auction_going,
    auction_grades,
    auction_ladder,
    auction_market,
    auction_paid,
    auction_phase,
    auction_plays,
    auction_rungs,
    auction_sales,
    auction_value,
    auction_worth,
    projection,
)
from kbp.analytics.auction_given import Given, Played
from kbp.analytics.auction_worth import Points
from kbp.records import Row

type Placed = tuple[list[Row], list[Row]]  # the first auction's players: to learn what the room pays, and placed by it
type ByLeftOut = dict[str | None, list[Row]]  # the same by the auction they were placed without, None for all


def _size(picks: Sequence[Row]) -> int:
    """The squad size: the most players any manager bought in the draft."""
    return max(sum(1 for d in picks if d["manager"] == m) for m in {d["manager"] for d in picks})


def _weekly(
    drafts: Sequence[Row], seasons: Mapping[str, Points], season: str, weeks: int
) -> dict[str, dict[str, float]]:
    """Each drafted season's {pid: points a week}; `season` is the one still going, `weeks` gameweeks in."""
    played = {s: weeks if s == season else projection.PAST_WEEKS for s in seasons if auction_worth.drafted(drafts, s)}
    return {s: {pid: pts / n for pid, (_, pts) in seasons[s].items()} for s, n in played.items()}


def usual_spent(drafts: Sequence[Row]) -> float:
    """What the room spends in an auction, on average: it has never been $10 off it."""
    return float(
        np.mean([sum(d["bid"] for d in auction_worth.drafted(drafts, s)) for s in {d["season"] for d in drafts}])
    )


def _usual_money(drafts: Sequence[Row]) -> float:
    return float(
        np.mean([auction_worth.money(auction_worth.drafted(drafts, s)) for s in {d["season"] for d in drafts}])
    )


def _seasons_played(
    lines: Sequence[Played], seasons: Mapping[str, Points]
) -> dict[str, dict[str, tuple[float, float]]]:
    """Each season's {pid: (points a week, share of the weeks played)}. A player who has left the league since has
    points but no games on file: he is taken to have played every week."""
    out = {}
    for season, now, weeks in lines:
        games = {p: v["gp"] / weeks for p, v in now.items()}
        out[season] = {p: (pts / weeks, games.get(p, 1.0 if pts else 0.0)) for p, (_, pts) in seasons[season].items()}
    return out


@dataclass(frozen=True)
class Base:
    """Everything next season's prices rest on: the priced `rows`, each position's replacement points (`repl`), the
    `model` of how projections come out, the `fit` of what the room pays, the `money` a draft has for points, how much
    the room's side counts (`weights`), each past draft's players as priced `before` it, those of the `first` auction on
    file, by the auction they were placed without (None for all), every season's `lines`, what
    was to be said of each auction's players (`values`, by season, the next one's too: auction_value.settled), each
    player's seasons (`histories`), the points a week the best player left free gives over the seasons played
    (`stand_in`), the squad `size` and each season's points a week (`weekly`).

    `stand_in` comes from what was played because a projection puts everybody closer to the average than a season does,
    the free ones too, so it says too little."""

    rows: list[Row]
    repl: dict[str, float]
    model: Row
    fit: Row
    money: float
    weights: Mapping[str, float]
    before: dict[str, list[Row]]
    first: ByLeftOut
    lines: list[Played]
    histories: Mapping[str, Sequence[Row]]
    stand_in: float
    size: int
    weekly: dict[str, dict[str, float]]
    values: dict[str, dict[str, Row]]
    played: list[Played]

    @property
    def opened(self) -> dict[str, list[Row]]:
        """{season: the players of the first auction}; empty when it could not be placed."""
        return {self.lines[0].season: rows} if (rows := self.first.get(None)) else {}

    def sales(self, drafts: Sequence[Row], but: str | None = None, purse: float | None = None) -> list[Row]:
        """Every sale of the past auctions but that of `but` as it stood (auction_sales.moments), to learn from: those
        of the first auction as its players could be placed without that one."""
        start = self.lines[0].season
        others = {start: self.first.get(but, []), **self.before}
        return [m for s, rows in others.items() if s != but for m in auction_sales.moments(drafts, s, rows, purse)]

    @property
    def days(self) -> dict[str, list[Row]]:
        """Every past auction whose players could be judged on its day."""
        return {**self.opened, **self.before}


def _seen_then(given: Given, before: Played, season: str, later: Sequence[Row]) -> dict[str, Row]:
    """What the room could go by before the first auction (auction_paid.known). What it spends on each club, and the
    most a position has fetched, come from the `later` drafts; nobody had a price of his own yet."""
    drafted = {d["pid"]: d["club"].split("/")[-1] for d in given.drafts if d["season"] == season}
    known = auction_paid.known(before.players, before.weeks, later, {**given.clubs.get(season, {}), **drafted})
    return {pid: {**k, "top": 0.0} for pid, k in known.items()}


def _placed(given: Given, rows: Sequence[Row], stepped: Mapping[str, Sequence[Row]]) -> Placed:
    """The first auction's players `rows` with what the room could go by, and the same where it would have placed them:
    from what it paid for such players in the later auctions, on the ladder of the next one."""
    if not rows:
        return [], []
    season = given.lines[0].season
    later = [d for d in given.drafts if d["season"] != season]
    known = auction_rungs.stepped(rows, _seen_then(given, given.earlier[-1], season, later))
    told = [{**r, "opening": True} for r in known]
    model, ladder = auction_paid.learn(list(chain(*stepped.values()))), auction_rungs.next_ladder(given)
    if model is None or ladder is None:
        return told, []
    placed = auction_sales.as_paid(known, model)
    rung = auction_going.rungs({r["pid"]: r["place"] for r in placed}, ladder)
    return told, [{**r, "rung": rung[r["pid"]]} for r in placed]


def _first(
    given: Given,
    tests: Mapping[str, Row],
    ex: Sequence[Row],
    seen: Mapping[str, auction_rungs.Known],
    stepped: Mapping[str, Sequence[Row]],
) -> tuple[ByLeftOut, ByLeftOut]:
    """The two parts of `_placed` by the later auction they are placed without, so that it can be priced unseen."""

    def but[T](by_season: Mapping[str, T], left_out: str | None) -> dict[str, T]:
        return {s: v for s, v in by_season.items() if s != left_out}

    told: ByLeftOut = {}
    placed: ByLeftOut = {}
    for s in (None, *stepped):
        without = replace(given, drafts=[d for d in given.drafts if d["season"] != s])
        rows = auction_rungs.opened(without, but(tests, s), [e for e in ex if e["season"] != s], but(seen, s))
        told[s], placed[s] = _placed(without, rows, but(stepped, s))
    return told, placed


def _next_rows(given: Given, learned: auction_rungs.Learned, room: Row | None) -> tuple[list[Row], dict[str, float]]:
    """(the players priced for the next auction as the managers would pay, each position's replacement points)."""
    lines = given.lines
    live = auction_plays.rested(given.projected, auction_plays.plays_next(lines, given.drafts))
    rows, repl = auction_rungs.players(given, live, learned)
    over = Played(given.season, auction_plays.finished(given.current, live, given.weeks_left), projection.PAST_WEEKS)
    upcoming = season_name.after(given.season)
    known = auction_sales.known_to_room([*lines[:-1], over], given.drafts, given.clubs, upcoming)
    paid = auction_sales.as_paid(auction_rungs.stepped(rows, known), room)
    return paid, repl


def priced(given: Given) -> Base | None:
    """What the auction boards rest on. None without the projection, this season's draft or a draft with a season before
    it to fit prices on."""
    drafts, lines = given.drafts, given.lines
    ex = auction_market.examples(drafts, given.seasons, given.teams)
    if not given.ahead or not ex or not given.last:
        return None
    tests, model = auction_cases.learned(drafts, lines, given.teams)
    curve = auction_going.ladder([d["bid"] for d in given.last])
    if model is None or curve is None:
        return None

    def told(season: str) -> dict[str, Row]:
        return auction_sales.known_to_room(lines, drafts, given.clubs, season)

    stepped, seen = auction_rungs.before_each(given, tests, ex, told)
    weights = auction_rungs.weights(list(seen.values()))
    first_told, first = _first(given, tests, ex, seen, stepped)
    room = auction_paid.learn([*first_told[None], *chain(*stepped.values())])
    fit, money, free = auction_market.fit_market(ex), _usual_money(drafts), _stand_in(lines, given.teams)
    rows, repl = _next_rows(given, auction_rungs.Learned(model, fit, money, curve, weights), room)
    before = auction_sales.by_others(stepped, first_told)
    base = Base(
        rows=rows,
        repl=repl,
        model=model,
        fit=fit,
        money=money,
        weights=weights,
        before=before,
        first=first,
        lines=lines,
        histories=auction_grades.histories(_seasons_played(lines, given.seasons), drafts, free),
        stand_in=free,
        size=_size(given.last),
        weekly=_weekly(drafts, given.seasons, given.season, given.weeks_played),
        values={},
        played=given.played,
    )
    return replace(base, values=_values(given, base.days, rows, free))


def _with_grades(rows: Sequence[Row], histories: Mapping[str, Sequence[Row]]) -> list[Row]:
    if not histories:  # before the first season on file nobody has proved a thing
        return [{**r, "grade": "unproven", "low": False} for r in rows]
    grades = auction_grades.graded(rows, histories, {})
    return [{**r, **{k: grades[r["pid"]][k] for k in ("grade", "low")}} for r in rows]


def _stand_in(lines: Sequence[Played], teams: int) -> float:
    each = [np.mean(list(auction_worth.left_free(now, weeks, teams).values())) for _, now, weeks in lines]
    return float(np.mean(each)) / projection.PAST_WEEKS


def _graded_before(base: Base) -> dict[str, list[Row]]:
    """Each past draft's players as priced before it, with the grade each had by then."""
    return {s: _with_grades(rows, auction_grades.until(base.histories, s)) for s, rows in base.days.items()}


def came(base: Base, drafts: Sequence[Row]) -> dict[str, dict[str, float]]:
    """{season: {pid: the points a week he gave}} for every drafted season, in the ladder's own terms: what he gave
    above his position's stand-in that season, on top of a free player's points. Seasons differ in how freely points
    come, so raw points would set one season's players against another's scale."""
    out = {}
    for season, now, weeks in base.lines:
        repl = auction_worth.left_free(now, weeks, len({d["manager"] for d in auction_worth.drafted(drafts, season)}))
        out[season] = {
            pid: base.stand_in + above / projection.PAST_WEEKS
            for pid, above in auction_worth.finishes(now, weeks, repl).items()
        }
    return out


def newcomers(base: Base, drafts: Sequence[Row], season: str | None = None) -> Row:
    """{average, spread}: what players bought without a game in the league before gave a week, from every draft but that
    of `season`. Without two of them, a free player's points and no spread."""
    first, gave = min(d["season"] for d in drafts), came(base, drafts)
    new = [
        gave[d["season"]][d["pid"]]
        for d in drafts
        if d["season"] not in (first, season)
        and auction_facts.unknown(d, base.histories)
        and d["pid"] in gave[d["season"]]
    ]
    return (
        {"average": float(np.mean(new)), "spread": float(np.std(new, ddof=1))}
        if len(new) > 1
        else {"average": base.stand_in, "spread": 0.0}
    )


def _told(given: Given, season: str, rows: Sequence[Row]) -> dict[str, Row]:
    """What players are worth in the auction of `season`, from the seasons before it (auction_value.told)."""
    picks = auction_worth.drafted(given.drafts, season)
    spent = sum(d["bid"] for d in picks) or usual_spent(given.drafts)
    room = {"money": spent, "sold": len(picks or given.last)}
    return auction_value.told(rows, [p for p in given.played if p.season < season], given.luck, given.teams, room)


def _came(told: Mapping[str, Row], rows: Sequence[Row]) -> list[tuple[Row, float]]:
    """What was `told` of each player bought, with the points a week above a free player he then gave."""
    bought = [r for r in rows if r["bid"] and r["pid"] in told]
    return [(told[r["pid"]], r["finish"] / projection.PAST_WEEKS) for r in bought]


def _values(
    given: Given, days: Mapping[str, Sequence[Row]], rows: Sequence[Row], stand_in: float
) -> dict[str, dict[str, Row]]:
    """{season: {pid: what could be said of him before its auction}}, the next one's too: from the seasons before it,
    and corrected by how the players bought in the other auctions came out."""
    told = {s: _told(given, s, mine) for s, mine in {**days, season_name.after(given.season): rows}.items()}
    came = {s: _came(told[s], mine) for s, mine in days.items()}
    out = {}
    for season, values in told.items():
        past = auction_value.landed(list(chain(*(v for s, v in came.items() if s != season))))
        out[season] = {p: auction_value.settled(r, past, stand_in) for p, r in values.items()}
    return out


def epics(base: Base, drafts: Sequence[Row], season: str) -> set[str]:
    """The epic players before the auction of `season`."""
    return auction_phase.epics(
        [p for p in base.played if p.season < season], [d for d in drafts if d["season"] < season]
    )


def _tier(base: Base, season: str) -> Row:
    """The tiers of rational price, from the players bought in every auction but that of `season`."""
    others = {s: v for s, v in base.days.items() if s != season}
    bought = [(s, r["pid"]) for s, v in others.items() for r in v if r["bid"]]
    return auction_ladder.tiers([base.values[s][p]["price"] for s, p in bought if p in base.values[s]])


def _ladders(base: Base, drafts: Sequence[Row], season: str, rows: Sequence[Row]) -> dict[str, auction_ladder.Bands]:
    """{pid: his price ladder} before the auction of `season`."""
    tier, epic = _tier(base, season), epics(base, drafts, season)
    values = base.values[season]
    return {
        p: auction_ladder.bands({**values[p], "low": r["low"], "epic": p in epic}, tier)
        for r in rows
        if (p := r["pid"]) in values
    }


def bands(base: Base, drafts: Sequence[Row]) -> tuple[dict[str, auction_ladder.Bands], list[Row]]:
    """({pid: his price ladder} for the next auction, what each colour gave back in past ones)."""
    before = _graded_before(base)
    bought = [[r for r in rows if r["bid"]] for rows in before.values()]
    past = [_ladders(base, drafts, s, rows) for s, rows in before.items()]
    upcoming = season_name.after(base.lines[-1].season)
    live = _ladders(base, drafts, upcoming, _with_grades(base.rows, base.histories))
    return live, auction_ladder.tested(bought, past)


def coloured(base: Base, drafts: Sequence[Row]) -> dict[str, dict[str, str]]:
    """{season: {pid: the colour he had at the price paid}} for the buys of every past auction, by what could be known
    before it; those without a record are left out."""
    out = {}
    for s, rows in _graded_before(base).items():
        ladders = _ladders(base, drafts, s, rows)
        paid = {r["pid"]: r["bid"] for r in rows if r["bid"] and r["pid"] in ladders}
        out[s] = {p: auction_ladder.level(ladders[p], bid) for p, bid in paid.items()}
    return out


def _rows_for(base: Base, before: Mapping[str, list[Row]], season: str) -> list[Row] | None:
    """The graded players of the auction of `season`: as known before a past one, or as they stand now for the next."""
    if season in before:
        return before[season]
    return _with_grades(base.rows, base.histories) if season == season_name.after(base.lines[-1][0]) else None


@dataclass(frozen=True)
class Day:
    """What could be said of every player on the day of an auction: the graded `rows`, the `values` (auction_value) and
    the `ladders`, the `going` price, what players new to the league gave (`newcomer`), the `purse` each manager has and
    the players without a record an auction sells (`fresh`)."""

    rows: list[Row]
    values: dict[str, Row]
    ladders: dict[str, auction_ladder.Bands]
    going: Row
    newcomer: Row
    purse: float | None
    fresh: auction_sales.Fresh


def on_the_day(base: Base, drafts: Sequence[Row], season: str, purse: float | None = None) -> Day | None:
    """The day of the auction of `season`, one on file or the next one, learned from the other drafts only. None when
    that auction cannot be priced."""
    before = _graded_before(base)
    rows = _rows_for(base, before, season)
    before.pop(season, None)
    if rows is None or not base.values.get(season):
        return None
    return Day(
        rows=rows,
        values=base.values[season],
        ladders=_ladders(base, drafts, season, rows),
        going=auction_going.learn(base.sales(drafts, season, purse)),
        newcomer=newcomers(base, drafts, season),
        purse=purse,
        fresh=auction_sales.fresh_buys(drafts, before),
    )
