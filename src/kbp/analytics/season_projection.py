"""Where each table is heading: the rest of the season played out thousands of times from here.

The remaining gameweeks are known (the league's fixed fixture cycle, kbp.domain.schedule), so what is simulated is
only the scores. Each manager's weekly score is his expected level plus a draw from this league's own week-to-week
noise (what a manager scores relative to his own average, pooled over everyone). His
expected level is his season average pulled back toward the league's: after a dozen weeks an average carries only
part of a manager's true level, so the pull is the share of the spread in managers' averages that is skill rather
than noise, `n·t² / (n·t² + s²)` with n the weeks played, t the spread of true skill and s the weekly noise, both
measured from the season's scores (kbp.analytics.skill). When the averages are no more spread than luck alone would
make them, t is zero and every manager is simulated at the league's level. Every table is then totalled from the current
points plus the simulated rest, all on the same simulated scores: the real head-to-head (the real pairings), the mean
ghost, the median ghost and the all-play reference. The answer is a distribution (expected points, an 80% range, the
chance of each place), not a forecast of one table."""

from collections.abc import Mapping, Sequence

import numpy as np

from kbp import gameweek
from kbp.analytics import luck_tables, skill
from kbp.analytics.luck_tables import SEASON_WEEKS, Results, Scores
from kbp.domain import schedule
from kbp.domain.standings import DRAW_POINTS, WIN_POINTS
from kbp.records import GwLabel, Manager, Matchup, Row

SIMS = 2000
SEED = 1
LOW, HIGH = 10, 90  # percentiles of the range shown


def shrink(matrix: np.ndarray, keep: float) -> np.ndarray:
    """Each manager's expected weekly level: the league's, plus the share `keep` of his average's distance from it.
    `matrix` is managers x weeks."""
    level = matrix.mean()
    return level + keep * (matrix.mean(axis=1) - level)


def _week_points(week: np.ndarray, pairs: Sequence[tuple[int, int]], allplay: bool) -> dict[str, np.ndarray]:
    """League points every table gives in one gameweek for each simulated season: `week` is sims x managers. The
    all-play table, by far the slowest, only when asked for."""
    a, b = (np.array(side) for side in zip(*pairs, strict=True))
    h2h = np.zeros_like(week)
    h2h[:, a] = WIN_POINTS * (week[:, a] > week[:, b]) + DRAW_POINTS * (week[:, a] == week[:, b])
    h2h[:, b] = WIN_POINTS * (week[:, b] > week[:, a]) + DRAW_POINTS * (week[:, a] == week[:, b])
    mean, median = week.mean(axis=1, keepdims=True), np.median(week, axis=1, keepdims=True)
    out = {
        "h2h": h2h,
        "mean": h2h + WIN_POINTS * (week > mean) + DRAW_POINTS * (week == mean),
        "median": h2h + WIN_POINTS * (week > median) + DRAW_POINTS * (week == median),
    }
    if allplay:
        beat = (week[:, :, None] > week[:, None, :]).sum(axis=2)
        drew = (week[:, :, None] == week[:, None, :]).sum(axis=2) - 1
        out["allplay"] = WIN_POINTS * beat + DRAW_POINTS * drew
    return out


def _distribution(manager: Manager, now: float, totals: np.ndarray, ranks: np.ndarray, size: int) -> Row:
    """One manager's line in one table: points now, expected final points with an 80% range, and the odds of each
    place (index 0 is first)."""
    place = np.bincount(ranks, minlength=size + 1)[1:] / len(ranks)
    return {
        "manager": manager,
        "now": now,
        "expected": round(float(totals.mean()), 1),
        "low": round(float(np.percentile(totals, LOW)), 1),
        "high": round(float(np.percentile(totals, HIGH)), 1),
        "rank_mean": round(float(ranks.mean()), 2),
        "places": [round(float(p), 3) for p in place],
        "p_first": round(float(place[0]), 3),
        "p_top3": round(float(place[:3].sum()), 3),
        "p_bottom3": round(float(place[-3:].sum()), 3),
    }


def _ranks(points: np.ndarray, scored: np.ndarray) -> np.ndarray:
    """Place (1 = best) of every manager in every simulated season: table points, then points scored."""
    return np.argsort(np.argsort(-(points + scored / 1e6), axis=1, kind="stable"), axis=1) + 1


def simulate_rest(
    level: np.ndarray,
    noise: np.ndarray,
    gws: Sequence[int],
    cycle: schedule.Cycle,
    managers: Sequence[Manager],
    allplay: bool = True,
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """League points each table adds over the remaining gameweeks, and the points scored, for every simulated season."""
    rng = np.random.default_rng(SEED)
    index = {m: i for i, m in enumerate(managers)}
    totals = {t: np.zeros((SIMS, len(managers))) for t in (*luck_tables.TABLES, *(["allplay"] if allplay else []))}
    scored = np.zeros((SIMS, len(managers)))
    for gw in gws:
        week = level[None, :] + rng.choice(noise, size=(SIMS, len(managers)))
        scored += week
        pairs = [(index[a], index[b]) for a, b in schedule.pairings(cycle, gw)]
        for table, pts in _week_points(week, pairs, allplay).items():
            totals[table] += pts
    return totals, scored


def _current(
    results: Mapping[str, Results], scores: Scores, managers: Sequence[Manager]
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    now = {t: np.array([float(luck_tables.points(res[m])) for m in managers]) for t, res in results.items()}
    scored = np.array([sum(week[m] for week in scores.values()) for m in managers])
    return now, scored


def _tables(
    results: Mapping[str, Results],
    scores: Scores,
    managers: Sequence[Manager],
    rest: Mapping[str, np.ndarray],
    rest_scored: np.ndarray,
) -> dict[str, list[Row]]:
    """Every table's projected finish: the points so far plus the simulated rest, manager by manager."""
    now, scored_now = _current(results, scores, managers)
    tables: dict[str, list[Row]] = {}
    for table in results:
        final = now[table][None, :] + rest[table]
        ranks = _ranks(final, scored_now[None, :] + rest_scored)
        rows = [
            _distribution(m, float(now[table][i]), final[:, i], ranks[:, i], len(managers))
            for i, m in enumerate(managers)
        ]
        tables[table] = sorted(rows, key=lambda r: r["rank_mean"])
    return tables


def _playable(scores: Scores, cycle: schedule.Cycle | None) -> bool:
    played = max((gameweek.number(gw) or 0 for gw in scores), default=0)
    return cycle is not None and len(scores) >= luck_tables.MIN_WEEKS and played < SEASON_WEEKS


def project(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """The projected end of the season for every table, or None until the fixture cycle is known and there are
    enough weeks to estimate the noise."""
    scores = luck_tables.week_scores(matchups_by_gw)
    cycle = schedule.fixture_cycle(matchups_by_gw)
    if cycle is None or not _playable(scores, cycle):
        return None
    managers = sorted(next(iter(scores.values())))
    matrix = np.array([[scores[gw][m] for gw in scores] for m in managers], float)
    measured = skill.measure(scores)
    keep = float(measured["weight"]) if measured else 0.0
    level = shrink(matrix, keep)
    noise = (matrix - matrix.mean(axis=1, keepdims=True)).ravel()
    played = max(gameweek.number(gw) or 0 for gw in scores)
    rest, rest_scored = simulate_rest(level, noise, range(played + 1, SEASON_WEEKS + 1), cycle, managers)
    results = {t: luck_tables.game_results(matchups_by_gw, scores, t) for t in (*luck_tables.TABLES, "allplay")}
    return {
        "weeks_left": SEASON_WEEKS - played,
        "sims": SIMS,
        "keep": round(keep, 2),
        "skill": measured,
        "level": {m: round(float(level[i]), 1) for i, m in enumerate(managers)},
        "tables": _tables(results, scores, managers, rest, rest_scored),
    }
