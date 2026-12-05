from base import ROOT, S, np, pd

REF = ROOT / "data/reference"
LEG = ROOT / "auction-legacy/data"
ALIAS = {"BlackMamba": "TrustTheProcessFC", "LiverBird": "Goal Digger's XI", "Goal Digger’s XI": "Goal Digger's XI"}


def canon(t):
    return ALIAS.get(t, t)


def corr(a, b):
    return np.corrcoef(a, b)[0, 1]


def rk(a, b):
    return np.corrcoef(pd.Series(a).rank(), pd.Series(b).rank())[0, 1]


# ---- claims behaviour per season
def season_claims(code):
    c = pd.read_csv(REF / f"claims_{code}.csv")
    c.columns = ["Player", "Club", "Pos", "Type", "mgr", "Bid", "Pr", "Grp", "Date", "GW"]
    c = c[c.Type == "Claim"].copy()
    c["mgr"] = c.mgr.map(canon)
    c["Bid"] = pd.to_numeric(c.Bid, errors="coerce").fillna(0)
    c["dt"] = pd.to_datetime(c.Date.str.replace(r"^\w+ ", "", regex=True), format="%b %d, %Y, %I:%M%p", errors="coerce")
    return c


cur = pd.DataFrame(S["claim_pairs"]).rename(columns={"manager": "mgr"})
cur["Bid"] = cur.bid.astype(float)
cur["GW"] = cur.gw.astype(int)
seasons = {"2024-25": season_claims("2425"), "2025-26": season_claims("2526"), "2026-27": cur}


def traits(c, upto=None):
    if upto:
        c = c[upto >= c.GW]
    g = c.groupby("mgr")
    paid = c[c.Bid > 0].groupby("mgr").Bid
    return pd.DataFrame(
        {
            "claims": g.size(),
            "paid_share": c.assign(p=c.Bid > 0).groupby("mgr").p.mean(),
            "median_paid_bid": paid.median(),
            "big_bids": c.assign(b=c.Bid >= 50).groupby("mgr").b.sum(),
            "gk_share": c.assign(g=c.get("Pos", c.get("addPos", "")).astype(str).str.startswith("G"))
            .groupby("mgr")
            .g.mean(),
        }
    )


T = {s: traits(c, 13) for s, c in seasons.items()}
print("== waiver traits through GW13, three seasons (stability = rank correlation across managers, season to season)")
for col in ["claims", "paid_share", "median_paid_bid", "big_bids"]:
    a, b, c3 = T["2024-25"][col], T["2025-26"][col], T["2026-27"][col]
    i1 = a.index.intersection(b.index)
    i2 = b.index.intersection(c3.index)
    print(
        f"  {col:16s} 24/25->25/26 rho={rk(a[i1], b[i1]):.2f} (n={len(i1)})   25/26->26/27 rho={rk(b[i2], c3[i2]):.2f} (n={len(i2)})"
    )
print(pd.concat({s: t.claims for s, t in T.items()}, axis=1).fillna(0).astype(int).to_string())
# full-season claims timing by gameweek band, previous seasons: when does each manager spend?
print("\n== when the money goes (share of season's paid bids by GW band), 2025-26")
c = seasons["2025-26"]
c["band"] = pd.cut(pd.to_numeric(c.GW, errors="coerce"), [0, 5, 13, 26, 38], labels=["GW1-5", "6-13", "14-26", "27-38"])
print(
    (
        c.pivot_table(index="mgr", columns="band", values="Bid", aggfunc="sum", observed=False).pipe(
            lambda x: x.div(x.sum(axis=1), axis=0)
        )
        * 100
    )
    .round(0)
    .to_string()
)
# ---- player repeatability season to season, by position
p24 = pd.read_csv(REF / "players_2425.csv")
p25 = pd.read_csv(REF / "players_2526.csv")
j = p24.merge(p25, on="PlayerID", suffixes=("24", "25"))
print("\n== player FP/G repeatability season to season (players with FPts>=50 both seasons)")
k = j[(j.FPts24 >= 50) & (j.FPts25 >= 50)].copy()
k["pos"] = k.Position25.str[0]
for pos, q in k.groupby("pos"):
    print(f"  {pos}: r(FP/G)={corr(q['FP/G24'], q['FP/G25']):.2f}  r(FPts)={corr(q.FPts24, q.FPts25):.2f} n={len(q)}")
# 2025-26 FP/G -> 2026-27 FP/G so far
df = pd.read_pickle("weeks.pkl")
now = df[df.GP > 0].groupby("pid").agg(fpg=("pts", "mean"), gp=("GP", "sum"), pos=("pos", "first"))
m = p25.set_index("PlayerID").join(now, how="inner")
m = m[(m.gp >= 6) & (m.FPts >= 50)]
for pos, q in m.groupby("pos"):
    print(f"  25/26 -> 26/27 {pos}: r={corr(q['FP/G'], q.fpg):.2f} n={len(q)}")
# ---- auction pricing: $ per point by position, three drafts
dr = pd.read_csv(LEG / "combined.csv")
dr["mgr"] = dr["Fantasy Team"].map(canon)
pts = {"2024-25": p24.set_index("PlayerID").FPts, "2025-26": p25.set_index("PlayerID").FPts}
print("\n== auction: price vs season points (past drafts)")
for s, q in dr.groupby("Season"):
    if s not in pts:
        continue
    q = q.assign(fpts=q.PlayerID.map(pts[s])).dropna(subset=["fpts"])
    t = q.groupby("Pos").agg(n=("Bid", "size"), spend=("Bid", "sum"), pts=("fpts", "sum"))
    t["usd_per_pt"] = (t.spend / t.pts).round(2)
    q["top"] = q.Bid >= q.Bid.quantile(0.8)
    u = q.groupby("top").apply(lambda x: x.Bid.sum() / x.fpts.sum()).round(2)
    print(
        s, t.to_dict("index"), "| $/pt top-20% bids vs rest:", u.to_dict(), f"| r(bid, pts)={corr(q.Bid, q.fpts):.2f}"
    )
# 2026-27 draft so far
d26 = dr[dr.Season == "2026-27"].assign(fpts=lambda x: x.PlayerID.map(df.groupby("pid").pts.sum()))
t = d26.groupby("Pos").agg(spend=("Bid", "sum"), pts=("fpts", "sum"))
t["usd_per_pt"] = (t.spend / t.pts).round(2)
print("2026-27 (GW1-13):", t.usd_per_pt.to_dict(), f"r(bid,pts)={corr(d26.Bid, d26.fpts.fillna(0)):.2f}")
# repeat buying / loyalty: share of draft spend on players the manager owned the previous season
print("\n== loyalty: share of a manager's draft spend on players they drafted the season before")
prev = {s: set(zip(q.mgr, q.PlayerID, strict=False)) for s, q in dr.groupby("Season")}
for s, ps in [("2025-26", "2024-25"), ("2026-27", "2025-26")]:
    q = dr[dr.Season == s].copy()
    q["repeat"] = [(m, p) in prev[ps] for m, p in zip(q.mgr, q.PlayerID, strict=False)]
    print(s, q.groupby("mgr").apply(lambda x: round(x[x.repeat].Bid.sum() / x.Bid.sum(), 2)).to_dict())
# club loyalty: top club share of spend per manager, each draft, and stability
print("\n== favourite club share of draft spend")
for s, q in dr.groupby("Season"):
    sh = q.groupby(["mgr", "Team"]).Bid.sum()
    top = sh.groupby(level=0).apply(lambda x: (x.idxmax()[1], round(x.max() / x.sum(), 2)))
    print(s, top.to_dict())
