"""Everything the auction boards rest on, worked out once (`priced`), and what it says of one auction (`on_the_day`)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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
    auction_plays,
    auction_rungs,
    auction_sales,
    auction_worth,
    projection,
)
from kbp.analytics.auction_given import Given, Played
from kbp.analytics.auction_worth import Points
from kbp.records import Row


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
    the room's side counts (`weights`), each past draft's players as priced `before` it, those of the first auction on
    file (`opened`, by season; empty without the season before it), its sales (`opening`) and what they gave (`first`,
    when nothing says how its players were seen), every season's `lines`, each player's seasons (`histories`), the
    points a week the best player left free gives over the seasons played (`stand_in`), the squad `size` and each
    season's points a week (`weekly`).

    `stand_in` comes from what was played because a projection puts everybody closer to the average than a season does,
    the free ones too, so it says too little."""

    rows: list[Row]
    repl: dict[str, float]
    model: Row
    fit: Row
    money: float
    weights: Mapping[str, float]
    before: dict[str, list[Row]]
    opened: dict[str, list[Row]]
    opening: list[Row]
    first: list[Row]
    lines: list[Played]
    histories: Mapping[str, Sequence[Row]]
    stand_in: float
    size: int
    weekly: dict[str, dict[str, float]]

    @property
    def days(self) -> dict[str, list[Row]]:
        """Every past auction whose players could be judged on its day."""
        return {**self.opened, **self.before}


def _recorded(rows: Sequence[Row], last: Played, stand_in: float, luck: Mapping[str, float]) -> list[Row]:
    """The players with their `record`: what each gave a week in the season before (`last`), the weeks he missed filled
    by a free player, and how much of it was `luck`. What the league manager says of next season stands over both."""

    def record(r: Row) -> float:
        told, line = r.get("told"), last.players.get(r["pid"])
        if told:
            rate, share = told
            return auction_grades.filled(rate * share, share, stand_in)
        if line is None:
            return stand_in
        return auction_grades.filled(line["pts"] / last.weeks, line["gp"] / last.weeks, stand_in)

    return [{**r, "record": record(r), "luck": 0.0 if r.get("told") else luck.get(r["pid"], 0.0)} for r in rows]


def _seen_then(given: Given, before: Played, season: str, later: Sequence[Row]) -> dict[str, Row]:
    """What the room could go by before the first auction (auction_paid.known). What it spends on each club, and the
    most a position has fetched, come from the `later` drafts; nobody had a price of his own yet."""
    drafted = {d["pid"]: d["club"].split("/")[-1] for d in given.drafts if d["season"] == season}
    known = auction_paid.known(before.players, before.weeks, later, {**given.clubs.get(season, {}), **drafted})
    return {pid: {**k, "top": 0.0} for pid, k in known.items()}


def _opened(given: Given, rows: Sequence[Row], stepped: Mapping[str, Sequence[Row]]) -> dict[str, list[Row]]:
    """{season: the first auction's players where the room would have placed them}, from what it paid for such players
    in the later ones, on the ladder of the one after it."""
    model = auction_paid.learn(list(chain(*stepped.values())))
    before, season = given.prelude, given.lines[0].season
    later = [d for d in given.drafts if d["season"] > season]
    ladder = auction_going.ladder([d["bid"] for d in auction_worth.drafted(later, season_name.after(season))])
    if not rows or model is None or before is None or ladder is None:
        return {}
    placed = auction_sales.as_paid(auction_rungs.stepped(rows, _seen_then(given, before, season, later)), model)
    rung = auction_going.rungs({r["pid"]: r["place"] for r in placed}, ladder)
    return {season: [{**r, "rung": rung[r["pid"]]} for r in placed]}


def _recorder(given: Given, stand_in: float) -> Callable[[str, Sequence[Row]], list[Row]]:
    """`_recorded` by the season of the auction: the last one played before it."""
    played = [*([given.prelude] if given.prelude else []), *given.lines]

    def recorded(season: str, rows: Sequence[Row]) -> list[Row]:
        last = [p for p in played if p.season < season][-1]
        return _recorded(rows, last, stand_in, given.luck.get(last.season, {}))

    return recorded


def _next_rows(given: Given, learned: auction_rungs.Learned, room: Row | None) -> tuple[list[Row], dict[str, float]]:
    """(the players priced for the next auction as the managers would pay, each position's replacement points)."""
    lines = given.lines
    live = auction_plays.rested(given.projected, auction_plays.plays_next(lines, given.drafts))
    rows, repl = auction_rungs.players(given, live, learned)
    over = Played(given.season, auction_plays.finished(given.current, live, given.weeks_left), projection.PAST_WEEKS)
    upcoming = season_name.after(given.season)
    known = auction_sales.known_to_room([*lines[:-1], over], given.drafts, given.clubs, upcoming)
    games = auction_plays.games(lines)
    paid = auction_sales.as_paid(auction_rungs.stepped(rows, known), room)
    return [{**r, "games": games[r["pid"]]} for r in paid], repl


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

    stepped, weights = auction_rungs.before_each(given, tests, ex, told)
    opening = auction_sales.opening(lines, drafts, given.clubs)
    room = auction_paid.learn([*opening, *chain(*stepped.values())])
    fit, money, free = auction_market.fit_market(ex), _usual_money(drafts), _stand_in(lines, given.teams)
    rows, repl = _next_rows(given, auction_rungs.Learned(model, fit, money, curve, weights), room)
    opened = _opened(given, auction_rungs.opened(given, tests, ex, weights), stepped)
    recorded = _recorder(given, free)
    return Base(
        rows=recorded(season_name.after(given.season), rows),
        repl=repl,
        model=model,
        fit=fit,
        money=money,
        weights=weights,
        before={s: recorded(s, r) for s, r in auction_sales.by_others(stepped, opening).items()},
        opened={s: recorded(s, r) for s, r in opened.items()},
        opening=auction_sales.opening_sales(drafts, lines[0].season, opening, room),
        first=[] if opened else auction_cases.first_buys(drafts, lines, given.teams),
        lines=lines,
        histories=auction_grades.histories(_seasons_played(lines, given.seasons), drafts, free),
        stand_in=free,
        size=_size(given.last),
        weekly=_weekly(drafts, given.seasons, given.season, given.weeks_played),
    )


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


def bands(base: Base) -> tuple[dict[str, auction_ladder.Bands], list[Row], Row | None]:
    """({pid: his price ladder}, what each colour gave in past drafts, the model of what to expect at a price)."""
    free = base.stand_in
    before = _graded_before(base)
    cases = [r for rows in before.values() for r in rows]
    model = auction_ladder.learn(cases, free, base.first)
    if model is None:
        return {}, [], None
    limits = auction_going.overs([(r["fair"], r["bid"]) for r in cases if r["bid"]], auction_ladder.SHARES)
    rows = _with_grades(base.rows, base.histories)
    ladders = {r["pid"]: auction_ladder.bands(r, model, limits) for r in rows}
    return ladders, auction_ladder.tested(before, free, base.first), model


def _rows_for(base: Base, before: Mapping[str, list[Row]], season: str) -> list[Row] | None:
    """The graded players of the auction of `season`: as known before a past one, or as they stand now for the next."""
    if season in before:
        return before[season]
    return _with_grades(base.rows, base.histories) if season == season_name.after(base.lines[-1][0]) else None


@dataclass(frozen=True)
class Day:
    """What could be said of every player on the day of an auction: the graded `rows`, what to expect of a player at a
    price (`model`), the `ladders`, the `going` price, what players new to the league gave (`newcomer`), the `purse`
    each manager has and the players without a record an auction sells (`fresh`)."""

    rows: list[Row]
    model: Row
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
    cases = list(chain(*before.values()))
    model = auction_ladder.learn(cases, base.stand_in, base.first)
    if rows is None or model is None:
        return None
    limits = auction_going.overs([(r["fair"], r["bid"]) for r in cases if r["bid"]], auction_ladder.SHARES)
    priced = {s: v for s, v in before.items() if s not in base.opened}
    sales = chain(*(auction_sales.moments(drafts, s, v, purse) for s, v in priced.items()))
    return Day(
        rows=rows,
        model=model,
        ladders={r["pid"]: auction_ladder.bands(r, model, limits) for r in rows},
        going=auction_going.learn([*sales, *([] if season in base.opened else base.opening)]),
        newcomer=newcomers(base, drafts, season),
        purse=purse,
        fresh=auction_sales.fresh_buys(drafts, priced),
    )
