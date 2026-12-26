"""How much of the gap between managers is skill in the league's past seasons, and which estimate of it to trust.

Reads Fantrax's weekly matchup scores for 2024-25 and 2025-26 (data/raw/<season>/api/matchups_gw<n>.json, pulled
from the public getMatchupScores endpoint with each season's league id) and prints:

  1. the skill spread measured on each whole season and on each half (kbp.analytics.skill);
  2. how well each team's season average carries over to the next season (by team name);
  3. each way of setting the share of a gap trusted as skill, from the season as it stood before each week:
     - next week's odds from the score history (kbp.analytics.next_opponent.history_odds), Brier score over GW5-13
       and GW5-38 (a coin flip scores 0.250);
     - the final table projected from each week GW6-12 and GW6-37 (kbp.analytics.season_projection), root mean
       square miss on each manager's final league points in every table.

Run from anywhere: python docs/research/scripts/past_seasons.py
"""

import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from kbp import gameweek  # noqa: E402
from kbp.analytics import luck_tables, next_opponent, season_projection, skill, table_backtest  # noqa: E402
from kbp.analytics.season import Season  # noqa: E402
from kbp.domain import schedule  # noqa: E402

SEASONS = ("2024-25", "2025-26")
WEEKS = 38
ESTIMATES = {
    "lower bound (used)": lambda m: m["weight"],
    "central": lambda m: m["central_weight"],
    "everyone even": lambda m: 0.0,
    "averages as they stand": lambda m: 1.0,
}


def load(season: str) -> dict:
    """{GWn: [matchup rows]} in the shape kbp.analytics.luck_tables reads."""
    out = {}
    for p in range(1, WEEKS + 1):
        raw = json.loads((ROOT / f"data/raw/{season}/api/matchups_gw{p}.json").read_text(encoding="utf-8"))
        rows = []
        for m in raw["matchups"]:
            a, h = m["away"], m["home"]
            ra = "W" if a["score"] > h["score"] else "L" if a["score"] < h["score"] else "T"
            rows.append(
                {
                    "gw": f"GW{p}",
                    "away": a["teamName"],
                    "home": h["teamName"],
                    "awayFPts": a["score"],
                    "homeFPts": h["score"],
                    "awayResult": ra,
                    "homeResult": {"W": "L", "L": "W", "T": "T"}[ra],
                }
            )
        out[f"GW{p}"] = rows
    return out


def upto(matchups: dict, t: int) -> dict:
    return {g: r for g, r in matchups.items() if (gameweek.number(g) or 0) <= t}


def averages(scores: dict) -> dict:
    return {m: statistics.fmean(w[m] for w in scores.values()) for m in next(iter(scores.values()))}


def odds_brier(matchups: dict, keep: dict, weeks: range) -> float:
    sq = []
    for gw in weeks:
        hist = luck_tables.week_scores(upto(matchups, gw - 1))
        side = {
            m: {"average": statistics.fmean(v), "spread": statistics.stdev(v)}
            for m in next(iter(hist.values()))
            for v in [[w[m] for w in hist.values()]]
        }
        for r in matchups[f"GW{gw}"]:
            p = next_opponent.history_odds(side[r["away"]], side[r["home"]], keep[gw - 1])
            won = 1.0 if r["awayFPts"] > r["homeFPts"] else 0.0 if r["awayFPts"] < r["homeFPts"] else 0.5
            sq.append((p - won) ** 2)
    return statistics.fmean(sq)


def table_rmse(matchups: dict, keep: dict, origins: range, cycle: schedule.Cycle) -> float:
    misses = []
    for o in origins:
        scores = luck_tables.week_scores(upto(matchups, o))
        managers = sorted(next(iter(scores.values())))
        matrix = np.array([[scores[gw][m] for gw in scores] for m in managers], float)
        noise = (matrix - matrix.mean(axis=1, keepdims=True)).ravel()
        level = season_projection.shrink(matrix, keep[o])
        rest, _ = season_projection.simulate_rest(level, noise, range(o + 1, WEEKS + 1), cycle, managers)
        actual = table_backtest.gained(matchups, [gameweek.label(w) for w in range(o + 1, WEEKS + 1)])
        misses += [
            float(rest[t][:, i].mean()) - actual[t][m] for t in luck_tables.TABLES for i, m in enumerate(managers)
        ]
    return math.sqrt(statistics.fmean(x * x for x in misses))


def main() -> None:
    seasons = {s: load(s) for s in SEASONS}
    print("1. skill measured on each season")
    for s, matchups in seasons.items():
        scores = luck_tables.week_scores(matchups)
        for part, weeks in (("whole", range(1, 39)), ("GW1-19", range(1, 20)), ("GW20-38", range(20, 39))):
            m = skill.measure({f"GW{w}": scores[f"GW{w}"] for w in weeks})
            print(
                f"  {s} {part:>7}: skill {m['skill_sd']:5.2f} (at least {m['skill_low']:5.2f}) a week, "
                f"noise {m['noise_sd']:5.2f}, share trusted {m['weight']:.2f} (central {m['central_weight']:.2f})"
            )

    print("2. season averages carried over to the next season (same team name)")
    avg = {s: averages(luck_tables.week_scores(m)) for s, m in seasons.items()}
    avg["2026-27 so far"] = averages(luck_tables.week_scores(Season().state["matchups"]))
    names = list(avg)
    for a, b in zip(names, names[1:], strict=False):
        common = sorted(set(avg[a]) & set(avg[b]))
        r = np.corrcoef([avg[a][m] for m in common], [avg[b][m] for m in common])[0, 1]
        print(f"  {a} -> {b}: {len(common)} teams, correlation {r:.2f}")

    print("3. estimates scored (lower is better)")
    for s, matchups in seasons.items():
        cycle = schedule.fixture_cycle(matchups)
        assert cycle is not None
        measured = {t: skill.measure(luck_tables.week_scores(upto(matchups, t))) for t in range(4, WEEKS)}
        for name, pick in ESTIMATES.items():
            keep = {t: pick(m) for t, m in measured.items()}
            print(
                f"  {s} {name:>22}: odds {odds_brier(matchups, keep, range(5, 14)):.4f} (GW5-13) "
                f"{odds_brier(matchups, keep, range(5, WEEKS + 1)):.4f} (GW5-38)  final table "
                f"{table_rmse(matchups, keep, range(6, 13), cycle):5.2f} (from GW6-12) "
                f"{table_rmse(matchups, keep, range(6, WEEKS), cycle):5.2f} (from GW6-37)",
                flush=True,
            )


if __name__ == "__main__":
    main()
