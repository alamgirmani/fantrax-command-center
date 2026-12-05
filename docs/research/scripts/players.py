from base import GK, OF, RULES, np, pd, stat_weight


class ss:
    class _R:
        def __init__(s, v):
            s.statistic = v

    @staticmethod
    def spearmanr(a, b):
        return ss._R(np.corrcoef(pd.Series(list(a)).rank(), pd.Series(list(b)).rank())[0, 1])

    @staticmethod
    def pearsonr(a, b):
        return ss._R(np.corrcoef(a, b)[0, 1])

    @staticmethod
    def skew(a):
        return pd.Series(a).skew()


df = pd.read_pickle("weeks.pkl")
p = df[df.GP > 0].copy()
out = {}


# A. split-half reliability of per-appearance rates (odd vs even weeks), Spearman-Brown corrected
def rel(col, pos=None, mn=4):
    q = p if pos is None else p[p.pos == pos]
    odd = q[q.wk % 2 == 1].groupby("pid")[col].agg(["mean", "size"])
    ev = q[q.wk % 2 == 0].groupby("pid")[col].agg(["mean", "size"])
    j = odd.add_suffix("o").join(ev.add_suffix("e")).dropna()
    j = j[(j.sizeo >= mn) & (j.sizee >= mn)]
    if len(j) < 15 or j.meano.std() == 0:
        return None
    r = ss.spearmanr(j.meano, j.meane).statistic
    return round(2 * r / (1 + r), 2) if r > -1 else None, len(j)


print("== A. reliability (split-half, Spearman-Brown) of per-appearance rates; 1 = pure skill, 0 = pure noise")
for pos in ["D", "M", "F", "G"]:
    cats = ["pts"] + [c for c in (GK if pos == "G" else OF) if c in p and p[p.pos == pos][c].abs().sum() > 0]
    res = {c: rel(c, pos) for c in cats}
    print(pos, sorted(((v[0], c) for c, v in res.items() if v and v[0] is not None and v[0] == v[0]), reverse=True))
# points share by category: where do each position's points come from (own-position weights)
print("== points share by stat (own-position weights), regulars")
for pos in ["D", "M", "F", "G"]:
    q = p[p.pos == pos]
    tab = RULES["GK"]["default"] if pos == "G" else OF
    sh = {c: (q[c] * stat_weight(RULES, pos, c)).sum() for c in tab if c in q}
    tot = sum(sh.values())
    print(pos, {c: round(100 * v / tot, 1) for c, v in sorted(sh.items(), key=lambda x: -abs(x[1]))[:8]})
# B. what predicts next week's per-appearance points: season-to-date mean, last 3, last 1, blends
print("== B. prediction of week t points (players appearing in t with >=4 prior apps)")
rows = []
for t in range(5, 14):
    prior = p[p.wk < t]
    g = prior.groupby("pid").pts
    cur = p[p.wk == t].set_index("pid").pts
    sm, n = g.mean(), g.size()
    l3 = prior[prior.wk >= t - 3].groupby("pid").pts.mean()
    l1 = prior[prior.wk == t - 1].set_index("pid").pts
    posmean = prior.groupby("pos").pts.mean()
    pos = p[p.wk == t].set_index("pid").pos
    rows.extend(
        {
            "t": t,
            "y": cur[pid],
            "season": sm[pid],
            "l3": l3.get(pid, np.nan),
            "l1": l1.get(pid, np.nan),
            "n": n[pid],
            "posm": posmean[pos[pid]],
        }
        for pid in cur.index
        if n.get(pid, 0) >= 4
    )
R = pd.DataFrame(rows)
for c in ["season", "l3", "l1", "posm"]:
    k = R.dropna(subset=[c])
    print(f"  {c:7s} r={ss.pearsonr(k[c], k.y).statistic:.3f} MAE={np.mean(np.abs(k[c] - k.y)):.2f} n={len(k)}")
# optimal shrinkage toward position mean: y ~ a*season + (1-a)*posm
best = min((np.mean(np.abs(a * R.season + (1 - a) * R.posm - R.y)), a) for a in np.linspace(0, 1, 21))
print("  best shrink weight on own mean", best)
k = R.dropna(subset=["l3"])
X = np.c_[k.season, k.l3, np.ones(len(k))]
b = np.linalg.lstsq(X, k.y, rcond=None)[0]
print("  OLS y = {:.2f}*season + {:.2f}*last3 + {:.2f}".format(*tuple(b)))
# C. positional risk profile for regular starters (>=8 apps)
print("== C. weekly points per appearance by position (players with >=8 apps)")
reg = p[p.groupby("pid").pid.transform("size") >= 8]
for pos in ["G", "D", "M", "F"]:
    q = reg[reg.pos == pos].pts
    print(
        f"  {pos} n={len(q)} mean={q.mean():.2f} sd={q.std():.2f} P(>=15)={np.mean(q >= 15):.2f} P(<=1)={np.mean(q <= 1):.2f} skew={ss.skew(q):.2f}"
    )
# within-player vs between-player variance (ICC) — how much of a week is the player vs the week
for pos in ["G", "D", "M", "F"]:
    q = reg[reg.pos == pos]
    gm = q.groupby("pid").pts
    between = gm.mean().var()
    within = gm.var().mean()
    print(f"  ICC {pos}: {between / (between + within):.2f}")
# D. dual eligibility: per-appearance points at each eligible slot
print("== D. dual-eligible players: points per appearance by slot (top gaps)")
dual = p[p.elig.str.contains(",")]
g = dual.groupby(["pid", "name", "elig"])[["pts_D", "pts_M", "pts_F"]].mean().round(2)
g["apps"] = dual.groupby(["pid", "name", "elig"]).size()
g = g[g.apps >= 5]
for a, b in [("D", "M"), ("M", "F")]:
    h = g.dropna(subset=[f"pts_{a}", f"pts_{b}"]).copy()
    h["gap"] = h[f"pts_{a}"] - h[f"pts_{b}"]
    print(
        f"  {a} vs {b}: n={len(h)} mean gap/app={h.gap.mean():.2f} (always {a} better: {np.mean(h.gap > 0):.0%}); top:",
        h.sort_values("gap", ascending=False).head(5)[["gap", "apps"]].to_dict("index"),
    )
# E. appearance risk: does a blank (GP=0 while rostered-quality) predict another blank?
print("== E. appearance persistence (players with >=6 apps overall)")
pl = df.pivot_table(index="pid", columns="wk", values="GP", aggfunc="sum").fillna(0)
pl = pl[pl.sum(axis=1) >= 6]
a = pl.values[:, :-1].ravel()
b = pl.values[:, 1:].ravel()
print(f"  P(play | played last wk)={b[a == 1].mean():.2f}  P(play | missed last wk)={b[a == 0].mean():.2f}  n={len(a)}")
# F. club effects: clean-sheet rate, attacking output, share of a defender's points from CS
print("== F. clubs")
c = p.groupby(["club", "wk"]).agg(CS=("CS", "max"), G=("G", "sum")).reset_index()
cl = (
    c.groupby("club")
    .agg(cs_rate=("CS", "mean"), goals_pw=("G", "mean"))
    .round(2)
    .sort_values("cs_rate", ascending=False)
)
print(cl.to_string())
dd = p[p.pos == "D"]
cs_pts = (dd.CS * 7).sum()
print(f"  defenders: CS = {100 * cs_pts / dd.pts.sum():.0f}% of points; ")
# club-level variance share of D points per app
q = dd.copy()
between = q.groupby("club").pts.mean().var()
within = q.groupby("club").pts.var().mean()
print(f"  club ICC for D pts/app: {between / (between + within):.2f}")
q = p[p.pos == "F"]
between = q.groupby("club").pts.mean().var()
within = q.groupby("club").pts.var().mean()
print(f"  club ICC for F pts/app: {between / (between + within):.2f}")
