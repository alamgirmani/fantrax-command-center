"""How much of the gap between managers is skill: this season as its weeks add up, beside the league's past seasons.

For every season it gives the skill measured on all of it, and the path of the share of a gap trusted as skill after
each week (the lower bound the odds and the projection use, and the central estimate). And it shows how far a team's
season average carries over to its next season (same team name). Why the lower bound is trusted: docs/models.md."""

import math
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Final

import numpy as np

from kbp import gameweek
from kbp.analytics import luck_tables, skill
from kbp.records import GwLabel, Matchup, Row

type Weeks = Mapping[GwLabel, Sequence[Matchup]]

MIN_COMMON: Final = 3  # teams two seasons must share before their averages are compared
TELLS: Final = ((0.6, "fairly well"), (0.4, "partly"))  # the correlation from which one season tells the next so well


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


def _tells(r: float) -> str:
    """How well one season's order tells the next, in words, by their correlation."""
    return next((word for least, word in TELLS if r >= least), "barely")


def carry_over(averages: Mapping[str, Mapping[str, float]]) -> list[Row]:
    """[{from, to, teams, r, tells}]: the correlation of team averages between each season and the next, for every
    manager in both (a renamed team is the same manager: `averages` are keyed by the current name)."""
    names = list(averages)
    out = []
    for a, b in pairwise(names):
        common = sorted(set(averages[a]) & set(averages[b]))
        if len(common) >= MIN_COMMON:
            r = np.corrcoef([averages[a][m] for m in common], [averages[b][m] for m in common])[0, 1]
            out.append({"from": a, "to": b, "teams": len(common), "r": round(float(r), 2), "tells": _tells(float(r))})
    return out


def board(
    season: str, current: Weeks, past: Mapping[str, Weeks], renames: Mapping[str, str] | None = None
) -> Row | None:
    """This season's skill and path, each past season's, and the carry-over between seasons; None
    until this season's skill can be measured."""
    now = summary(current)
    if now is None:
        return None
    seasons = []
    for label, weeks in sorted(past.items()):
        measured = summary(weeks)
        if measured:
            seasons.append({"season": label, **measured})

    def name(m: str) -> str:
        return (renames or {}).get(m, m)

    averages = {s["season"]: luck_tables.averages(past[s["season"]]) for s in seasons} | {
        season: luck_tables.averages(current)
    }
    averages = {s: {name(m): v for m, v in avg.items()} for s, avg in averages.items()}
    return {"season": season, "now": now, "seasons": seasons, "carry": carry_over(averages)}
