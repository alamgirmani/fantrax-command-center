"""What if a Premier League club finished its chances better from here on, or conceded from fewer of the shots it faces?

Built on the forecast's own simulated seasons (kbp.analytics.premier.seasons), so a club left as it is comes out exactly
as the forecast has it. Scoring at a rate `k` times as high turns its goals in a game into goals of the new rate: above
1 more are drawn on top, below 1 each goal stands with chance k. The number of shots stays the same, and so does
everything else; the other clubs' tables move only through their games against it.

These are questions, not forecasts. `carries` says how much a club's finishing in the first half of the weeks told
about the second: near zero, it is mostly luck and may well change."""

from collections.abc import Iterator, Mapping, Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp.analytics import premier
from kbp.records import Row

LEVELS: Final = ("own", "average", "best")
ODDS: Final = {"good": 10, "great": 1}  # the place reached, or beaten, in this many seasons in a hundred


def _targets(values: Mapping[str, float], usual: float) -> dict[str, dict[str, float]]:
    """{club: {level: how many times today's rate that is}}, from each club's rate, the best first, and the league's
    usual one."""
    best = next(iter(values.values()))
    return {
        c: {"own": 1.0, "average": usual / v, "best": best / v} if v else dict.fromkeys(LEVELS, 1.0)
        for c, v in values.items()
    }


def rescored(goals: np.ndarray, rate: np.ndarray, k: float, rng: np.random.Generator) -> np.ndarray:
    """Goals drawn at `rate`, turned into goals at `k` times that rate."""
    return goals + rng.poisson(rate * (k - 1)) if k > 1 else rng.binomial(goals, k) if k < 1 else goals


def _told(points: np.ndarray, places: np.ndarray, clubs: int) -> Row:
    """One case in numbers: a season's points and places in, the averages and chances out."""
    share = np.bincount(places, minlength=clubs + 1)[1:] / len(places)
    low, high = premier.narrowest(points, premier.SHARES[0])
    reached = {k: int(np.percentile(places, q, method="inverted_cdf")) for k, q in ODDS.items()}
    return {
        "points": float(points.mean()),
        "low": low,
        "high": high,
        "place": float(places.mean()),
        **reached,
        "champion": float(share[0]),
        "top": float(share[: premier.TOP].sum()),
        "down": float(share[-premier.BOTTOM :].sum()),
        "places": [round(float(v), 4) for v in share],
    }


def _mine(s: premier.Seasons, i: int) -> Iterator[tuple[int, list[np.ndarray]]]:
    """Club `i`'s games to come: the other club, and [goals scored, goals let in, the rate of each]."""
    for g, (h, a) in enumerate(s.sides):
        if i in (h, a):
            home, away = [s.home[:, g], s.home_rate[:, g]], [s.away[:, g], s.away_rate[:, g]]
            (mine, my_rate), (theirs, their_rate) = (home, away) if i == h else (away, home)
            yield (a if i == h else h), [mine, theirs, my_rate, their_rate]


def _case(
    s: premier.Seasons, i: int, scored: float, let_in: float, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    """Club `i`'s final points and places with its goals scored and let in at so many times today's rates."""
    points, merits = s.points[:, i].copy(), s.merits.copy()
    for other, (mine, theirs, my_rate, their_rate) in _mine(s, i):
        new_mine, new_theirs = rescored(mine, my_rate, scored, rng), rescored(theirs, their_rate, let_in, rng)
        was, now = premier.gained(mine, theirs), premier.gained(new_mine, new_theirs)
        swing, won = (new_mine - new_theirs) - (mine - theirs), now[0] - was[0]
        points += won
        merits[:, i] += premier.merit(won, swing, new_mine - mine)
        merits[:, other] += premier.merit(now[1] - was[1], -swing, new_theirs - theirs)
    return points, 1 + (merits > merits[:, i : i + 1]).sum(axis=1)


def _halves(df: pd.DataFrame, games: Sequence[Row], clubs: Sequence[str]) -> float:
    """How well the clubs' finishing in the first half of the weeks tells the second (correlation)."""
    middle = max(g["gw"] for g in games) / 2
    one, two = (
        premier.measures(df, [g for g in games if (g["gw"] <= middle) is first], clubs)["finishing"]
        for first in (True, False)
    )
    return float(np.corrcoef([one[c] for c in clubs], [two[c] for c in clubs])[0, 1])


def _everybody(
    s: premier.Seasons, clubs: Sequence[str], finish: Mapping[str, Mapping[str, float]], rng: np.random.Generator
) -> np.ndarray:
    """Average final points when every club finishes at the league's usual rate from here on."""
    points = s.now.copy()
    for g, (h, a) in enumerate(s.sides):
        hg = rescored(s.home[:, g], s.home_rate[:, g], finish[clubs[h]]["average"], rng)
        ag = rescored(s.away[:, g], s.away_rate[:, g], finish[clubs[a]]["average"], rng)
        for club, won in zip((h, a), premier.gained(hg, ag), strict=True):
            points[club] += won.mean()
    return points


def _first(ranked: Mapping[str, float]) -> Row:
    club, rate = next(iter(ranked.items()))
    return {"name": premier.NAMES.get(club, club), "rate": rate}


def cases(df: pd.DataFrame, games: Sequence[Row], clubs: Sequence[str], s: premier.Seasons) -> Row:
    """Every club at every level of finishing and of stopping, and the table if everybody finished alike."""
    m, rng = premier.measures(df, games, clubs), np.random.default_rng(1)
    goals = sum(m["goals"].values())
    usual = {"finishing": goals / sum(m["shots"].values()), "stopping": goals / sum(m["faced"].values())}
    ranked: dict[str, dict[str, float]] = {
        k: dict(sorted(m[k].items(), key=lambda kv: kv[1], reverse=k == "finishing")) for k in ("finishing", "stopping")
    }
    finish, stop = (_targets(ranked[k], usual[k]) for k in ("finishing", "stopping"))
    out: list[Row] = [
        {
            "club": c,
            "name": premier.NAMES.get(c, c),
            "finishing": m["finishing"][c],
            "stopping": m["stopping"][c],
            "cases": {
                f"{f}-{d}": _told(*_case(s, i, finish[c][f], stop[c][d], rng), len(clubs))
                for f in LEVELS
                for d in LEVELS
            },
        }
        for i, c in enumerate(clubs)
    ]
    alike = _everybody(s, clubs, finish, rng)
    even: list[Row] = [
        {"name": r["name"], "now": r["cases"]["own-own"]["points"], "even": float(v)}
        for r, v in zip(out, alike, strict=True)
    ]
    return {
        "clubs": sorted(out, key=lambda r: r["name"]),
        "usual": usual,
        "carries": _halves(df, games, clubs),
        "best": {k: _first(ranked[k]) for k in ranked},
        "even": sorted(even, key=lambda r: r["now"] - r["even"]),
    }
