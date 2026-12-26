"""Alternative league tables that take schedule luck out of the standings.

The real table pairs each manager with one opponent a week, so a 140-point week can lose to a 145 and a 70 can
win against a 60: who you drew is part of your record. Two variants add a second, fixed game every week against
a "ghost" that scores the week's average, so a season of 38 gameweeks is 76 matches:

  mean    the ghost scores the mean of that week's ten scores (it moves with outliers and margins);
  median  the ghost scores the median (half the league beats it each week, whatever the margins).

Both keep the real head-to-head, so the table still looks like a table. Results are the league's own: win 3, draw 1,
loss 0 (ties against the ghost are draws). For reference, the all-play table has every manager play the other nine
every week: no schedule luck at all, but not a table anyone can run in the app.

Only the weeks and the real matchups are read; nothing is typed in."""

import statistics
from collections.abc import Mapping, Sequence
from typing import Final

from kbp import gameweek
from kbp.domain.standings import DRAW_POINTS, WIN_POINTS
from kbp.records import GwLabel, Manager, Matchup, Row

Scores = dict[GwLabel, dict[Manager, float]]
Results = dict[Manager, dict[GwLabel, list[str]]]  # "w" / "d" / "l" per game, by week

SEASON_WEEKS: Final = 38
MIN_WEEKS: Final = 6  # weeks needed before the season is projected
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


def averages(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> dict[str, float]:
    """Each manager's average score over the weeks."""
    scores = week_scores(matchups_by_gw)
    return {m: statistics.fmean(w[m] for w in scores.values()) for m in next(iter(scores.values()), {})}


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


def points(games: Mapping[GwLabel, list[str]], weeks: Sequence[GwLabel] | None = None) -> int:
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
    pts = {m: float(points(g)) for m, g in results.items()}
    rank = _rank({m: pts[m] + pf[m] / 1e6 for m in results})  # points, then points scored, as the league breaks ties
    share = {m: points(g) / (WIN_POINTS * max(_played(g), 1)) for m, g in allplay.items()}
    rows: list[Row] = []
    for mgr, games in results.items():
        w, d, lost = _record(games)
        played = _played(games)
        luck = (
            pts[mgr] - share[mgr] * WIN_POINTS * played
        )  # table points minus what all-play predicts for this many games
        rows.append(
            {
                "manager": mgr,
                "played": played,
                "w": w,
                "d": d,
                "l": lost,
                "pts": int(pts[mgr]),
                "pf": round(pf[mgr], 2),
                "rank": rank[mgr],
                "luckPts": round(luck, 2),
            }
        )
    return sorted(rows, key=lambda r: r["rank"])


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


def board(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """The three tables and the all-play reference after every gameweek loaded. None until a week of matchups is
    loaded."""
    scores = week_scores(matchups_by_gw)
    if not scores:
        return None
    results: dict[str, Results] = {t: game_results(matchups_by_gw, scores, t) for t in (*TABLES, "allplay")}
    by_week = [_after_week(results, scores, k) for k in range(1, len(scores) + 1)]
    return {
        "weeks": len(scores),
        "season_weeks": SEASON_WEEKS,
        "titles": TITLES,
        "by_week": by_week,
        "above_ghost": {k: _above_ghost(scores, k) for k in ("mean", "median")},
        "min_weeks": MIN_WEEKS,
    }
