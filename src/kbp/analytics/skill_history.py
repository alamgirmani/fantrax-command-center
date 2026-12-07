"""How much of the gap between managers is skill: this season as its weeks add up, the league's past seasons, and
the test on those seasons that chose which estimate of the skill to trust (kbp.analytics.skill).

For every season it gives the skill measured on all of it, and the path of the share of a gap trusted as skill after
each week (the lower bound the odds and the projection use, and the central estimate). For every finished past
season it scores the ways of setting that share from the season as it stood before each week, as
kbp.analytics.table_backtest does for this one: the final table projected from every week from GW6, and next
week's odds from each side's score history (kbp.analytics.next_opponent.history_odds, Brier score; a coin flip
scores 0.25). And it shows how far a team's season average carries over to its next season (same team name)."""

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp import gameweek
from kbp.analytics import luck_tables, next_opponent, skill, table_backtest
from kbp.records import GwLabel, Matchup, Row

type Weeks = Mapping[GwLabel, Sequence[Matchup]]

ODDS_FROM: Final = 5  # the first week forecast, as in kbp.analytics.matchup_backtest
MIN_COMMON: Final = 3  # teams two seasons must share before their averages are compared


def _upto(matchups_by_gw: Weeks, t: int) -> dict[GwLabel, Sequence[Matchup]]:
    return {g: rows for g, rows in matchups_by_gw.items() if (gameweek.number(g) or 0) <= t}


def _last(matchups_by_gw: Weeks) -> int:
    return max((gameweek.number(g) or 0 for g in matchups_by_gw), default=0)


def path(matchups_by_gw: Weeks) -> list[Row]:
    """[{gw, weight, central}]: the share of a gap trusted after each week, and the central estimate's share."""
    out = []
    for t in range(2, _last(matchups_by_gw) + 1):
        m = skill.measure(luck_tables.week_scores(_upto(matchups_by_gw, t)))
        if m:
            out.append({"gw": t, "weight": m["weight"], "central": m["central_weight"]})
    return out


def summary(matchups_by_gw: Weeks) -> Row | None:
    """The skill measured on every week loaded, what luck alone would put between the averages, and the path."""
    m = skill.measure(luck_tables.week_scores(matchups_by_gw))
    if m is None:
        return None
    return {**m, "luck_sd": round(m["noise_sd"] / math.sqrt(m["weeks"]), 2), "path": path(matchups_by_gw)}


def _sides(scores: luck_tables.Scores) -> dict[str, Row]:
    managers = next(iter(scores.values()))
    weekly = {m: [w[m] for w in scores.values()] for m in managers}
    return {m: {"average": statistics.fmean(v), "spread": statistics.stdev(v)} for m, v in weekly.items()}


def _outcome(row: Matchup) -> float:
    a, h = row["awayFPts"], row["homeFPts"]
    return 1.0 if a > h else 0.0 if a < h else 0.5


def odds_brier(matchups_by_gw: Weeks) -> dict[str, float]:
    """{variant: Brier score} of the score-history odds for every week from ODDS_FROM, each from the weeks before it."""
    sq: dict[str, list[float]] = {v: [] for v in table_backtest.VARIANTS}
    for gw in range(ODDS_FROM, _last(matchups_by_gw) + 1):
        before = luck_tables.week_scores(_upto(matchups_by_gw, gw - 1))
        keeps, sides = table_backtest.keeps(before), _sides(before)
        for row in matchups_by_gw.get(gameweek.label(gw), ()):
            for v, keep in keeps.items():
                p = next_opponent.history_odds(sides[row["away"]], sides[row["home"]], keep)
                sq[v].append((p - _outcome(row)) ** 2)
    return {v: round(statistics.fmean(e), 4) for v, e in sq.items() if e}


def tested(matchups_by_gw: Weeks) -> Row | None:
    """How each way of setting the share did over a season: None without the fixture cycle or a week to test."""
    table = table_backtest.board(matchups_by_gw)
    if table is None:
        return None
    return {
        "through": table["through"],
        "table": {v["variant"]: v["rmse"] for v in table["variants"]},
        "odds": odds_brier(matchups_by_gw),
    }


def _averages(matchups_by_gw: Weeks) -> dict[str, float]:
    scores = luck_tables.week_scores(matchups_by_gw)
    return {m: statistics.fmean(w[m] for w in scores.values()) for m in next(iter(scores.values()), {})}


def carry_over(averages: Mapping[str, Mapping[str, float]]) -> list[Row]:
    """[{from, to, teams, r}]: the correlation of team averages between each season and the next, for every
    manager in both (a renamed team is the same manager: `averages` are keyed by the current name)."""
    names = list(averages)
    out = []
    for a, b in zip(names, names[1:], strict=False):
        common = sorted(set(averages[a]) & set(averages[b]))
        if len(common) >= MIN_COMMON:
            r = np.corrcoef([averages[a][m] for m in common], [averages[b][m] for m in common])[0, 1]
            out.append({"from": a, "to": b, "teams": len(common), "r": round(float(r), 2)})
    return out


def board(
    season: str, current: Weeks, past: Mapping[str, Weeks], renames: Mapping[str, str] | None = None
) -> Row | None:
    """This season's skill and path, each past season's with its test, and the carry-over between seasons; None
    until this season's skill can be measured."""
    now = summary(current)
    if now is None:
        return None
    seasons = []
    for label, weeks in sorted(past.items()):
        measured = summary(weeks)
        if measured:
            seasons.append({"season": label, **measured, "tested": tested(weeks)})
    name = lambda m: (renames or {}).get(m, m)  # noqa: E731
    averages = {s["season"]: _averages(past[s["season"]]) for s in seasons} | {season: _averages(current)}
    averages = {s: {name(m): v for m, v in avg.items()} for s, avg in averages.items()}
    return {"season": season, "now": now, "seasons": seasons, "carry": carry_over(averages)}
