"""How the forecasts have held: every forecast of the coming gameweek saved before its first kick-off, and scored once
it is played, beside a guess anybody could make.

  finals    each side's final score (kbp.analytics.ties), against the league's average score
  players   a player's points if he plays (kbp.analytics.form_model), against his position's average
  games     who wins a tie (kbp.analytics.forecasts), against a coin flip
  premier   the Premier League's games (kbp.analytics.premier), against how often home sides win, draw and lose

`week` makes them and kbp.ingest.forecast_log keeps them; the build only reads the log. The tests on past weeks
elsewhere replay a week from what was known before it. These are what the page really said, so nothing learned since can
have leaked in.

The misses are averaged gameweek by gameweek, since everything in one gameweek shares its luck. A forecast is called
better or worse than the guess only when luck would set them so far apart less often than links.SURE."""

import statistics
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any, Final, NamedTuple

import numpy as np
from scipy.stats import ttest_1samp

from kbp import gameweek
from kbp.analytics import before_lock, forecasts, form_model, links, luck_tables, premier, premier_past, ties
from kbp.analytics.form_data import fixtures, weekly_rows
from kbp.analytics.season import Season
from kbp.ingest import loaders
from kbp.records import Row, SeasonState

type Misses = list[tuple[float, float]]  # (ours, the guess's) for each thing told that has come


# ---- made before a gameweek ----------------------------------------------------------------------------------


def _finals(season: Season) -> list[Row] | None:
    """Every side's expected final and its range, with the league's average score so far for a guess."""
    told = ties.board(season)
    if told is None:
        return None
    usual = _usual(season.state)
    return [
        {"manager": s["manager"], **{k: round(s["final"][k], 2) for k in ("exact", "low", "high")}, "usual": usual}
        for tie in told["ties"]
        for s in tie["sides"]
    ]


def _usual(state: SeasonState) -> float:
    weeks = luck_tables.week_scores(state["matchups"]).values()
    return round(statistics.fmean(v for week in weeks for v in week.values()), 2)


def _players(season: Season) -> dict[str, list[float]] | None:
    """{player: [the points told if he plays, his position's average]}."""
    if season.expectations is None:
        return None
    told, _ = season.expectations
    usual = told.pos.map(form_model.base_levels(told))
    rows = zip(told.index, told.exp_play, usual, strict=True)
    return {str(p): [round(float(e), 2), round(float(u), 2)] for p, e, u in rows if np.isfinite(e) and np.isfinite(u)}


def _premier(season: Season, gw: int) -> list[Row] | None:
    """The chances of every game of the round, with how often each result has come so far for a guess."""
    known = premier.rebuilt(season.state)
    if known is None:
        return None
    _, fx, games, clubs = known
    now = season.league.season
    strengths = premier_past.rated({s: rows for s, rows in loaders.load_results().items() if s < now})
    fitted, _ = premier.fit(games, clubs, premier_past.start(strengths, now, clubs))
    usual = [round(float(v), 4) for v in premier.usual_results(games)]
    return [
        {
            "home": g["home"],
            "away": g["away"],
            "said": [round(g[k], 4) for k in ("win", "draw", "loss")],
            "usual": usual,
        }
        for g in premier.coming(fx.get(gw, {}), clubs, fitted, games)
    ]


def kicked_off(season: Season, gw: int, at: datetime) -> bool:
    """Whether the first game of the coming gameweek `gw` has begun by `at`, as far as its kick-offs are known."""
    locks = before_lock.locks_of(season.state, gw)
    return bool(locks) and at >= min(locks.values())


def week(season: Season, at: datetime) -> Row | None:
    """Every forecast of the coming gameweek as told at `at`, or None when there is none to make or its first game has
    begun: a forecast made later would flatter the record."""
    told = forecasts.week_forecast(season)
    if told is None or kicked_off(season, told["through_gw"] + 1, at):
        return None
    gw = told["through_gw"] + 1
    return {**told, "finals": _finals(season), "players": _players(season), "premier": _premier(season, gw)}


# ---- scored once it is played --------------------------------------------------------------------------------


class Came(NamedTuple):
    """What came of the season so far, by gameweek."""

    scores: Mapping[Any, Mapping[Any, float]]  # {gameweek: {manager: his score}}
    points: Mapping[str, Mapping[str, float]]  # {gameweek: {player who played: his points}}
    results: Mapping[str, Mapping[tuple[str, str], int]]  # {gameweek: {(home, away): how it ended}}
    matchups: Mapping[Any, Sequence[Any]]


def came(state: SeasonState) -> Came:
    df = weekly_rows(state)
    played = df[df.played == 1]
    results: dict[str, dict[tuple[str, str], int]] = {}
    for g in premier.matches(df, fixtures(state)) if len(df) else []:
        results.setdefault(gameweek.label(g["gw"]), {})[g["home"], g["away"]] = premier.how(g)
    return Came(
        scores=luck_tables.week_scores(state["matchups"]),
        points={gameweek.label(int(gw)): dict(zip(w.pid, w.fp, strict=True)) for gw, w in played.groupby("gw")},
        results=results,
        matchups=state["matchups"],
    )


def _finals_missed(w: Row, now: Came) -> Misses:
    scores = now.scores.get(w["gw"], {})
    sides = [(s, scores[s["manager"]]) for s in w["finals"] or [] if s["manager"] in scores]
    return [(abs(s["exact"] - y), abs(s["usual"] - y)) for s, y in sides]


def _players_missed(w: Row, now: Came) -> Misses:
    points = now.points.get(w["gw"], {})
    told = (w["players"] or {}).items()
    return [((said - points[p]) ** 2, (usual - points[p]) ** 2) for p, (said, usual) in told if p in points]


def _games_missed(w: Row, now: Came) -> Misses:
    ended = [(g["players"], forecasts.result(now.matchups, w["gw"], g["a"], g["b"])) for g in w["games"]]
    return [((said - y) ** 2, (0.5 - y) ** 2) for said, y in ended if y is not None]


def _premier_missed(w: Row, now: Came) -> Misses:
    ended = now.results.get(w["gw"], {})
    games = [(g, ended.get((g["home"], g["away"]))) for g in w["premier"] or []]
    return [(premier.off(g["said"], end), premier.off(g["usual"], end)) for g, end in games if end is not None]


class Kind(NamedTuple):
    """One kind of forecast: its key in the log, how a gameweek of it is scored, and whether the misses are squared (a
    typical miss is then the root of their average)."""

    key: str
    missed: Callable[[Row, Came], Misses]
    squared: bool


KINDS: Final = (
    Kind("finals", _finals_missed, False),
    Kind("players", _players_missed, True),
    Kind("games", _games_missed, False),
    Kind("premier", _premier_missed, False),
)


def verdict(gains: Sequence[float]) -> str:
    """better or worse than the guess, or early: `gains` is how much less was missed, gameweek by gameweek."""
    if len(gains) < 2 or len(set(gains)) < 2 or ttest_1samp(gains, 0).pvalue > links.SURE:
        return "early"
    return "better" if statistics.fmean(gains) > 0 else "worse"


def _averages(misses: Misses) -> tuple[float, float]:
    """What was missed on average: by us, by the guess."""
    return statistics.fmean(ours for ours, _ in misses), statistics.fmean(theirs for _, theirs in misses)


def _row(kind: Kind, log: Sequence[Row], now: Came) -> Row:
    weeks = [(w["gw"], misses) for w in log if (misses := kind.missed(w, now))]
    row: Row = {"key": kind.key, "weeks": [gw for gw, _ in weeks], "told": sum(len(m) for _, m in weeks)}
    if not weeks:
        return {**row, "off": None, "guess": None, "verdict": "waiting"}
    each = [_averages(misses) for _, misses in weeks]
    off, guess = _averages(each)
    if kind.squared:
        off, guess = off**0.5, guess**0.5
    return {**row, "off": off, "guess": guess, "verdict": verdict([theirs - ours for ours, theirs in each])}


def _held(log: Sequence[Row], now: Came) -> Row | None:
    """How often a side's final landed in the range told."""
    inside = [
        s["low"] <= now.scores[w["gw"]][s["manager"]] <= s["high"]
        for w in log
        for s in w["finals"] or []
        if s["manager"] in now.scores.get(w["gw"], {})
    ]
    return {"inside": sum(inside), "of": len(inside), "share": ties.SHARE} if inside else None


def board(state: SeasonState, log: Sequence[Row]) -> Row | None:
    """A row for each of KINDS, and the gameweeks saved that are still to be played. None before the first is saved."""
    if not log:
        return None
    now = came(state)
    return {
        "rows": [_row(kind, log, now) for kind in KINDS],
        "held": _held(log, now),
        "pending": [w["gw"] for w in log if w["gw"] not in now.scores],
        "whole": next((w["gw"] for w in log if w["finals"] and w["players"] and w["premier"]), None),
        "sure": links.SURE,
    }
