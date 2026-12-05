"""Backtest for the next-season projection (kbp.analytics.projection).

Points per game and availability are each a pooled rate across seasons, weighted by recency and shrunk toward the
position mean. Two held-out tests pick the weights:
  A. 2024-25 and 2025-26 predict this season's GW1-GW(n) rates
  B. the two past seasons plus GW1-GW(half) predict GW(half+1)-GW(n)
Run from anywhere: python docs/research/scripts/projection.py
"""

import csv
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def past(code):
    out = {}
    for kind in ("outfield", "gk"):
        with open(ROOT / f"data/reference/stats_2627/{kind}_{code}.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                pid = r["ID"].strip("*")
                out[pid] = {"pts": num(r["FPts"]), "gp": num(r["GP"]), "pos": r["Position"].split(",")[0]}
    return out


STATE = json.loads((ROOT / "data/state/live-season-state.json").read_text(encoding="utf-8"))
WEEKS = STATE["player_weeks"]


def current(upto, since=0):
    """{pid: pts, gp, pos} between the end of week `since` and the end of week `upto` (1-based)."""
    now = WEEKS[upto - 1]["stats"]
    before = WEEKS[since - 1]["stats"] if since else {}
    out = {}
    for pid, st in now.items():
        b = before.get(pid) or {}
        gp = num(st.get("GP")) - num(b.get("GP"))
        out[pid] = {"pts": num(st.get("FPts")) - num(b.get("FPts")), "gp": gp, "pos": (st.get("pos") or "M")[0]}
    return out


S1, S2 = past("2425"), past("2526")
N = len(WEEKS)
HALF = N // 2


def pos_means(seasons):
    tot = {}
    for s in seasons:
        for v in s.values():
            t = tot.setdefault(v["pos"], [0.0, 0.0])
            t[0] += v["pts"]
            t[1] += v["gp"]
    return {p: a / b for p, (a, b) in tot.items() if b}


def rate(pid, sources, k, means, pos):
    """Pooled points per game: sources are (season dict, weight)."""
    num_, den = k * means.get(pos, 0.0), k
    for s, w in sources:
        v = s.get(pid)
        if v:
            num_ += w * v["pts"]
            den += w * v["gp"]
    return num_ / den if den else None


DECAYS = (0.1, 0.2, 0.25, 0.33, 0.5, 0.75, 1.0)
SHRINKS = (0, 2, 4, 8, 12, 16, 24, 32, 48)


def pos_avail(seasons):
    tot = {}
    for s in seasons:
        for v in s.values():
            t = tot.setdefault(v["pos"], [0.0, 0])
            t[0] += min(v["gp"] / 38, 1)
            t[1] += 1
    return {p: a / b for p, (a, b) in tot.items() if b}


def score(target, sources, k, min_gp=3):
    means = pos_means([s for s, _ in sources])
    err = wsum = 0.0
    for pid, t in target.items():
        if t["gp"] < min_gp:
            continue
        r = rate(pid, sources, k, means, t["pos"])
        if r is None:
            continue
        err += t["gp"] * (r - t["pts"] / t["gp"]) ** 2
        wsum += t["gp"]
    return (err / wsum) ** 0.5 if wsum else float("nan")


def best(label, grid, fn):
    results = sorted((fn(*g), g) for g in grid)
    print(f"{label}: best {results[0][1]} rmse {results[0][0]:.3f}")
    return results


if __name__ == "__main__":
    a = current(N)
    b_train, b_test = current(HALF), current(N, HALF)
    print(f"weeks loaded: {N}; test B splits at GW{HALF}")
    print("baselines, rmse of points per game (weighted by games played):")
    print(f"  A last season only      {score(a, [(S2, 1)], 0):.3f}")
    print(f"  A both seasons equal    {score(a, [(S1, 1), (S2, 1)], 0):.3f}")
    print(f"  B current half only     {score(b_test, [(b_train, 1)], 0):.3f}")
    print(f"  B last season only      {score(b_test, [(S2, 1)], 0):.3f}")
    w1s, ks, wcs = (0, 0.25, 0.5, 0.75, 1.0), (0, 1, 2, 4, 8, 16), (0.5, 1, 1.5, 2, 3, 4)
    best(
        "A  weight(2024-25), shrink k", list(itertools.product(w1s, ks)), lambda w1, k: score(a, [(S1, w1), (S2, 1)], k)
    )
    rb = best(
        "B  weight(2024-25), weight(current), shrink k",
        list(itertools.product(w1s, wcs, ks)),
        lambda w1, wc, k: score(b_test, [(S1, w1), (S2, 1), (b_train, wc)], k),
    )
    for e, g in rb[:5]:
        print(f"     {g}  {e:.3f}")

    # one rule for both tests: each season back is worth `d` of the one after it; shrink k games to the position mean
    base_a, base_b = score(a, [(S2, 1)], 0), score(b_test, [(S2, 1)], 0)

    def joint(d, k):
        ea = score(a, [(S1, d), (S2, 1)], k) / base_a
        eb = score(b_test, [(S1, d * d), (S2, d), (b_train, 1)], k) / base_b
        return (ea + eb) / 2

    rj = best("joint  decay d, shrink k (relative rmse)", list(itertools.product(DECAYS, SHRINKS)), joint)
    d, k = rj[0][1]
    print(
        f"  at d={d}, k={k}: A {score(a, [(S1, d), (S2, 1)], k):.3f}, B {score(b_test, [(S1, d * d), (S2, d), (b_train, 1)], k):.3f}"
    )

    # availability: share of gameweeks played, pooled the same way
    def avail_err(target, weeks, sources, j):
        prior = pos_avail([s for s, _, _ in sources])
        err = n = 0.0
        for pid, t in target.items():
            if not any(pid in s for s, _, _ in sources):
                continue
            num_, den = j * prior.get(t["pos"], 0.5), j
            for s, w, length in sources:
                v = s.get(pid)
                if v:
                    num_ += w * v["gp"]
                    den += w * length
            err += (num_ / den - t["gp"] / weeks) ** 2
            n += 1
        return (err / n) ** 0.5

    def joint_avail(d, j):
        ea = avail_err(a, N, [(S1, d, 38), (S2, 1, 38)], j) / avail_err(a, N, [(S2, 1, 38)], 0)
        eb = avail_err(b_test, N - HALF, [(S1, d * d, 38), (S2, d, 38), (b_train, 1, HALF)], j) / avail_err(
            b_test, N - HALF, [(S2, 1, 38)], 0
        )
        return (ea + eb) / 2

    best("availability  decay d, shrink j (relative rmse)", list(itertools.product(DECAYS, SHRINKS)), joint_avail)
