"""Would last season's averages make a better starting point for this season's odds and projection?

Each manager's expected weekly level is today the league's plus the share w of his distance from it that the scores
can vouch for (kbp.analytics.skill). With last season as a prior it becomes

    level = L + w * d + (1 - w) * c * p

with d his distance from the league this season, p last season's (a renamed team is the same manager; a new manager
has p = 0) and c how much of last season's distance is carried over (c = 0 is today's model). For each c this scores:

  - next week's odds from the score history, Brier score over GW5 onward (a coin flip scores 0.250);
  - the final table projected from every week GW6 onward (kbp.analytics.season_projection), root mean square miss on
    each manager's final league points in the real and both ghost tables.

Result (2026-12-06, 500 simulations): the slope of a season's averages on the last one's is 0.31 (2024-25 to
2025-26, 9 managers) and 0.40 (2025-26 to 2026-27 so far, 10 managers). Every c > 0 made 2025-26 worse on both
measures (odds 0.2417 at c = 0 to 0.2428 at 0.3 and 0.2510 at 1; table 14.07 to 14.31 and 16.05). On 2026-27 so far
it trimmed the table miss (5.45 to 5.21 at 0.3) but made the odds worse (0.2559 to 0.2615). Not adopted.

Usage: python docs/research/scripts/last_season_prior.py [simulations]
"""

import math
import statistics
import sys
from statistics import NormalDist

import numpy as np

from kbp import gameweek
from kbp.analytics import luck_tables, skill, table_backtest
from kbp.analytics import season_projection as sp
from kbp.analytics.season import Season
from kbp.domain import schedule
from kbp.ingest import loaders
from kbp.league import load_league

CARRY = (0.0, 0.2, 0.3, 0.4, 0.5, 0.7, 1.0)
NORMAL = NormalDist()


def distances(weeks):
    scores = luck_tables.week_scores(weeks)
    managers = sorted(next(iter(scores.values())))
    avg = {m: statistics.fmean(w[m] for w in scores.values()) for m in managers}
    league = statistics.fmean(avg.values())
    return {m: a - league for m, a in avg.items()}


def slope(prev, cur):
    common = [m for m in cur if m in prev]
    x, y = np.array([prev[m] for m in common]), np.array([cur[m] for m in common])
    return float((x * y).sum() / (x * x).sum()), len(common)


def upto(weeks, t):
    return {g: r for g, r in weeks.items() if (gameweek.number(g) or 0) <= t}


def levels(weeks, t, prior, c):
    scores = luck_tables.week_scores(upto(weeks, t))
    managers = sorted(next(iter(scores.values())))
    x = np.array([[w[m] for w in scores.values()] for m in managers])
    league, w = x.mean(), skill.weight(scores)
    p = np.array([prior.get(m, 0.0) for m in managers])
    return managers, x, league + w * (x.mean(1) - league) + (1 - w) * c * p


def brier(weeks, prior, c, last):
    sq = []
    for g in range(5, last + 1):
        managers, x, level = levels(weeks, g - 1, prior, c)
        i, sd = {m: k for k, m in enumerate(managers)}, x.std(1, ddof=1)
        for r in weeks[f"GW{g}"]:
            a, h = i[r["away"]], i[r["home"]]
            p = NORMAL.cdf((level[a] - level[h]) / math.hypot(sd[a], sd[h]))
            outcome = 1.0 if r["awayFPts"] > r["homeFPts"] else 0.0 if r["awayFPts"] < r["homeFPts"] else 0.5
            sq.append((p - outcome) ** 2)
    return statistics.fmean(sq)


def table_miss(weeks, prior, c, last):
    cycle, errors = schedule.fixture_cycle(weeks), []
    for origin in range(6, last):
        managers, x, level = levels(weeks, origin, prior, c)
        noise = (x - x.mean(1, keepdims=True)).ravel()
        actual = table_backtest.gained(weeks, [gameweek.label(w) for w in range(origin + 1, last + 1)])
        rest, _ = sp.simulate_rest(level, noise, range(origin + 1, last + 1), cycle, managers)
        errors += [
            float(rest[t][:, k].mean()) - actual[t][m] for t in luck_tables.TABLES for k, m in enumerate(managers)
        ]
    return math.sqrt(statistics.fmean(e * e for e in errors))


def main():
    sp.SIMS = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    renames = load_league().renames
    seasons = {**loaders.load_past_matchups(), "2026-27": Season().state["matchups"]}
    names = sorted(seasons)
    d = {s: {renames.get(m, m): v for m, v in distances(seasons[s]).items()} for s in names}
    seasons = {
        s: {
            g: [
                {**r, "away": renames.get(r["away"], r["away"]), "home": renames.get(r["home"], r["home"])}
                for r in rows
            ]
            for g, rows in w.items()
        }
        for s, w in seasons.items()
    }
    for a, b in zip(names, names[1:], strict=False):
        c, n = slope(d[a], d[b])
        print(f"slope {a} -> {b}: {c:.2f} over {n} managers")
    for season, prev in zip(names[1:], names, strict=False):
        last = max(gameweek.number(g) or 0 for g in seasons[season])
        print(f"== {season}, prior from {prev}")
        for c in CARRY:
            b, t = brier(seasons[season], d[prev], c, last), table_miss(seasons[season], d[prev], c, last)
            print(f"  c = {c:.1f}  odds Brier {b:.4f}  final-table miss {t:6.2f}", flush=True)


if __name__ == "__main__":
    main()
