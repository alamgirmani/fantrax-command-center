"""This week's five ties: for every side the exact score expected at the end of the gameweek, and the range around it.

A side's expected final is its points so far, plus the expected points of the starters it still has to play, plus what
the league's sides score beyond that. The eleven is the one set on Fantrax. A player is still to play until his club's
kick-off, and counts in part while his game runs.

What is added, and how wide the range is, are learned from this season's finished gameweeks, looked at again after
every kick-off as if they were being played (`looks`): more weeks, better numbers. `record` says how far off the exact
number was at each stage, each week judged by what the others teach, beside simply giving every side the league's
average for what it has left.

Before kick-off the difference between two lineups has told nothing about who wins, so the chance counts only the share
of it that the league's scores show to be skill (kbp.analytics.skill), and in full the points already scored."""

import statistics
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Final, NamedTuple

import numpy as np
from scipy.optimize import nnls
from scipy.stats import norm

from kbp import gameweek
from kbp.analytics import before_lock, form_model, luck_tables, matchup_backtest, next_opponent, skill, wire_board
from kbp.analytics.form_data import weekly_rows
from kbp.analytics.season import Season
from kbp.domain import schedule
from kbp.ingest import loaders
from kbp.ingest.csv_parsers import canon_mgr
from kbp.league import League
from kbp.records import Manager, Pid, Row, SeasonState

SHARE: Final = 0.8  # how often the range told should hold the final score
CLOSE: Final = 0.6  # under this chance for either side a tie is too close to call
GAME: Final = timedelta(hours=2)  # from a kick-off to the end of that game
LEAST: Final = 3  # finished gameweeks before anything is learned from them
STAGES: Final = (  # what a look is called, and the least share of the eleven still to play
    ("before kick-off", 1.0),
    ("more than half still to play", 0.5),
    ("less than half still to play", 1e-9),
    ("everybody has played", 0.0),
)


class Look(NamedTuple):
    """One side at one moment of a finished gameweek."""

    gw: int
    manager: Manager
    left: float  # the share of its eleven still to play
    now: float  # its points so far
    rest: float  # what those still to play were expected to give
    usual: float  # the league's average score before that week
    came: float


class Learned(NamedTuple):
    """What finished weeks teach: the points to add for a whole eleven still to play, and the square of how far off the
    number is, with nobody left to play (`base`) and for a whole eleven (`grow`)."""

    add: float
    base: float
    grow: float


def to_play(kickoff: datetime | None, at: datetime | None) -> float:
    """The share of his game a player still has to play: all of it before the kick-off, or when that is not known."""
    if at is None or kickoff is None or at <= kickoff:
        return 1.0
    return max(0.0, 1 - (at - kickoff) / GAME)


def learn(looks: Sequence[Look]) -> Learned:
    """What the `looks` teach (Learned)."""
    left = np.array([k.left for k in looks])
    over = np.array([k.came - k.now - k.rest for k in looks])
    add = float((over * left).sum() / (left**2).sum())
    (base, grow), _ = nnls(np.column_stack([np.ones(len(left)), left]), (over - add * left) ** 2)
    return Learned(add, float(base), float(grow))


def final(now: float, rest: float, left: float, known: Learned) -> Row:
    """{exact, low, high}: the score expected at the end, and the range that should hold it SHARE of the time."""
    exact = now + rest + known.add * left
    wide = float(norm.ppf((1 + SHARE) / 2)) * (known.base + known.grow * left) ** 0.5
    return {"exact": exact, "low": max(now, exact - wide) if left else exact - wide, "high": exact + wide}


def chance(one: Row, two: Row, weight: float, known: Learned) -> float:
    """How likely side `one` is to finish above side `two`: the points in, a like share of a like eleven for those left
    to play, and `weight` of what sets the two elevens apart."""
    left = one["left"] + two["left"]
    alike = (one["rest"] + two["rest"]) / left * (one["left"] - two["left"]) if left else 0.0
    ahead = weight * (one["rest"] - two["rest"]) + (1 - weight) * alike + known.add * (one["left"] - two["left"])
    spread = (2 * known.base + known.grow * left) ** 0.5
    return float(norm.cdf((one["now"] - two["now"] + ahead) / spread)) if spread else 0.5


# ---- finished weeks, looked at as they were played ----------------------------------------------------------


def _expected(state: SeasonState, lg: League, rosters: Row, expectations: Any) -> dict[Manager, dict[Pid, Row]]:
    """{manager: {his player: that player's projection}} for the squads in `rosters`."""
    wire = wire_board.compute(state, lg, expectations, rosters)
    if wire is None:
        return {}
    scores = luck_tables.week_scores(state["matchups"])
    _, players, _, _ = next_opponent.projected_squads(state, wire, scores, lg)
    return {m: {p["pid"]: p for p in rows} for m, rows in players.items()}


def _worth(player: Row | None) -> float:
    return float(player["mean"] * player["p_play"]) if player else 0.0


def _starts(state: SeasonState, gw: int) -> dict[Pid, datetime]:
    """{player: when his game in gameweek `gw` kicks off}."""
    early = timedelta(minutes=before_lock.LOCK_MINUTES)
    return {pid: lock + early for pid, lock in before_lock.locks_of(state, gw).items()}


def looks(state: SeasonState, lg: League, gw: int, rosters: Row) -> list[Look]:
    """Every side of finished gameweek `gw` before it began and after each of its kick-offs' games, told only what was
    known then. Without its kick-offs, only before it began."""
    before = matchup_backtest.as_of(state, gw - 1)
    players = _expected(before, lg, rosters, form_model.current_expectations(before))
    label, starts = gameweek.label(gw), _starts(before, gw)
    if not players:
        return []
    rows = weekly_rows(state)
    gave = {r.pid: float(r.fp) for r in rows[rows.gw == gw].itertuples()}
    usual = statistics.fmean(v for w in luck_tables.week_scores(before["matchups"]).values() for v in w.values())
    came = {m: float(points) for m, points in luck_tables.week_scores(state["matchups"])[label].items()}
    over = {pid: t + GAME for pid, t in starts.items()}

    def look(m: Manager, eleven: Sequence[Pid], at: datetime | None) -> Look:
        done = {p for p in eleven if at is not None and p in over and over[p] <= at}
        rest = sum(_worth(players[m].get(p)) for p in eleven if p not in done)
        return Look(gw, m, 1 - len(done) / len(eleven), sum(gave.get(p, 0.0) for p in done), rest, usual, came[m])

    elevens = state["starting_xi"][label]
    return [look(m, eleven, at) for at in (None, *sorted(set(over.values()))) for m, eleven in elevens.items()]


def _tested(seen: Sequence[Look]) -> list[tuple[Look, Row]]:
    """Each look with the final it would have been told, learned from the other gameweeks."""
    out = []
    for gw in sorted({k.gw for k in seen}):
        known = learn([k for k in seen if k.gw != gw])
        out += [(k, final(k.now, k.rest, k.left, known)) for k in seen if k.gw == gw]
    return out


def _stage(left: float) -> str:
    return next(name for name, least in STAGES if left >= least)


def record(told: Sequence[tuple[Look, Row]]) -> list[Row]:
    """How the finals told have held, stage by stage: how far off the exact number was, how far off the league's average
    for what was left would have been, and how often the range held the score."""
    out = []
    for name, _ in STAGES:
        mine = [(k, f) for k, f in told if _stage(k.left) == name]
        if mine:
            out.append(
                {
                    "stage": name,
                    "looks": len(mine),
                    "off": statistics.fmean(abs(f["exact"] - k.came) for k, f in mine),
                    "usual": statistics.fmean(abs(k.now + k.usual * k.left - k.came) for k, f in mine),
                    "held": statistics.fmean(f["low"] <= k.came <= f["high"] for k, f in mine),
                }
            )
    return out


def _last(told: Sequence[tuple[Look, Row]], state: SeasonState) -> Row | None:
    """The latest finished gameweek: every tie's finals as told before it began, and what came."""
    gw = max((k.gw for k, _ in told), default=None)
    if gw is None:
        return None
    first = {k.manager: (k, f) for k, f in reversed(told) if k.gw == gw and k.left == 1.0}
    games = []
    for m in state["matchups"][gameweek.label(gw)]:
        sides = [{"manager": m[s], **first[m[s]][1], "came": first[m[s]][0].came} for s in ("home", "away")]
        games.append({"sides": sides})
    return {"gw": gw, "ties": games}


# ---- the week being played ----------------------------------------------------------------------------------


def _set_elevens(rosters: Row, lg: League) -> dict[Manager, list[Pid]]:
    """{manager: the eleven set on Fantrax}."""
    return {
        lg.team_ids.get(tid) or canon_mgr(team["teamName"], lg): [
            i["id"] for i in team["rosterItems"] if i["status"] == "ACTIVE"
        ]
        for tid, team in rosters["rosters"].items()
    }


def _starter(pid: Pid, player: Row | None, kickoff: datetime | None, at: datetime | None) -> Row:
    """One starter: what he should give in the whole game, and the share of it still to play."""
    known = {"name": player["name"], "pos": player["pos"], "club": player["club"]} if player else {"name": pid}
    return {
        "pos": "",
        "club": "",
        **known,
        "exp": _worth(player),
        "left": to_play(kickoff, at),
        "kickoff": kickoff.isoformat() if kickoff else None,
    }


def _side(m: Manager, starters: Sequence[Row], now: float) -> Row:
    """One side as it stands: its points, and its starters with who still has to play first."""
    return {
        "manager": m,
        "now": now,
        "to_play": sum(p["left"] > 0 for p in starters),
        "left": statistics.fmean(p["left"] for p in starters),
        "rest": sum(p["exp"] * p["left"] for p in starters),
        "players": sorted(starters, key=lambda p: (-p["left"], p["kickoff"] or "", -p["exp"])),
    }


def _tie(one: Row, two: Row, weight: float, known: Learned) -> Row:
    sides = [{**s, "final": final(s["now"], s["rest"], s["left"], known)} for s in (one, two)]
    p = chance(one, two, weight, known)
    return {"sides": sides, "chance": p, "close": max(p, 1 - p) < CLOSE}


def _live(gw: int, lg: League) -> tuple[datetime | None, dict[Manager, float]]:
    """(the moment the scores were pulled, each side's points so far): nothing before the gameweek's first pull."""
    told = loaders.load_live_scores(gw)
    if told is None:
        return None, {}
    scores = {lg.team_ids[tid]: float(points) for tid, (points, _) in told["scores"].items() if tid in lg.team_ids}
    return datetime.fromisoformat(told["pulled"]).astimezone(before_lock.LEAGUE_TZ), scores


def _sides(season: Season, gw: int, rosters: Row) -> tuple[datetime | None, dict[Manager, Row]]:
    """(the moment told of, {manager: his side as it stands then})."""
    state, lg = season.state, season.league
    squads, starts = _expected(state, lg, rosters, season.expectations), _starts(state, gw)
    at, scores = _live(gw, lg)
    out = {}
    for m, eleven in _set_elevens(rosters, lg).items():
        starters = [_starter(p, squads.get(m, {}).get(p), starts.get(p), at) for p in eleven]
        if starters:
            out[m] = _side(m, starters, scores.get(m, 0.0))
    return at, out


def _seen(season: Season) -> list[Look]:
    """Every look at the finished gameweeks a forecast could be made for."""
    state, kept = season.state, loaders.load_final_rosters()
    weeks = range(matchup_backtest.FIRST_FORECAST, state["meta"]["elapsed_gw"] + 1)
    return [k for gw in weeks if gw in kept for k in looks(state, season.league, gw, kept[gw])]


def _weight(state: SeasonState) -> float:
    """The share of a difference between two sides that the league's scores show to be skill."""
    measured = skill.measure(luck_tables.week_scores(state["matchups"]))
    return float(measured["weight"]) if measured else 0.0


def _coming(season: Season) -> tuple[int, list[tuple[Manager, Manager]], Row] | None:
    """(the gameweek being played or about to be, who meets whom, the lineups set for it, or the newest on file until
    they are pulled), or None while a part is not known."""
    gw, cycle = season.state["meta"]["elapsed_gw"] + 1, schedule.fixture_cycle(season.state.get("matchups") or {})
    rosters = loaders.load_lineups(gw) or loaders.load_wire_snapshot()
    if cycle is None or rosters is None or gw > season.league.season_gws:
        return None
    return gw, schedule.pairings(cycle, gw), rosters


def board(season: Season) -> Row | None:
    """The coming or current gameweek's ties, and how such finals have held. None until the fixtures and the lineups are
    known and there are LEAST finished gameweeks to learn from."""
    coming, seen = _coming(season), _seen(season)
    if coming is None or len({k.gw for k in seen}) < LEAST:
        return None
    gw, pairs, rosters = coming
    known, told, weight = learn(seen), _tested(seen), _weight(season.state)
    at, sides = _sides(season, gw, rosters)
    return {
        "gw": gw,
        "pulled": at.isoformat() if at else None,
        "lineups": wire_board.file_date(rosters["rosters_file"]),
        "started": any(s["left"] < 1 for s in sides.values()),
        "share": SHARE,
        "ties": [_tie(sides[a], sides[b], weight, known) for a, b in pairs if a in sides and b in sides],
        "add": known.add,
        "weeks": len({k.gw for k in seen}),
        "record": record(told),
        "last": _last(told, season.state),
    }
