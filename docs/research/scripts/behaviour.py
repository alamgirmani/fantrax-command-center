import re

from base import ROOT, S, np, pd

from kbp.ingest import lineup_log

df = pd.read_pickle("weeks.pkl")
LIM = {"G": (1, 1), "D": (3, 5), "M": (3, 5), "F": (1, 3)}


def best_xi(cands):  # cands: list of (pid, slot, pts); greedy under formation caps, then fill minimums
    best = -1e9
    for d in range(3, 6):
        for m in range(3, 6):
            f = 10 - d - m
            if not 1 <= f <= 3:
                continue
            cap = {"G": 1, "D": d, "M": m, "F": f}
            used = set()
            tot = 0.0
            for pid, slot, pts in sorted(cands, key=lambda x: -x[2]):
                if pid in used or cap[slot] == 0:
                    continue
                cap[slot] -= 1
                used.add(pid)
                tot += pts
            if all(v == 0 for v in cap.values()):
                best = max(best, tot)
    return best


W = {i: g.set_index("pid") for i, g in df.groupby("wk")}
mt = {}
for label, games in S["matchups"].items():
    for g in games:
        for side, other in (("away", "home"), ("home", "away")):
            mt[(int(label[2:]), g[side])] = (g[f"{side}FPts"], g[f"{other}FPts"], g[f"{side}Result"])
rows = []
for label, teams in S["team_rosters"].items():
    k = int(label[2:])
    for mgr, roster in teams.items():
        if (k, mgr) not in mt:
            continue
        w = W[k]
        c = []
        for pid in roster:
            if pid not in w.index:
                continue
            r = w.loc[pid]
            for e in r.elig.split(","):
                v = r.get(f"pts_{e}")
                if e in LIM and v == v:
                    c.append((pid, e, v))
        opt = best_xi(c)
        me, opp, res = mt[(k, mgr)]
        rows.append(
            {
                "wk": k,
                "mgr": mgr,
                "score": me,
                "opp": opp,
                "res": res,
                "optimal": opt,
                "leak": max(opt - me, 0),
                "margin": me - opp,
                "flip": (res == "L" and opt > opp),
            }
        )
L = pd.DataFrame(rows)
print("== H5 lineup leak (best legal XI from the week's roster minus the official score)")
g = (
    L.groupby("mgr")
    .agg(
        leak_pw=("leak", "mean"),
        eff=("score", "sum"),
        opt=("optimal", "sum"),
        flips=("flip", "sum"),
        pts=("score", "mean"),
    )
    .assign(eff=lambda x: (x.eff / x.opt).round(3))
    .sort_values("leak_pw")
)
print(g.round(2).to_string())
# learning: leak trend first half vs second half
h = (
    L.assign(half=np.where(L.wk <= 6, "GW1-6", "GW7-13"))
    .pivot_table(index="mgr", columns="half", values="leak", aggfunc="mean")
    .round(2)
)
print(h.to_string())
L.to_pickle("leak.pkl")
# ----- claims
C = pd.DataFrame(S["claim_pairs"])
C["gw"] = C.gw.astype(int)
C["bid"] = C.bid.astype(float)
pts = df.pivot_table(index="pid", columns="wk", values="pts", aggfunc="sum")
gp = df.pivot_table(index="pid", columns="wk", values="GP", aggfunc="sum")


def rate(pid, lo, hi):
    if pid not in pts.index:
        return np.nan, 0
    ws = [w for w in range(lo, hi + 1) if w in pts.columns]
    a = gp.loc[pid, ws].sum()
    return (pts.loc[pid, ws].sum() / a if a else np.nan), a


def ppw(pid, lo, hi):  # points per week (incl blanks)
    if pid not in pts.index:
        return np.nan
    ws = [w for w in range(lo, hi + 1) if w in pts.columns]
    return pts.loc[pid, ws].sum() / len(ws) if ws else np.nan


recs = []
for _, c in C.iterrows():
    g0 = c.gw
    if not c.addPid or g0 < 3 or g0 > 11:
        continue
    l2, n2 = rate(c.addPid, g0 - 2, g0 - 1)
    pre, npre = rate(c.addPid, 1, g0 - 3)
    after, na = rate(c.addPid, g0, min(g0 + 3, 13))
    recs.append(
        {
            "mgr": c.manager,
            "gw": g0,
            "bid": c.bid,
            "l2": l2,
            "pre": pre,
            "after": after,
            "na": na,
            "add_ppw": ppw(c.addPid, g0, min(g0 + 3, 13)),
            "drop_ppw": ppw(c.dropPid, g0, min(g0 + 3, 13)) if c.dropPid else np.nan,
            "drop_l2": rate(c.dropPid, g0 - 2, g0 - 1)[0] if c.dropPid else np.nan,
        }
    )
R = pd.DataFrame(recs)
print("\n== H1 hot-hand chasing: added players' pts/app in the 2 weeks before the claim vs the 4 weeks after")
k = R.dropna(subset=["l2", "after"])
print(f"  n={len(k)} before(last2)={k.l2.mean():.2f} after={k.after.mean():.2f} earlier-season rate={k.pre.mean():.2f}")
hot = k[k.l2 >= 10]
print(
    f"  'hot' adds (>=10/app last 2): n={len(hot)} before={hot.l2.mean():.2f} after={hot.after.mean():.2f} earlier={hot.pre.mean():.2f}"
)
k = k.assign(drop=k.l2 - k.after)
print("  chase index by manager (avg before-minus-after, higher = buys peaks):")
print(k.groupby("mgr").drop.agg(["mean", "size"]).round(2).sort_values("mean").to_string())
print("\n== H2 add vs drop over the next 4 weeks (points per week, blanks included)")
m = R.dropna(subset=["add_ppw", "drop_ppw"]).assign(net=lambda x: x.add_ppw - x.drop_ppw)
print(
    f"  league: add {m.add_ppw.mean():.2f}/wk vs drop {m.drop_ppw.mean():.2f}/wk; share of moves that gained: {np.mean(m.net > 0):.0%} (n={len(m)})"
)
print(m.groupby("mgr").net.agg(["mean", "size", lambda s: np.mean(s > 0)]).round(2).sort_values("mean").to_string())
dd = R.dropna(subset=["drop_l2", "drop_ppw"])
print(
    f"  panic drops: dropped players' last-2 pts/app {dd.drop_l2.mean():.2f} -> next 4 wks {dd.drop_ppw.mean():.2f}/wk"
)
# ----- H3 winner's margin: winning bid minus best losing bid, same player and processing time
F = pd.DataFrame(S["failed_bids"])
F["bid"] = F.bid.astype(float)
F["key"] = F.player.map(lambda s: re.sub("[^a-z]", "", str(s).lower())) + F.dt.str[:10]
C["key"] = C.addPlayer.map(lambda s: re.sub("[^a-z]", "", str(s).lower())) + C.dt.str[:10]
lose = F.groupby("key").bid.max()
W2 = C[C.key.isin(lose.index) & (C.pool == "paid_bid")].copy()
W2["second"] = W2.key.map(lose)
W2["overpay"] = W2.bid - W2.second
print("\n== H3 contested claims: winning bid minus the best losing bid")
print(
    f"  n={len(W2)} median overpay ${W2.overpay.median():.0f}, total ${W2.overpay.sum():.0f}, as share of winning bids {W2.overpay.sum() / W2.bid.sum():.0%}"
)
print(W2.groupby("manager").overpay.agg(["sum", "median", "size"]).sort_values("sum").to_string())
print("  losers' bid / winner's bid by losing manager:")
F2 = F[F.key.isin(W2.key)].copy()
F2["ratio"] = F2.bid / F2.key.map(W2.set_index("key").bid.to_dict())
print(F2.groupby("manager").ratio.agg(["median", "size"]).round(2).to_string())
# ----- H4 tilt: claims and bid money in the week after a loss vs after a win
act = C.groupby(["manager", "gw"]).agg(n=("bid", "size"), money=("bid", "sum")).reset_index()
T = L[["mgr", "wk", "res", "margin"]].copy()
T["nextwk"] = T.wk + 1
T = T.merge(act.rename(columns={"manager": "mgr", "gw": "nextwk"}), on=["mgr", "nextwk"], how="left").fillna(
    {"n": 0, "money": 0}
)
T = T[T.nextwk <= 13]
print("\n== H4 tilt: claims the week after a result")
print(T.groupby("res")[["n", "money"]].mean().round(2).to_string())
bl = T.margin <= -20
print(
    f"  after a loss by 20+: {T[bl].n.mean():.2f} claims, ${T[bl].money.mean():.1f};  after a win by 20+: {T[T.margin >= 20].n.mean():.2f}, ${T[T.margin >= 20].money.mean():.1f}"
)
pm = T.pivot_table(index="mgr", columns="res", values="n", aggfunc="mean").round(2)
pm["tilt"] = pm.L - pm.W
print(pm.sort_values("tilt").to_string())
# ----- H6 lineup timing from the lineup log (manager edits only, autosub batch excluded)
log = sorted((ROOT / "data/raw/2026-27").glob("gw*/lineup_log_cumulative.csv"))[-1]
rows = lineup_log.parse_log_rows(log.read_text(encoding="utf-8"))
bt = lineup_log.batch_times([r.at for r in rows] and rows) if False else None
