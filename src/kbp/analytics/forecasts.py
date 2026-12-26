"""Forecasts that can be checked: every matchup of the coming gameweek, forecast before it is played, logged, and
scored once the result is in.

Two methods are forecast and scored side by side, the same two the Next Opponent tab shows:

  players  both best XIs, simulated (matchup_sim.win_chance on the level-adjusted form model);
  history  each side scoring as its season has gone (next_opponent.history_odds, a normal approximation).

Both keep only the share of the gap between the two sides that the league's scores show to be skill
(kbp.analytics.skill): what the Next Opponent tab shows. Weeks logged before that adjustment (GW14) carry the
unadjusted odds the tab showed then.

A forecast is made for all five games of a week, not only the user's, so the record fills five times as fast. The
log is written by `kbp ingest` (right after a week lands, for the next one) and `kbp forecast`; the build only reads
it, so building never changes a tracked file. The score is the Brier score, the mean squared gap between the
forecast and the result (win 1, draw 0.5, loss 0): 0.25 is what "every game is a coin flip" earns, lower is better."""

import statistics
from collections.abc import Mapping, Sequence
from typing import Final

from kbp import gameweek
from kbp.analytics import luck_tables, matchup_sim, next_opponent, skill, wire_board
from kbp.analytics.season import Season
from kbp.domain import schedule
from kbp.records import GwLabel, Manager, Matchup, Row

METHODS: Final = ("players", "history")
COIN_FLIP_BRIER: Final = 0.25


def game_odds(
    players: Mapping[Manager, Sequence[Row]],
    scores: Mapping[GwLabel, Mapping[Manager, float]],
    a: Manager,
    b: Manager,
    weight: float,
) -> Row | None:
    """The forecast that `a` beats `b`, both ways, keeping the share `weight` of each gap that the league's scores
    show to be skill (kbp.analytics.skill; 1.0 keeps all of it), or None when either side has no legal XI."""
    xa, xb = (matchup_sim.best_xi_indices(players.get(m, [])) for m in (a, b))
    if xa is None or xb is None:
        return None
    p_players = matchup_sim.win_chance(players[a], xa, [players[b][i] for i in xb], weight)
    p_history = next_opponent.history_odds(
        next_opponent.scoreboard(scores, a), next_opponent.scoreboard(scores, b), weight
    )
    return {"a": a, "b": b, "players": p_players, "history": round(p_history, 4)}


def week_forecast(season: Season) -> Row | None:
    """Every game of the gameweek after the latest one loaded, or None until the fixture cycle and the squads are
    known (or the season is over)."""
    state = season.state
    cycle = schedule.fixture_cycle(state.get("matchups") or {})
    wire = wire_board.compute(state, season.league, season.expectations)
    gw = state["meta"]["elapsed_gw"] + 1
    if cycle is None or wire is None or gw > season.league.season_gws:
        return None
    scores = luck_tables.week_scores(state["matchups"])
    _squads, players, _unprojected, _offset = next_opponent.projected_squads(state, wire, scores, season.league)
    weight = skill.weight(scores)
    games = [game_odds(players, scores, a, b, weight) for a, b in schedule.pairings(cycle, gw)]
    return {"gw": gameweek.label(gw), "through_gw": gw - 1, "games": [g for g in games if g]}


def result(matchups: Mapping[GwLabel, Sequence[Matchup]], gw: GwLabel, a: Manager, b: Manager) -> float | None:
    """`a`'s result against `b` in `gw`: 1 a win, 0.5 a draw, 0 a loss; None until that game is loaded."""
    for m in matchups.get(gw, []):
        sides = {m["home"]: m["homeFPts"], m["away"]: m["awayFPts"]}
        if set(sides) == {a, b}:
            return 1.0 if sides[a] > sides[b] else 0.5 if sides[a] == sides[b] else 0.0
    return None


def _settled(log: Sequence[Row], matchups: Mapping[GwLabel, Sequence[Matchup]]) -> list[Row]:
    """Every logged game whose result is in, with that result as `outcome`."""
    out = []
    for week in log:
        for g in week["games"]:
            outcome = result(matchups, week["gw"], g["a"], g["b"])
            if outcome is not None:
                out.append({**g, "gw": week["gw"], "outcome": outcome})
    return out


def method_score(games: Sequence[Row], method: str) -> Row:
    """How one method has done: Brier score, and how often its favourite won (draws and 50% calls left out)."""
    called = [g for g in games if g[method] != 0.5 and g["outcome"] != 0.5]
    return {
        "method": method,
        "brier": round(statistics.fmean((g[method] - g["outcome"]) ** 2 for g in games), 4),
        "called": len(called),
        "right": sum((g[method] > 0.5) == (g["outcome"] == 1.0) for g in called),
    }


def score(log: Sequence[Row], matchups: Mapping[GwLabel, Sequence[Matchup]], user: Manager) -> Row:
    """The forecast record as plain data: how each method has scored on the games already played, which logged
    weeks are still to be played, and the user's own games forecast and settled."""
    games = _settled(log, matchups)
    settled_weeks = {g["gw"] for g in games}
    return {
        "logged_weeks": [w["gw"] for w in log],
        "pending_weeks": [w["gw"] for w in log if w["gw"] not in settled_weeks],
        "settled_games": len(games),
        "coin_flip_brier": COIN_FLIP_BRIER,
        "methods": [method_score(games, m) for m in METHODS] if games else [],
        "mine": [g for g in games if user in (g["a"], g["b"])],
    }
