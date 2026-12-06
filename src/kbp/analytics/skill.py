"""How much of the gap between managers' weekly scores is skill rather than luck, measured from the season so far.

Every week a manager's score is his true level plus noise. The spread of the managers' season averages is the spread
of their true levels plus what n weeks of noise add to an average (s² / n, with s the week-to-week noise inside a
team, pooled over everyone). So the true spread is what is left after the noise is taken away (the
method-of-moments estimate, never below zero):

  skill²  = var(season averages) - s² / n
  weight  = n·skill² / (n·skill² + s²)       the share of a gap in averages that is skill

`weight` is how far any difference between two managers can be trusted: the odds that compare two sides keep that
share of the gap between them (kbp.analytics.next_opponent, forecasts) and the season projection keeps that share
of each manager's distance from the league (season_projection). With ten managers the estimate is noisy, and a
spread of averages no wider than luck alone would make gives a weight of zero: every game is then even.

Tested on the weeks already played (kbp.analytics.matchup_backtest): on GW5-13, scaling the odds by this weight
took the player odds from a Brier score of 0.286 to 0.257 and the score-history odds from 0.280 to 0.261 (a coin
flip scores 0.250: neither yet beats it, but neither is any longer worse by more than luck explains)."""

import math
import statistics

from kbp.analytics.luck_tables import Scores
from kbp.records import Row


def measure(scores: Scores) -> Row | None:
    """{weeks, noise_sd, between_sd, skill_sd, weight}, or None before two weeks of at least two managers."""
    weeks = list(scores.values())
    managers = sorted(weeks[0]) if weeks else []
    n = len(weeks)
    if n < 2 or len(managers) < 2:
        return None
    averages = {m: statistics.fmean(w[m] for w in weeks) for m in managers}
    noise_var = sum((w[m] - averages[m]) ** 2 for w in weeks for m in managers) / (len(managers) * (n - 1))
    between_var = statistics.variance(averages.values())
    skill_var = max(between_var - noise_var / n, 0.0)
    weight = n * skill_var / (n * skill_var + noise_var) if noise_var else 1.0
    return {
        "weeks": n,
        "noise_sd": round(math.sqrt(noise_var), 2),
        "between_sd": round(math.sqrt(between_var), 2),
        "skill_sd": round(math.sqrt(skill_var), 2),
        "weight": round(weight, 4),
    }


def weight(scores: Scores) -> float:
    """The share of a gap between two managers that is skill; 0.0 until it can be measured."""
    m = measure(scores)
    return float(m["weight"]) if m else 0.0
