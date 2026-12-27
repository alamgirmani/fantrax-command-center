"""Runs on the code of v0.6.0: the models it tries were replaced after that (docs/adr/0021).

Which window of past weeks the Next Opponent projections should read, tested on the weeks already played.

  1. Chance of playing next week: appearances in the last k weeks (k = 1..6), the whole season's share of weeks
     played, and the last three weeks with the season share. For each origin t the table "feature -> share who
     played week t+1" is fitted on origins before t only and scored on t (Brier and log loss).
  2. League scoring level the projected XIs are set to: the last six weeks, the last three, or the whole season,
     dividing the shortfall by eleven (as it was) or by the XIs' summed chances of playing. Scored as the miss of each
     team's projected XI on its real score the next week, each week forecast from the season as it stood before
     (kbp.analytics.matchup_backtest.as_of, the squads Fantrax locked for the week).

Run from anywhere: python docs/research/scripts/windows.py
"""

import statistics
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from kbp import gameweek  # noqa: E402
from kbp.analytics import form_model, luck_tables, matchup_sim, next_opponent, wire_board  # noqa: E402
from kbp.analytics import matchup_backtest as mb  # noqa: E402
from kbp.analytics.form_data import weekly_rows  # noqa: E402
from kbp.analytics.season import Season  # noqa: E402
from kbp.ingest import loaders  # noqa: E402

SEASON = Season()
DF = form_model.prepared(weekly_rows(SEASON.state))
LAST = int(DF.gw.max())


def _feature(t: int, key: str) -> pd.DataFrame:
    d = DF[DF.gw <= t].sort_values("gw").groupby("pid").played
    if key == "season":
        v = (d.mean() * 10).round() / 10
    elif key == "last3+season":
        v = d.apply(lambda x: x.tail(3).sum()).astype(str) + "|" + ((d.mean() * 4).round() / 4).astype(str)
    else:
        v = d.apply(lambda x, k=int(key): x.tail(k).sum())
    return pd.DataFrame({"f": v, "n": d.size()})


def _rows(t: int, key: str) -> pd.DataFrame:
    a = _feature(t, key)
    nxt = DF[DF.gw == t + 1].set_index("pid").played
    a = a[a.index.isin(nxt.index) & (a.n >= 3)].copy()
    a["y"] = nxt.reindex(a.index)
    return a


def play_windows() -> None:
    print("chance of playing next week (lower is better)")
    for key in ["1", "2", "3", "4", "5", "6", "season", "last3+season"]:
        sq, ll = [], []
        for t in range(4, LAST):
            train = pd.concat([_rows(o, key) for o in range(3, t)])
            table = train.groupby("f").y.mean()
            test = _rows(t, key)
            p = test.f.map(table).fillna(train.y.mean()).clip(0.01, 0.99)
            sq += list((p - test.y) ** 2)
            ll += list(-(test.y * np.log(p) + (1 - test.y) * np.log(1 - p)))
        print(f"  {key:>13}  brier {statistics.fmean(sq):.4f}  log loss {statistics.fmean(ll):.4f}  n {len(sq)}")


def level_windows() -> None:
    rosters = loaders.load_final_rosters()
    all_scores = luck_tables.week_scores(SEASON.state["matchups"])
    miss: dict[str, list[float]] = {}
    for gw in range(5, LAST + 1):
        before = mb.as_of(SEASON.state, gw - 1)
        wire = wire_board.compute(before, form_model.current_expectations(before), rosters[gw])
        scores = luck_tables.week_scores(before["matchups"])
        _squads, players, _unprojected, offset = next_opponent.projected_squads(before, wire, scores, SEASON.league)
        xis = {m: [p[i] for i in matchup_sim.best_xi_indices(p) or ()] for m, p in players.items()}
        raw = {m: sum((r["mean"] - offset) * r["p_play"] for r in xi) for m, xi in xis.items()}
        plays = {m: sum(r["p_play"] for r in xi) for m, xi in xis.items()}
        weeks = list(scores.values())
        targets = {
            "last 6": statistics.fmean(v for w in weeks[-6:] for v in w.values()),
            "last 3": statistics.fmean(v for w in weeks[-3:] for v in w.values()),
            "season": statistics.fmean(v for w in weeks for v in w.values()),
        }
        actual = all_scores[gameweek.label(gw)]
        short = statistics.fmean(raw.values())
        for m in raw:
            miss.setdefault("no adjustment", []).append(raw[m] - actual[m])
            for name, target in targets.items():
                for divisor, by in (("/ 11", 11.0), ("/ chances", statistics.fmean(plays.values()))):
                    level = raw[m] + (target - short) / by * plays[m]
                    miss.setdefault(f"{name} {divisor}", []).append(level - actual[m])
    print("league level: each team's projected XI against its next real score")
    for name, e in miss.items():
        print(f"  {name:>18}  bias {statistics.fmean(e):+.2f}  rmse {statistics.fmean(x * x for x in e) ** 0.5:.2f}")


if __name__ == "__main__":
    play_windows()
    level_windows()
