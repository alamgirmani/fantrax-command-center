"""Alternative league tables that take schedule luck out of the standings, and a test of which one does it best.

The real table pairs each manager with one opponent a week, so a 140-point week can lose to a 145 and a 70 can
win against a 60: who you drew is part of your record. Two variants add a second, fixed game every week against
a "ghost" that scores the week's average, so a season of 38 gameweeks is 76 matches:

  mean    the ghost scores the mean of that week's ten scores (it moves with outliers and margins);
  median  the ghost scores the median (half the league beats it each week, whatever the margins).

Both keep the real head-to-head, so the table still looks like a table. Results are the league's own: win 3, draw 1,
loss 0 (ties against the ghost are draws). For reference, the all-play table has every manager play the other nine
every week: no schedule luck at all, but not a table anyone can run in the app.

Which is better is measured, not assumed, on the weeks loaded, two ways. Reliability: the share of the spread in a
manager's weekly table points that belongs to the manager rather than to the week-to-week noise (an intraclass
correlation of the whole season's average; resampling the weeks gives an interval and a head-to-head comparison of
the tables). Validity: split the weeks in two at random, many times, and ask whether a manager's table points in one
half line up with his plain points scored in the other, which is what a table is supposed to rank by. A table that
ranks by skill rather than by schedule scores high on both. Only the weeks and the real matchups are read; nothing
is typed in."""

import statistics
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp import gameweek
from kbp.analytics.edge_core import corr
from kbp.domain.standings import DRAW_POINTS, WIN_POINTS
from kbp.records import GwLabel, Manager, Matchup, Row

Scores = dict[GwLabel, dict[Manager, float]]
Results = dict[Manager, dict[GwLabel, list[str]]]  # "w" / "d" / "l" per game, by week

SPLITS: Final = 400  # random half-splits of the loaded weeks (validity)
SIMS: Final = 300  # simulated seasons per setting
SEASON_WEEKS: Final = 38
SPREADS: Final = (3.0, 6.0, 9.0)  # true skill spread between managers, points a week
CENTRAL_SPREAD: Final = 6.0  # the setting the verdict reads: about the spread of the managers' season averages
SEED: Final = 0
MIN_WEEKS: Final = 6  # weeks needed before the methods are compared at all
POINTS: Final = {"w": WIN_POINTS, "d": DRAW_POINTS, "l": 0}

TABLES: Final = ("h2h", "mean", "median")
TITLES: Final = {
    "h2h": "Real head-to-head",
    "mean": "Head-to-head + the week's mean",
    "median": "Head-to-head + the week's median",
    "allplay": "All-play (reference)",
}


def week_scores(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Scores:
    """{gameweek: {manager: score}}, in gameweek order."""
    out: Scores = {}
    for gw, rows in matchups_by_gw.items():
        scores: dict[Manager, float] = {}
        for r in rows:
            scores[r["away"]], scores[r["home"]] = r["awayFPts"], r["homeFPts"]
        out[gw] = scores
    return dict(sorted(out.items(), key=lambda kv: gameweek.number(kv[0]) or 0))


def _result(mine: float, theirs: float) -> str:
    return "w" if mine > theirs else ("d" if mine == theirs else "l")


def _ghost(kind: str, scores: Mapping[Manager, float]) -> float:
    values = list(scores.values())
    return statistics.fmean(values) if kind == "mean" else statistics.median(values)


def _real_games(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Results:
    out: Results = {}
    for gw, rows in matchups_by_gw.items():
        for r in rows:
            out.setdefault(r["away"], {})[gw] = [_result(r["awayFPts"], r["homeFPts"])]
            out.setdefault(r["home"], {})[gw] = [_result(r["homeFPts"], r["awayFPts"])]
    return out


def game_results(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]], scores: Scores, table: str) -> Results:
    """Every manager's results by week under one table: `h2h`, `mean`, `median` or `allplay`."""
    real = _real_games(matchups_by_gw)
    out: Results = {m: {} for m in real}
    for gw, week in scores.items():
        ghost = _ghost(table, week) if table in ("mean", "median") else None
        for mgr, score in week.items():
            if table == "allplay":
                out[mgr][gw] = [_result(score, other) for m, other in week.items() if m != mgr]
            else:
                out[mgr][gw] = [*real[mgr][gw], *([_result(score, ghost)] if ghost is not None else [])]
    return out


def _points(games: Mapping[GwLabel, list[str]], weeks: Sequence[GwLabel] | None = None) -> int:
    return sum(POINTS[r] for gw, rs in games.items() if weeks is None or gw in weeks for r in rs)


def _played(games: Mapping[GwLabel, list[str]], weeks: Sequence[GwLabel] | None = None) -> int:
    return sum(len(rs) for gw, rs in games.items() if weeks is None or gw in weeks)


def _rank(values: Mapping[Manager, float]) -> dict[Manager, int]:
    order = sorted(values, key=lambda m: -values[m])
    return {m: i + 1 for i, m in enumerate(order)}


def _record(games: Mapping[GwLabel, list[str]]) -> tuple[int, int, int]:
    flat = [r for rs in games.values() for r in rs]
    return flat.count("w"), flat.count("d"), flat.count("l")


def _table_rows(results: Results, scores: Scores, allplay: Results) -> list[Row]:
    pf = {m: sum(week[m] for week in scores.values() if m in week) for m in results}
    pts = {m: float(_points(g)) for m, g in results.items()}
    rank = _rank({m: pts[m] + pf[m] / 1e6 for m in results})  # points, then points scored, as the league breaks ties
    share = {m: _points(g) / (WIN_POINTS * max(_played(g), 1)) for m, g in allplay.items()}
    rows: list[Row] = []
    for mgr, games in results.items():
        w, d, lost = _record(games)
        played = _played(games)
        luck = (
            pts[mgr] - share[mgr] * WIN_POINTS * played
        )  # table points minus what all-play predicts for this many games
        rows.append(
            {"manager": mgr, "played": played, "w": w, "d": d, "l": lost, "pts": int(pts[mgr]), "pf": round(pf[mgr], 2),
             "rank": rank[mgr], "luckPts": round(luck, 2)}
        )  # fmt: skip
    return sorted(rows, key=lambda r: r["rank"])


def _weekly_points(results: Results, managers: Sequence[Manager], weeks: Sequence[GwLabel]) -> np.ndarray:
    """Points per game each manager took in each week, as a managers x weeks matrix."""
    return np.array([[_points({gw: results[m][gw]}) / len(results[m][gw]) for gw in weeks] for m in managers], float)


def _reliability(x: np.ndarray) -> float | None:
    """Share of the spread in weekly points that belongs to the manager (one-way intraclass correlation of the mean
    of all the weeks): (between-manager mean square - within) / between. None when there is no spread to explain."""
    n, k = x.shape
    between = k * ((x.mean(axis=1) - x.mean()) ** 2).sum() / (n - 1)
    within = ((x - x.mean(axis=1, keepdims=True)) ** 2).sum() / (n * (k - 1))
    return float((between - within) / between) if between > 0 else None


def _validity(x: np.ndarray, scored: np.ndarray, rng: np.random.Generator) -> float | None:
    """Average over random half-splits of the weeks of how well a manager's table points in one half line up with
    his points scored in the other half (both directions)."""
    k = x.shape[1]
    out = []
    for _ in range(SPLITS):
        order = rng.permutation(k)
        a, b = order[: k // 2], order[k // 2 :]
        for u, v in ((a, b), (b, a)):
            r = corr(list(x[:, u].mean(axis=1)), list(scored[:, v].mean(axis=1)))
            if r is not None:
                out.append(r)
    return round(statistics.fmean(out), 3) if out else None


def observed(tables: Mapping[str, Results], scores: Scores) -> Row | None:
    """Reliability and validity of each table on the weeks actually played. With a dozen weeks and ten managers
    these are noisy (a negative reliability means the managers' weekly points differ less between managers than
    within one), so they describe this season; `simulate` is what compares the methods."""
    weeks = list(scores)
    if len(weeks) < MIN_WEEKS:
        return None
    managers = sorted(next(iter(scores.values())))
    scored = np.array([[scores[gw][m] for gw in weeks] for m in managers], float)
    out: Row = {}
    for name, results in tables.items():
        x = _weekly_points(results, managers, weeks)
        r = _reliability(x)
        out[name] = {
            "reliability": None if r is None else round(r, 3),
            "validity": _validity(x, scored, np.random.default_rng(SEED)),
        }
    return out


# ---- the experiment that can tell the tables apart: seasons with a known truth -------------------------------


def _ranks(x: np.ndarray) -> np.ndarray:
    return pd.Series(x).rank().to_numpy()


def _pair_points(week: np.ndarray, order: np.ndarray) -> np.ndarray:
    """League points each manager takes in one head-to-head round where `order` lists the managers pair by pair."""
    a, b = order[0::2], order[1::2]
    out = np.zeros(len(week))
    out[a] = WIN_POINTS * (week[a] > week[b]) + DRAW_POINTS * (week[a] == week[b])
    out[b] = WIN_POINTS * (week[b] > week[a]) + DRAW_POINTS * (week[a] == week[b])
    return out


def _versus(week: np.ndarray, ghost: float) -> np.ndarray:
    return WIN_POINTS * (week > ghost) + DRAW_POINTS * (week == ghost)


def _season_totals(season: np.ndarray, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Table points for every table, from a managers x weeks matrix of scores and a random pairing each week."""
    n = season.shape[0]
    totals = {t: np.zeros(n) for t in (*TABLES, "allplay")}
    for week in season.T:
        h2h = _pair_points(week, rng.permutation(n))
        totals["h2h"] += h2h
        totals["mean"] += h2h + _versus(week, week.mean())
        totals["median"] += h2h + _versus(week, np.median(week))
        totals["allplay"] += _all_play(week)
    return totals


def _all_play(week: np.ndarray) -> np.ndarray:
    beat = (week[:, None] > week[None, :]).sum(axis=1)
    drew = (week[:, None] == week[None, :]).sum(axis=1) - 1
    return WIN_POINTS * beat + DRAW_POINTS * drew


def _one_season(skill: np.ndarray, noise: np.ndarray, weeks: int, rng: np.random.Generator) -> Row:
    season = skill[:, None] + rng.choice(noise, size=(len(skill), weeks))
    totals = _season_totals(season, rng)
    totals["points"] = season.sum(axis=1)
    best = int(skill.argmax())
    score = {}
    for name, pts in totals.items():
        tie_break = season.sum(axis=1) / 1e6
        score[name] = {
            "corr": float(np.corrcoef(_ranks(pts), _ranks(skill))[0, 1]),
            "leader": float(int((pts + tie_break).argmax()) == best),
        }
    return score


def simulate(scores: Scores, weeks: int, spread: float) -> Row:
    """Play `SIMS` seasons of `weeks` gameweeks with a known skill for each manager (normal, `spread` points a week
    standard deviation) and week-to-week noise drawn from this league's real scores (their deviation from each
    manager's own average), so skew and outliers are the league's own. Pairings are random each week. For every
    table: how well it ranks the managers by true skill (rank correlation) and how often its leader is the best team."""
    managers = sorted(next(iter(scores.values())))
    matrix = np.array([[scores[gw][m] for gw in scores] for m in managers], float)
    noise = (matrix - matrix.mean(axis=1, keepdims=True)).ravel()
    rng = np.random.default_rng(SEED)
    runs = [_one_season(rng.normal(0, spread, len(managers)), noise, weeks, rng) for _ in range(SIMS)]
    out: Row = {}
    for name in runs[0]:
        corrs = np.array([r[name]["corr"] for r in runs])
        out[name] = {
            "corr": round(float(corrs.mean()), 3),
            "se": round(float(corrs.std(ddof=1) / np.sqrt(SIMS)), 3),
            "leader": round(float(np.mean([r[name]["leader"] for r in runs])), 3),
        }
    paired = np.array([r["mean"]["corr"] - r["median"]["corr"] for r in runs])
    out["mean_minus_median"] = {
        "diff": round(float(paired.mean()), 3),
        "se": round(float(paired.std(ddof=1) / np.sqrt(SIMS)), 3),
    }
    return out


def verdict(sim: Mapping[str, Mapping[str, Mapping[str, Mapping[str, float]]]], weeks: int, spread: float) -> Row:
    """Which of the mean and median tables ranks by true skill better in the simulation at `weeks` and `spread`, and
    whether the gap is more than twice its own simulation error (too big to come from the random seasons). Also
    whether both beat the real table at every horizon and spread simulated, so the conclusion does not hang on one
    setting."""
    one = sim[str(weeks)][str(spread)]
    diff, se = one["mean_minus_median"]["diff"], one["mean_minus_median"]["se"]
    both_beat_real = all(
        run[t]["corr"] > run["h2h"]["corr"]
        for by_spread in sim.values()
        for run in by_spread.values()
        for t in ("mean", "median")
    )
    return {
        "best": "mean" if diff >= 0 else "median",
        "diff": abs(diff),
        "decisive": abs(diff) > 2 * se,
        "both_beat_real": both_beat_real,
    }


def luck_spread(results: Results, allplay: Results) -> float:
    """Spread (standard deviation, in percent of the points available) of how far each manager's table points sit
    from what the all-play read of the same weeks predicts. Smaller means the table leaves less to the schedule."""
    gaps = [
        100 * (_points(g) / (WIN_POINTS * _played(g)) - _points(allplay[m]) / (WIN_POINTS * _played(allplay[m])))
        for m, g in results.items()
    ]
    return round(statistics.pstdev(gaps), 2)


def _above_ghost(scores: Scores, kind: str) -> float:
    """Average number of the ten teams that beat the ghost in a week (always 5 for the median)."""
    return round(statistics.fmean(sum(s > _ghost(kind, week) for s in week.values()) for week in scores.values()), 2)


def _side_by_side(results: Mapping[str, Results], scores: Scores) -> list[Row]:
    """One row per manager, in the real table's order, with his line in every table and the places gained or lost
    against the real table."""
    by_table = {
        name: {r["manager"]: r for r in _table_rows(res, scores, results["allplay"])} for name, res in results.items()
    }
    rows = [{"manager": m, **{name: by_table[name][m] for name in by_table}} for m in by_table["h2h"]]
    rows.sort(key=lambda r: r["h2h"]["rank"])
    for r in rows:
        for name in by_table:
            r[name] = {**r[name], "vsRealRank": r["h2h"]["rank"] - r[name]["rank"]}
    return rows


def _through(results: Results, weeks: Sequence[GwLabel]) -> Results:
    return {m: {gw: g for gw, g in games.items() if gw in weeks} for m, games in results.items()}


def _after_week(results: Mapping[str, Results], scores: Scores, upto: int) -> Row:
    """Every table as it stood after the first `upto` gameweeks, with what each manager did in the last of them
    (his score, and his result against the real opponent, the mean ghost and the median ghost)."""
    weeks = list(scores)[:upto]
    last = weeks[-1]
    sofar = {name: _through(res, weeks) for name, res in results.items()}
    rows = _side_by_side(sofar, {gw: scores[gw] for gw in weeks})
    for r in rows:
        mgr = r["manager"]
        r["week"] = {
            "score": scores[last][mgr],
            "real": results["h2h"][mgr][last][0],
            "mean": results["mean"][mgr][last][-1],
            "median": results["median"][mgr][last][-1],
        }
    return {
        "gw": last,
        "ghost": {k: round(_ghost(k, scores[last]), 2) for k in ("mean", "median")},
        "rows": rows,
    }


def _trajectory(by_week: Sequence[Row]) -> dict[str, dict[Manager, list[int]]]:
    """Each manager's place in each table after every gameweek."""
    out: dict[str, dict[Manager, list[int]]] = {t: {} for t in (*TABLES, "allplay")}
    for week in by_week:
        for r in week["rows"]:
            for table, places in out.items():
                places.setdefault(r["manager"], []).append(r[table]["rank"])
    return out


def _simulations(scores: Scores) -> Row | None:
    """The experiment at the current number of weeks and at a full season, at each skill spread; None while the
    season is too short to estimate how noisy a week is."""
    if len(scores) < MIN_WEEKS:
        return None
    return {str(w): {str(s): simulate(scores, w, s) for s in SPREADS} for w in sorted({len(scores), SEASON_WEEKS})}


def board(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """The three tables and the all-play reference after every gameweek loaded, how each manager's place moved,
    what the weeks show, and the simulation that compares the methods. None until a week of matchups is loaded."""
    scores = week_scores(matchups_by_gw)
    if not scores:
        return None
    results: dict[str, Results] = {t: game_results(matchups_by_gw, scores, t) for t in (*TABLES, "allplay")}
    sim = _simulations(scores)
    by_week = [_after_week(results, scores, k) for k in range(1, len(scores) + 1)]
    return {
        "weeks": len(scores),
        "season_weeks": SEASON_WEEKS,
        "titles": TITLES,
        "by_week": by_week,
        "trajectory": _trajectory(by_week),
        "luck_spread": {t: luck_spread(results[t], results["allplay"]) for t in TABLES},
        "above_ghost": {k: _above_ghost(scores, k) for k in ("mean", "median")},
        "observed": observed(results, scores),
        "simulation": sim,
        "central_spread": CENTRAL_SPREAD,
        "spreads": list(SPREADS),
        "sim_seasons": SIMS,
        "verdict": verdict(sim, SEASON_WEEKS, CENTRAL_SPREAD) if sim else None,
        "min_weeks": MIN_WEEKS,
    }
