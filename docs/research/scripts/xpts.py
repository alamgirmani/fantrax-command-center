from base import CATS, RULES, np, pd, stat_weight

df = pd.read_pickle("weeks.pkl")
p = df[df.GP > 0]


def corr(a, b):
    return np.corrcoef(a, b)[0, 1]


def fit_k(prior, cats):
    """k per (pos, stat): rate shrink constant from split-half reliability within the prior weeks."""
    ks = {}
    for pos, q in prior.groupby("pos"):
        for c in cats:
            o = q[q.wk % 2 == 1].groupby("pid")[c].agg(["mean", "size"])
            e = q[q.wk % 2 == 0].groupby("pid")[c].agg(["mean", "size"])
            j = o.add_suffix("o").join(e.add_suffix("e")).dropna()
            j = j[(j.sizeo >= 2) & (j.sizee >= 2)]
            r = np.corrcoef(j.meano, j.meane)[0, 1] if len(j) > 10 and j.meano.std() > 0 and j.meane.std() > 0 else 0
            r = min(max(r, 0.02), 0.95)
            n = j.sizeo.mean() if len(j) else 3
            ks[(pos, c)] = n * (1 - r) / r
    return ks


rows = []
for t in range(6, 14):
    prior = p[p.wk < t]
    ks = fit_k(prior, CATS)
    posm = prior.groupby("pos")[CATS].mean()
    g = prior.groupby("pid")
    rate = g[CATS].mean()
    n = g.size()
    pos = g.pos.first()
    cur = p[p.wk == t].set_index("pid")
    ptsm = prior.groupby("pos").pts.mean()
    sm = g.pts.mean()
    for pid in cur.index.intersection(n[n >= 4].index):
        ps = pos[pid]
        x = 0.0
        for c in CATS:
            if c == "GP":
                continue
            w = n[pid] / (n[pid] + ks.get((ps, c), 1e9))
            x += stat_weight(RULES, ps, c) * (w * rate.loc[pid, c] + (1 - w) * posm.loc[ps, c])
        rows.append(
            {
                "t": t,
                "y": cur.loc[pid, "pts"],
                "xpts": x,
                "season": sm[pid],
                "blend": 0.6 * sm[pid] + 0.4 * ptsm[ps],
                "pos": ps,
            }
        )
R = pd.DataFrame(rows)
for c in ["season", "blend", "xpts"]:
    print(f"{c:7s} r={corr(R[c], R.y):.3f} MAE={np.mean(np.abs(R[c] - R.y)):.3f}")
for pos, q in R.groupby("pos"):
    print(pos, " ".join(f"{c}={corr(q[c], q.y):.2f}" for c in ["season", "blend", "xpts"]), len(q))
# bootstrap the r difference xpts - season
rng = np.random.default_rng(0)
d = []
for _ in range(1000):
    s = R.sample(len(R), replace=True, random_state=rng.integers(1e9))
    d.append(corr(s.xpts, s.y) - corr(s.season, s.y))
print("r(xpts)-r(season): mean {:.3f}, 95% CI [{:.3f}, {:.3f}]".format(np.mean(d), *np.percentile(d, [2.5, 97.5])))
