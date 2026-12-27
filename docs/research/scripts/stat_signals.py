"""Runs on the code of v0.6.0: the models it tries were replaced after that (docs/adr/0021).

Which stat categories carry a player's future?

1. Stability: the rank correlation of each category a game with itself the next season (2024-25 to 2025-26,
   2025-26 to 2026-27 so far) and from GW1-7 to GW8-14 of this season.
2. Beyond points: each category's partial correlation with the next season's (or half's) points a game, controlling
   for points a game and position.
3. Out of sample: a ridge fit on every category, fitted on 2024-25 to 2025-26, tested on the other two pairs.
4. Flags: the fifth the category fit rates most above the points-only fit, against the fifth most below.
5-6. Conversion: creators without assists, and shooters by goals per shot on target.

Result (2026-12-07, through GW14): volume repeats and conversion does not. Clearances (0.82-0.86), aerials
(0.69-0.85), key passes (0.54-0.74), crosses, interceptions and dispossessions hold their rank far better than points
(0.49-0.57); goals (0.28-0.60), assists (0.11-0.38) and clean sheets (0.16-0.41) do not. Key passes add to the next
season's points beyond points in two of three tests (+0.21, +0.15). Within this season the category fit beats
points (RMSE 3.33 against 3.42; flagged at GW7, the top fifth changed +0.89 a game over GW8-14 and the bottom fifth
-1.67, p = 0.002); across a summer it adds nothing (RMSE 2.75 both; p = 0.61). Hot finishers fell 2.5, 0.7 and 2.5
points a game in the three pairs, cold finishers changed -0.9, +0.1 and +1.4. The Wire & Spend form card is built on this
(kbp.analytics.stat_signals).

Usage: python docs/research/scripts/stat_signals.py
"""

import csv

import numpy as np
from scipy import stats

from kbp.analytics.season import Season
from kbp.paths import REFERENCE

CATS = ["G", "KP", "AT", "SOT", "TkW", "TLM", "DIS", "YC", "ACNC", "Int", "CLR", "CoS", "AER", "BCM", "GAD", "CS"]


def read(code):
    out = {}
    with open(REFERENCE / "stats_2627" / f"outfield_{code}.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[r["ID"].strip("*")] = {
                "pos": (r["Position"] or "M")[:1],
                "gp": float(r["GP"] or 0),
                "pts": float(r["FPts"] or 0),
                **{k: float(r.get(k) or 0) for k in CATS},
            }
    return out


S = {"2425": read("2425"), "2526": read("2526")}
s = Season()
pw = s.state["player_weeks"]


def snap(i):
    return {
        pid: {
            "pos": st["pos"],
            "gp": float(st["GP"]),
            "pts": float(st["FPts"]),
            **{k: float(st["raw"].get(k) or 0) for k in CATS},
        }
        for pid, st in pw[i]["stats"].items()
        if st["pos"] != "G"
    }


S["2627"] = snap(len(pw) - 1)
half = 7
A, B = snap(half - 1), S["2627"]
S["h1"] = A
S["h2"] = {pid: {k: (B[pid][k] - A[pid][k]) if k != "pos" else B[pid]["pos"] for k in B[pid]} for pid in B if pid in A}


def rates(p):
    return {k: p[k] / p["gp"] for k in CATS + ["pts"]}


def pairs(a, b, ga, gb):
    out = []
    for pid, q in S[b].items():
        p = S[a].get(pid)
        if p and p["gp"] >= ga and q["gp"] >= gb:
            out.append((pid, p["pos"], rates(p), rates(q)))
    return out


print("== 1. Stability: rank correlation of each category per game with itself the next season / half")
sets = {
    "24-25 -> 25-26": pairs("2425", "2526", 15, 15),
    "25-26 -> 26-27": pairs("2526", "2627", 15, 7),
    "GW1-7 -> GW8-14": pairs("h1", "h2", 4, 4),
}
print(f"{'cat':6s}" + "".join(f"{k:>18s}" for k in sets))
for c in ["pts"] + CATS:
    print(
        f"{c:6s}"
        + "".join(f"{stats.spearmanr([x[2][c] for x in v], [x[3][c] for x in v])[0]:18.2f}" for v in sets.values())
    )
print("   n  " + "".join(f"{len(v):18d}" for v in sets.values()))

print(
    "\n== 2. What adds to next season's points beyond last season's points (partial correlation with next pts/g, controlling last pts/g and position)"
)


def partial(v, c):
    y = np.array([x[3]["pts"] for x in v])
    base = np.array([x[2]["pts"] for x in v])
    pos = np.array([[x[1] == "D", x[1] == "F"] for x in v], float)
    Z = np.column_stack([np.ones(len(v)), base, pos])
    ry = y - Z @ np.linalg.lstsq(Z, y, rcond=None)[0]
    xc = np.array([x[2][c] for x in v])
    rx = xc - Z @ np.linalg.lstsq(Z, xc, rcond=None)[0]
    return stats.pearsonr(rx, ry)


print(f"{'cat':6s}" + "".join(f"{k:>18s}" for k in sets))
for c in CATS:
    cells = []
    for v in sets.values():
        r, pv = partial(v, c)
        cells.append(f"{r:+.2f}{'*' if pv < 0.05 else ' '}{'*' if pv < 0.01 else ' '}")
    print(f"{c:6s}" + "".join(f"{x:>18s}" for x in cells))

print(
    "\n== 3. Out of sample: next pts/g from last pts/g + position, then + the categories (ridge on standardised rates)"
)


def X(v, cats):
    base = [[1, x[2]["pts"], x[1] == "D", x[1] == "F"] for x in v]
    return np.array([b + [x[2][c] for c in cats] for b, x in zip(base, v, strict=True)], float)


def ridge(Xtr, ytr, lam):
    mu, sd = Xtr[:, 1:].mean(0), Xtr[:, 1:].std(0) + 1e-9
    Z = np.column_stack([np.ones(len(Xtr)), (Xtr[:, 1:] - mu) / sd])
    pen = np.eye(Z.shape[1])
    pen[0, 0] = 0
    b = np.linalg.solve(Z.T @ Z + lam * pen, Z.T @ ytr)
    return lambda Xt: np.column_stack([np.ones(len(Xt)), (Xt[:, 1:] - mu) / sd]) @ b, b, mu, sd


for name, tr, te in (
    ("season: fit 24-25->25-26, test 25-26->26-27", sets["24-25 -> 25-26"], sets["25-26 -> 26-27"]),
    ("in-season: fit 24-25->25-26, test GW1-7->GW8-14", sets["24-25 -> 25-26"], sets["GW1-7 -> GW8-14"]),
):
    ytr = np.array([x[3]["pts"] for x in tr])
    yte = np.array([x[3]["pts"] for x in te])
    print(name)
    for label, cats, lam in (
        ("points only", [], 0.0),
        ("+ all categories", CATS, 10.0),
        ("+ all categories (strong ridge)", CATS, 60.0),
    ):
        f, b, mu, sd = ridge(X(tr, cats), ytr, lam)
        pred = f(X(te, cats))
        print(f"   {label:32s} RMSE {np.sqrt(np.mean((pred - yte) ** 2)):.3f}   r {stats.pearsonr(pred, yte)[0]:.3f}")
    f, b, mu, sd = ridge(X(tr, CATS), ytr, 10.0)
    names = ["pts", "D", "F"] + CATS
    top = sorted(zip(names, b[1:], strict=True), key=lambda kv: -abs(kv[1]))[:10]
    print("   biggest standardised weights:", ", ".join(f"{k} {v:+.2f}" for k, v in top))

print(
    "\n== 4. Does the category model flag risers? Model fitted on 24-25 -> 25-26; 'flag' = model expects most above the points-only expectation"
)
f_pts, *_ = ridge(X(sets["24-25 -> 25-26"], []), np.array([x[3]["pts"] for x in sets["24-25 -> 25-26"]]), 0.0)
f_cat, *_ = ridge(X(sets["24-25 -> 25-26"], CATS), np.array([x[3]["pts"] for x in sets["24-25 -> 25-26"]]), 10.0)
for name in ("25-26 -> 26-27", "GW1-7 -> GW8-14"):
    v = sets[name]
    gap = f_cat(X(v, CATS)) - f_pts(X(v, []))
    change = np.array([x[3]["pts"] - x[2]["pts"] for x in v])
    q = np.quantile(gap, [0.2, 0.8])
    up, mid, down = gap >= q[1], (gap > q[0]) & (gap < q[1]), gap <= q[0]
    print(
        f"  {name}: change in pts/g  flagged up (top fifth) {change[up].mean():+.2f}  middle {change[mid].mean():+.2f}  flagged down {change[down].mean():+.2f}"
        f"   (Mann-Whitney up vs down p={stats.mannwhitneyu(change[up], change[down]).pvalue:.3f})"
    )
    pid_name = {pid: st["name"] for pid, st in pw[-1]["stats"].items()}
    order = np.argsort(-gap)
    if name == "GW1-7 -> GW8-14":
        print(
            "   top flags at GW7 and what happened:",
            "; ".join(
                f"{pid_name.get(v[i][0], v[i][0])} {v[i][2]['pts']:.1f}->{v[i][3]['pts']:.1f}" for i in order[:10]
            ),
        )

print(
    "\n== 5. Key passes without assists: players in the top third for key passes a game and the bottom third for assists per key pass"
)
for name, v in sets.items():
    kp = np.array([x[2]["KP"] for x in v])
    conv = np.array([x[2]["AT"] / x[2]["KP"] if x[2]["KP"] else 0 for x in v])
    nkp = np.array([x[3]["AT"] for x in v])
    ak = np.array([x[2]["AT"] for x in v])
    sel = (kp >= np.quantile(kp, 2 / 3)) & (conv <= np.quantile(conv[kp >= np.quantile(kp, 2 / 3)], 1 / 3))
    rest = (kp >= np.quantile(kp, 2 / 3)) & ~sel
    dp = np.array([x[3]["pts"] - x[2]["pts"] for x in v])
    print(
        f"  {name}: {sel.sum()} unlucky creators: assists/g {ak[sel].mean():.2f} -> {nkp[sel].mean():.2f}, pts/g change {dp[sel].mean():+.2f}; other top creators {dp[rest].mean():+.2f}"
    )

print("\n== 6. Shots on target without goals: top third SOT/g, bottom third goals per SOT")
for name, v in sets.items():
    sot = np.array([x[2]["SOT"] for x in v])
    conv = np.array([x[2]["G"] / x[2]["SOT"] if x[2]["SOT"] else 0 for x in v])
    top = sot >= np.quantile(sot, 2 / 3)
    sel = top & (conv <= np.quantile(conv[top], 1 / 3))
    hi = top & (conv >= np.quantile(conv[top], 2 / 3))
    dp = np.array([x[3]["pts"] - x[2]["pts"] for x in v])
    print(
        f"  {name}: cold finishers ({sel.sum()}) pts/g change {dp[sel].mean():+.2f}; hot finishers ({hi.sum()}) {dp[hi].mean():+.2f}  p={stats.mannwhitneyu(dp[sel], dp[hi]).pvalue:.3f}"
    )
