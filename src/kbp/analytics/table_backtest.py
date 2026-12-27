"""The season projection tested on the weeks already played.

The projection (kbp.analytics.season_projection) plays out the rest of the season from each manager's expected weekly
level. The end of the season cannot be checked yet, but every week already played can. For each gameweek t from
FIRST_ORIGIN on, the season is rewound to t, the weeks after it up to the latest one loaded are simulated on the
real fixture cycle (fixed before the season, so knowing it leaks no result, and the test can start before the
projection itself has seen a full round), and each manager's expected league points gained over those weeks is set
against what he actually gained, in every table (the real head-to-head and the mean and median ghosts).

Four ways of setting a manager's level are compared, each from the season as it stood at t:

  measured  his average keeps the share of its distance from the league that the scores can vouch for as skill
            (the 90% lower bound of the skill spread, kbp.analytics.skill): what the projection uses;
  central   the same at the central estimate of the skill spread;
  averages  his season average as it stands;
  even      everyone at the league's level.

The error is the root mean square of (expected - actual) points gained, pooled over the managers and origins. The
windows overlap (every origin runs to the same latest week), so the origins are not independent tests.

The finished seasons are tested the same way (`history`), to their real end: what the projection missed the final table
by from each gameweek is how far to trust it at that stage of this one."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp import gameweek
from kbp.analytics import luck_tables, season_projection, skill
from kbp.domain import schedule
from kbp.records import GwLabel, Manager, Matchup, Row

FIRST_ORIGIN: Final = luck_tables.MIN_WEEKS
VARIANTS: Final = ("measured", "central", "averages", "even")


def keeps(scores: luck_tables.Scores) -> dict[str, float]:
    """The share of each average's distance from the league that every variant keeps."""
    m = skill.measure(scores)
    if m is None:
        return {}
    return {"measured": float(m["weight"]), "central": float(m["central_weight"]), "averages": 1.0, "even": 0.0}


def gained(
    matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]], weeks: Sequence[GwLabel]
) -> dict[str, dict[Manager, int]]:
    """{table: {manager: league points won in `weeks`}} for the real head-to-head and both ghosts."""
    scores = luck_tables.week_scores(matchups_by_gw)
    out = {}
    for table in luck_tables.TABLES:
        results = luck_tables.game_results(matchups_by_gw, scores, table)
        out[table] = {m: luck_tables.points(games, weeks) for m, games in results.items()}
    return out


def origin_errors(
    matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]], origin: int, last: int, cycle: schedule.Cycle
) -> tuple[dict[str, list[float]], dict[str, float]]:
    """({variant: [expected - actual points gained, for every manager and table]}, {variant: share kept}) projecting
    from `origin` to `last`; both empty when the season as it stood then cannot be projected."""
    known = {g: rows for g, rows in matchups_by_gw.items() if (gameweek.number(g) or 0) <= origin}
    scores = luck_tables.week_scores(known)
    kept = keeps(scores)
    if not kept:
        return {}, {}
    managers = sorted(next(iter(scores.values())))
    matrix = np.array([[scores[gw][m] for gw in scores] for m in managers], float)
    noise = (matrix - matrix.mean(axis=1, keepdims=True)).ravel()
    actual = gained(matchups_by_gw, [gameweek.label(w) for w in range(origin + 1, last + 1)])
    weeks = range(origin + 1, last + 1)
    out = {}
    for variant, keep in kept.items():
        rest, _scored = season_projection.simulate_rest(
            season_projection.shrink(matrix, keep), noise, weeks, cycle, managers, allplay=False
        )
        out[variant] = _misses(rest, actual, managers)
    return out, kept


def _misses(
    rest: Mapping[str, np.ndarray], actual: Mapping[str, Mapping[Manager, int]], managers: list[Manager]
) -> list[float]:
    """Expected minus actual points gained, for every table and manager."""
    return [float(rest[t][:, i].mean()) - actual[t][m] for t in luck_tables.TABLES for i, m in enumerate(managers)]


def _rmse(errors: Sequence[float]) -> float:
    return float(np.sqrt(np.mean(np.square(errors))))


def _pooled(found: Sequence[Mapping[str, list[float]]]) -> list[Row]:
    """Each variant's root mean square error and mean error over the misses of every origin."""
    pooled = {v: [e for origin in found for e in origin[v]] for v in VARIANTS}
    return [{"variant": v, "rmse": round(_rmse(e), 2), "bias": round(float(np.mean(e)), 2)} for v, e in pooled.items()]


def _every_origin(
    matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]], last: int
) -> dict[GwLabel, tuple[dict[str, list[float]], dict[str, float]]]:
    """{origin: its `origin_errors`} for every one that can be projected; none without a fixture cycle."""
    cycle = schedule.fixture_cycle(matchups_by_gw)
    if cycle is None:
        return {}
    every = {gameweek.label(o): origin_errors(matchups_by_gw, o, last, cycle) for o in range(FIRST_ORIGIN, last)}
    return {gw: told for gw, told in every.items() if told[0]}


def _tested(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> tuple[Row, dict[GwLabel, float]] | None:
    """(the season's `board`, {origin: the projection's typical miss in the real table from that week on})."""
    last = max((gameweek.number(g) or 0 for g in matchups_by_gw), default=0)
    told = _every_origin(matchups_by_gw, last)
    if not told:
        return None
    row = {
        "origins": list(told),
        "through": gameweek.label(last),
        "variants": _pooled([found for found, _kept in told.values()]),
        "weights": [{"gw": gw, "weight": round(kept["measured"], 4)} for gw, (_found, kept) in told.items()],
    }
    managers = len(next(iter(told.values()))[0]["measured"]) // len(luck_tables.TABLES)  # the real table comes first
    real = {gw: round(_rmse(found["measured"][:managers]), 1) for gw, (found, _kept) in told.items()}
    return row, real


def board(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """Each variant's error over every origin from FIRST_ORIGIN to the week before the latest, and the weight the
    measured variant used at each; None until there is an origin with a week after it."""
    tested = _tested(matchups_by_gw)
    return tested and tested[0]


def history(past: Mapping[str, Mapping[GwLabel, Sequence[Matchup]]]) -> Row | None:
    """{seasons: [{season, variants, missed: {gameweek: the typical miss of a manager's final points in the real table,
    projected from there}}]} for every finished season, the oldest first; None without one."""
    seasons = [
        {"season": season, "variants": tested[0]["variants"], "missed": tested[1]}
        for season, weeks in sorted(past.items())
        if (tested := _tested(weeks)) is not None
    ]
    return {"seasons": seasons} if seasons else None
