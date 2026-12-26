"""How much of the gap between managers' weekly scores is skill rather than luck, measured from the season so far.

Every week a manager's score is his true level plus noise. The spread of the managers' season averages is the spread
of their true levels plus what n weeks of noise add to an average (s² / n, with s the week-to-week noise inside a
team, pooled over everyone). So the true spread is what is left after the noise is taken away (the
method-of-moments estimate, never below zero):

  skill²  = var(season averages) - s² / n

With ten managers that estimate swings widely from week to week, and trusting it in full overrates whatever gaps the
first weeks happen to show. So the gaps are trusted only as far as the skill spread can be vouched for: its 90% lower
bound, from the spread of averages being var(averages) ≈ (skill² + s²/n) · χ²(k-1)/(k-1) for k managers,

  skill_low² = var(season averages) / (χ²₀.₉(k-1) / (k-1)) - s² / n      (never below zero)
  weight     = n·skill_low² / (n·skill_low² + s²)    the share of a gap in averages that is trusted as skill

`weight` is how far any difference between two managers can be trusted: the odds that compare two sides keep that
share of the gap between them (kbp.analytics.next_opponent, forecasts) and the season projection keeps that share
of each manager's distance from the league (season_projection). A spread of averages not clearly wider than luck alone
would make gives a weight of zero: every game is then even.

Why the lower bound (docs/research/scripts/past_seasons.py, on 2024-25 and 2025-26, both of which showed real skill
of about 8 points a week): projecting the final table from every week GW6-37, it missed each manager's final points
by 11.6 and 14.1 (root mean square) against 12.4 and 14.8 for the central estimate and 13.3 and 15.1 for everyone
even, and it was the best of the estimates tried from the early weeks too. On next week's odds it tied the central
estimate (Brier 0.241-0.242 over GW5-38 in both seasons).

This season, tested on the weeks already played (kbp.analytics.matchup_backtest, GW5-13): scaling the odds by the
central weight took the player odds from a Brier score of 0.286 to 0.257 and the score-history odds from 0.280 to
0.261, and the lower bound to 0.254 and 0.256 (a coin flip scores 0.250)."""

import math
import statistics
from typing import Final

import numpy as np
from scipy import stats

from kbp.analytics.luck_tables import Scores
from kbp.records import Row

CONFIDENCE: Final = 0.9  # how sure the skill spread trusted must be: its lower bound at this level
_Z: Final = statistics.NormalDist().inv_cdf(CONFIDENCE)


def chi2_quantile(df: int) -> float:
    """The CONFIDENCE quantile of a chi-square with `df` degrees of freedom (Wilson-Hilferty: 14.66 for df 9 against
    the exact 14.68)."""
    c = 2 / (9 * df)
    return df * (1 - c + _Z * math.sqrt(c)) ** 3


def _share(n: int, skill_var: float, noise_var: float) -> float:
    return n * skill_var / (n * skill_var + noise_var) if noise_var else 1.0


def measure(scores: Scores) -> Row | None:
    """{weeks, noise_sd, between_sd, skill_sd, skill_low, central_weight, weight}, or None before two weeks of at
    least two managers. `skill_sd` is the central estimate, `skill_low` its lower bound and `weight` the share kept."""
    weeks = list(scores.values())
    managers = sorted(weeks[0]) if weeks else []
    n = len(weeks)
    if n < 2 or len(managers) < 2:
        return None
    averages = {m: statistics.fmean(w[m] for w in weeks) for m in managers}
    noise_var = sum((w[m] - averages[m]) ** 2 for w in weeks for m in managers) / (len(managers) * (n - 1))
    between_var = statistics.variance(averages.values())
    skill_var = max(between_var - noise_var / n, 0.0)
    df = len(managers) - 1
    low_var = max(between_var * df / chi2_quantile(df) - noise_var / n, 0.0)
    return {
        "weeks": n,
        "noise_sd": round(math.sqrt(noise_var), 2),
        "between_sd": round(math.sqrt(between_var), 2),
        "skill_sd": round(math.sqrt(skill_var), 2),
        "skill_low": round(math.sqrt(low_var), 2),
        "central_weight": round(_share(n, skill_var, noise_var), 4),
        "weight": round(_share(n, low_var, noise_var), 4),
    }


def gap_chance(scores: Scores) -> float:
    """The chance that luck alone makes gaps between the managers' averages as wide as these: an analysis of variance
    by manager and by week, so a week that was high or low for everybody does not count as anybody's noise."""
    points = np.array([[week[m] for m in sorted(week)] for week in scores.values()], float)
    n, k = points.shape
    average = points.mean(axis=0) - points.mean()
    left = points - points.mean(axis=1, keepdims=True) - average
    between, noise = n * (average**2).sum() / (k - 1), (left**2).sum() / ((k - 1) * (n - 1))
    return float(stats.f.sf(between / noise, k - 1, (k - 1) * (n - 1)))


def weight(scores: Scores) -> float:
    """The share of a gap between two managers that is skill; 0.0 until it can be measured."""
    m = measure(scores)
    return float(m["weight"]) if m else 0.0
