"""The last real auction, ready to be played again sale by sale (the draft-day simulator's replay).

It holds the real sales in the order they came, and a coach that knows only what was on file on the day: the seasons
before it, the drafts before it, the clubs and positions managers had leaned towards by then. What the players have
given since is kept apart (`came`), for looking back once the sales are made. The method itself was built later, on
every draft there is, so it is a little wiser than anybody could have been that day."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics import (
    auction_careers,
    auction_going,
    auction_grades,
    auction_ladder,
    auction_prices,
    auction_room,
    auction_sim,
    projection,
)
from kbp.records import Row

GONE: Final = {"pts": 0.0, "gp": 0.0}  # a player bought at the auction who has left the league since


def _players_then(base: Row, drafts: Sequence[Row], seasons: Mapping[str, auction_prices.Points], teams: int, season: str) -> dict[str, list[Row]]:  # fmt: skip
    """Each past draft's players as priced before it, those of `season` who have left the league since among them."""
    *older, (_, now, weeks) = base["lines"]
    left = {d["pid"]: {**GONE, "pos": d["pos"]} for d in drafts if d["season"] == season and d["pid"] not in now}
    tests = auction_prices.past_cases(drafts, [*older, (season, {**left, **now}, weeks)], teams)
    return auction_prices.before_each(drafts, seasons, tests, base["examples"], teams)[0]


def _ladders(base: Row, rows: Sequence[Row], earlier: Mapping[str, Sequence[Row]]) -> dict[str, auction_ladder.Bands]:
    """{pid: his price ladder}, from what the buys of the `earlier` drafts gave."""
    cases = [
        r
        for s, known in earlier.items()
        for r in auction_prices.with_grades(known, auction_grades.until(base["histories"], s))
    ]
    stand_in = float(np.mean(list(base["repl"].values()))) / projection.PAST_WEEKS
    model = auction_ladder.learn(cases, stand_in, base["first"])
    limits = auction_going.overs([(r["fair"], r["bid"]) for r in cases if r["bid"]], auction_ladder.SHARES)
    return {r["pid"]: auction_ladder.bands(r, model, limits) for r in rows} if model else {}


def _rivals(drafts: Sequence[Row], claims: Sequence[Row], season: str, earlier: Sequence[str], pids: set[str], size: int, budget: float) -> Row:  # fmt: skip
    """What moved each manager going into the auction, as auction_sim tells it for the next one."""
    clubs = {d["pid"]: d["club"] for d in drafts}
    managers = sorted({d["manager"] for d in drafts if d["season"] == season})
    beta = auction_room.learn([c for s in earlier for c in auction_room.choices(drafts, claims, s, size, budget)])
    table = auction_room.seated(drafts, claims, season, managers, size, budget)
    return auction_sim.rivals(table, beta, {p: {"club": clubs.get(p, "")} for p in pids})


def _pool(picks: Sequence[Row], rows: Sequence[Row], now: Mapping[str, Row]) -> list[Row]:
    """Everybody who could have been named: those who were, at the club they had, then those priced and passed over."""
    named = [{"id": d["pid"], "player": d["name"], "team": d["club"], "pos": d["pos"]} for d in picks]
    sold = {d["pid"] for d in picks}
    rest = [r["pid"] for r in rows if r["pid"] not in sold]
    return named + [{"id": p, "player": now[p]["name"], "team": now[p]["team"], "pos": now[p]["pos"]} for p in rest]


def _coach(base: Row, rows: Sequence[Row], before: Sequence[Row], earlier: Mapping[str, Sequence[Row]], history: Mapping[str, Sequence[Row]], teams: int, budget: float) -> Row:  # fmt: skip
    """What the coach could say that day, from the drafts and seasons `before` it."""
    facts = {
        "zones": auction_prices.zones(history),
        "last_big": auction_prices.last_big(before),
        "keepers": auction_prices.keepers_bought(before, history),
    }
    return auction_prices.coach(rows, teams, base["size"], budget, auction_prices.going(before, earlier), facts)


def _told(base: Row, rows: Sequence[Row], before: Sequence[Row], earlier: Mapping[str, Sequence[Row]], history: Mapping[str, Sequence[Row]]) -> Row:  # fmt: skip
    """Each player's grade, seasons, career and price ladder as they stood that day."""
    careers = auction_careers.board(base["lines"][:-1], before, {})["players"]
    grades = auction_grades.graded(rows, history, {})
    return {"players": auction_prices.told(careers, grades, _ladders(base, rows, earlier))}


def _played(base: Row, drafts: Sequence[Row], claims: Sequence[Row], season: str, then: Sequence[Row],
            earlier: Mapping[str, Sequence[Row]], teams: int, budget: float) -> Row:  # fmt: skip
    """The auction of `season` from its players as priced `then`."""
    picks = sorted((d for d in drafts if d["season"] == season), key=lambda d: d["pick"])
    before = [d for d in drafts if d["season"] < season]
    history = auction_grades.until(base["histories"], season)
    rows = auction_prices.with_grades(then, history)
    _, now, weeks = base["lines"][-1]
    pool, given = _pool(picks, rows, now), base["weekly"][season]
    return {
        "season": season, "weeks": weeks, "pool": pool,
        "coach": _coach(base, rows, before, earlier, history, teams, budget),
        "grades": _told(base, rows, before, earlier, history),
        "rivals": _rivals(drafts, claims, season, sorted(earlier), {r["pid"] for r in rows}, base["size"], budget),
        "sales": [{"id": d["pid"], "manager": d["manager"], "bid": d["bid"]} for d in picks],
        "came": {p["id"]: given[p["id"]] for p in pool if p["id"] in given},
    }  # fmt: skip


def board(base: Row | None, drafts: Sequence[Row], seasons: Mapping[str, auction_prices.Points], claims: Sequence[Row],
          season: str, teams: int, budget: float) -> Row | None:  # fmt: skip
    """The auction of `season` to play again, or None without one, or without an earlier draft to have learned from.
    `coach` and `grades` are shaped as on the price board, for the same coach."""
    then = _players_then(base, drafts, seasons, teams, season) if base else {}
    earlier = {s: rows for s, rows in then.items() if s < season}
    if not base or season not in then or not earlier:
        return None
    return _played(base, drafts, claims, season, then[season], earlier, teams, budget)
