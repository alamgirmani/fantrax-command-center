"""The season projection tested on the weeks already played.

The projection (kbp.analytics.season_projection) plays out the rest of the season from each manager's expected weekly
level. The end of the season cannot be checked yet, but every week already played can. For each gameweek t from
FIRST_ORIGIN on, the season is rewound to t, the weeks after it up to the latest one loaded are simulated on the
real fixture cycle (fixed before the season, so knowing it leaks no result, and the test can start before the
projection itself has seen a full round), and each manager's expected league points gained over those weeks is set against what he
actually gained, in every table (the real head-to-head and the mean and median ghosts).

Four ways of setting a manager's level are compared, each from the season as it stood at t:

  measured  his average keeps the share of its distance from the league that the scores show to be skill
            (kbp.analytics.skill): what the projection uses;
  assumed   the same with the skill spread assumed to be ASSUMED_SPREAD points a week, as before it was measured;
  averages  his season average as it stands;
  even      everyone at the league's level.

The error is the root mean square of (expected - actual) points gained, pooled over the managers and origins. The
windows overlap (every origin runs to the same latest week), so the origins are not independent tests."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp import gameweek
from kbp.analytics import luck_tables, season_projection, skill
from kbp.domain import schedule
from kbp.records import GwLabel, Manager, Matchup, Row

FIRST_ORIGIN: Final = luck_tables.MIN_WEEKS
ASSUMED_SPREAD: Final = 6.0  # the skill spread the projection assumed until it was measured, kept to compare against
VARIANTS: Final = ("measured", "assumed", "averages", "even")


def _keeps(scores: luck_tables.Scores) -> dict[str, float]:
    """The share of each average's distance from the league that every variant keeps."""
    m = skill.measure(scores)
    if m is None:
        return {}
    n, noise_var = m["weeks"], m["noise_sd"] ** 2
    assumed = n * ASSUMED_SPREAD**2 / (n * ASSUMED_SPREAD**2 + noise_var)
    return {"measured": float(m["weight"]), "assumed": assumed, "averages": 1.0, "even": 0.0}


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
) -> tuple[dict[str, list], dict[str, float]]:
    """({variant: [expected - actual points gained, for every manager and table]}, {variant: share kept}) projecting
    from `origin` to `last`; both empty when the season as it stood then cannot be projected."""
    known = {g: rows for g, rows in matchups_by_gw.items() if (gameweek.number(g) or 0) <= origin}
    scores = luck_tables.week_scores(known)
    keeps = _keeps(scores)
    if not keeps:
        return {}, {}
    managers = sorted(next(iter(scores.values())))
    matrix = np.array([[scores[gw][m] for gw in scores] for m in managers], float)
    noise = (matrix - matrix.mean(axis=1, keepdims=True)).ravel()
    actual = gained(matchups_by_gw, [gameweek.label(w) for w in range(origin + 1, last + 1)])
    weeks = range(origin + 1, last + 1)
    out = {}
    for variant, keep in keeps.items():
        rest, _scored = season_projection.simulate_rest(
            season_projection.shrink(matrix, keep), noise, weeks, cycle, managers
        )
        out[variant] = _misses(rest, actual, managers)
    return out, keeps


def _misses(rest: Mapping[str, np.ndarray], actual: Mapping[str, Mapping[Manager, int]], managers: list) -> list:
    """Expected minus actual points gained, for every table and manager."""
    return [float(rest[t][:, i].mean()) - actual[t][m] for t in luck_tables.TABLES for i, m in enumerate(managers)]


def _pooled(errors: Mapping[str, list]) -> list[Row]:
    """Each variant's root mean square error and mean error over everything pooled."""
    return [
        {"variant": v, "rmse": round(float(np.sqrt(np.mean(np.square(e)))), 2), "bias": round(float(np.mean(e)), 2)}
        for v, e in errors.items()
    ]


def board(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """Each variant's error over every origin from FIRST_ORIGIN to the week before the latest, and the weight the
    measured variant used at each; None until there is an origin with a week after it."""
    last = max((gameweek.number(g) or 0 for g in matchups_by_gw), default=0)
    cycle = schedule.fixture_cycle(matchups_by_gw)
    if cycle is None:
        return None
    errors: dict[str, list] = {v: [] for v in VARIANTS}
    weights = []
    for origin in range(FIRST_ORIGIN, last):
        found, keeps = origin_errors(matchups_by_gw, origin, last, cycle)
        weights += [{"gw": gameweek.label(origin), "weight": round(keeps["measured"], 4)}] if found else []
        for v, e in found.items():
            errors[v] += e
    if not weights:
        return None
    origins = [w["gw"] for w in weights]
    return {"origins": origins, "through": gameweek.label(last), "variants": _pooled(errors), "weights": weights}
