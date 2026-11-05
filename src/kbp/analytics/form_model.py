"""Expected FP/G if the player plays (and P(plays)) for the coming gameweek,
from pathlib import Path
from the pre-season model plus the live gameweeks. Empirical-Bayes, tuned and
tested out of sample (leave-one-origin-out) on gameweeks 4-9.

  base   = position average of repeatable (rep) and event (evt) FP/G
  rep    = per-game points from tackles, key passes, clearances, aerials,
           interceptions, shots on target, dribbles, minus dispossessed/yellows
  evt    = everything else (goals, assists, clean sheets, goals against, cards)
  w      = n / (n + K)               how much the player's own games count
  exp    = base_rep + w*(rep_obs - base_rep)            repeatable part
         + base_evt + kappa*w*(evt - base_evt)           event part, trusted less
         + (1-w)*rho*(prior - base)                      pre-season prior fades with games
Keepers: nothing predicts a keeper's next week better than the keeper average
(tested), so keepers get the league keeper mean plus a small own-record weight.
"""

import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

from kbp.analytics.form_data import club_results, load_state, weekly_rows
from kbp.paths import REFERENCE, SCORING_RULES

STAB = ["TkW", "KP", "CoS", "Int", "AER", "CLR", "SOT", "ACNC", "DIS", "YC"]
RULES = json.loads(Path(SCORING_RULES).read_text())


def _w(pos, k):
    return RULES["OF"].get(pos, {}).get(k, RULES["OF"]["default"].get(k, 0))


def prior_table():
    pj = pd.read_csv(REFERENCE / "projections_2627_v2.csv").set_index("PlayerID")["proj_FPG"]
    of = pd.read_csv(REFERENCE / "stats_2627" / "outfield_2526.csv")
    gk = pd.read_csv(REFERENCE / "stats_2627" / "gk_2526.csv")
    prev = pd.concat([of, gk])
    prev["pid"] = prev["ID"].str.strip("*")
    prev = prev.set_index("pid")
    return pj, prev


def prepared(df):
    df = df.copy()
    df["rep"] = 0.0
    for k in STAB:
        df["rep"] += df.pos.map(lambda p: _w(p, k) if p != "G" else 0) * df[k]
    pj, prev = prior_table()

    def pr(pid):
        if pid in pj.index:
            return pj[pid]
        if pid in prev.index and prev.loc[pid, "GP"] >= 8:
            return prev.loc[pid, "FP/G"]
        return np.nan

    df["prior"] = df.pid.map(pr)
    return df


def features(df, t):
    """one row per player with >=1 appearance through gameweek t (data through t only)."""
    P = df[(df.gw <= t) & (df.played == 1)].sort_values("gw")
    g = P.groupby("pid")
    f = pd.DataFrame(
        {
            "name": g.name.first(),
            "team": g.team.first(),
            "pos": g.pos.first(),
            "n": g.size(),
            "fp_s": g.fp.mean(),
            "rep_s": g.rep.mean(),
            "rep_l3": g.apply(lambda x: x.rep.tail(3).mean()),
            "fp_l3": g.apply(lambda x: x.fp.tail(3).mean()),
            "fp_l1": g.apply(lambda x: x.fp.iloc[-1]),
            "n3": g.apply(lambda x: min(3, len(x))),
        }
    )
    f["evt_s"] = f.fp_s - f.rep_s
    f["prior"] = df.drop_duplicates("pid").set_index("pid").prior.reindex(f.index)
    allp = df[df.gw <= t].groupby("pid").agg(g_all=("played", "size"), app3=("played", lambda x: x.tail(3).sum()))
    f = f.join(allp)
    return f


def base_levels(f):
    b = {}
    for p, x in f[f.n >= 3].groupby("pos"):
        b[p] = dict(rep=x.rep_s.mean(), evt=x.evt_s.mean(), tot=x.fp_s.mean())
    return b


def _arrays(x, b):
    """The columns `_predict_array` needs, as plain numpy arrays (one position's rows, its base levels)."""
    return {
        "n": x.n.to_numpy(float),
        "n3": x.n3.to_numpy(float),
        "rep_s": x.rep_s.to_numpy(float),
        "rep_l3": x.rep_l3.to_numpy(float),
        "evt_s": x.evt_s.to_numpy(float),
        "prior": x.prior.fillna(b["tot"]).to_numpy(float),
    }


def _predict_array(a, b, pp):
    """Expected FP/G for one position's players: shrink repeatable and event parts toward the position average
    by n/(n+K), and lean on the pre-season prior while few games are in."""
    w = a["n"] / (a["n"] + pp["K"])
    rep_obs = np.where(a["n3"] >= 2, (1 - pp["lam"]) * a["rep_s"] + pp["lam"] * a["rep_l3"], a["rep_s"])
    rep_hat = b["rep"] + w * (rep_obs - b["rep"])
    evt_hat = b["evt"] + pp["kappa"] * w * (a["evt_s"] - b["evt"])
    return rep_hat + evt_hat + (1 - w) * pp["rho"] * (a["prior"] - b["tot"])


def predict(f, base, prm):
    out = pd.Series(index=f.index, dtype=float)
    for p, x in f.groupby("pos"):
        if p not in base:
            continue
        out[x.index] = _predict_array(_arrays(x, base[p]), base[p], prm.get(p) or prm["M"])
    return out


GRID = [
    dict(K=K, lam=l, kappa=k, rho=r)
    for K, l, k, r in itertools.product([1, 2, 3, 5, 8], [0, 0.3, 0.5], [0.25, 0.4, 0.6, 1.0], [0, 0.4, 0.7, 1.0])
]


def build_eval_frame(df, origins):
    rows = []
    for t in origins:
        f = features(df, t)
        base = base_levels(f)
        nxt = df[(df.gw == t + 1) & (df.played == 1)].set_index("pid").fp
        f = f[f.index.isin(nxt.index)].copy()
        f["y"] = nxt.reindex(f.index)
        f["t"] = t
        f["base_tot"] = f.pos.map(lambda p: base.get(p, {}).get("tot", np.nan))
        rows.append((f, base))
    return rows


def _tuning_data(rows, positions):
    """Per position, one (arrays, base, y) triple per origin: built once, scanned by every grid point."""
    data = {p: [] for p in positions}
    for f, base in rows:
        for p in positions:
            x = f[f.pos == p]
            if not x.empty:
                data[p].append((_arrays(x, base[p]), base[p], x.y.to_numpy(float)))
    return data


def tune(rows, positions=("D", "M", "F")):
    """for each position pick the grid point with the lowest pooled error over `rows`."""
    best = {}
    for p, parts in _tuning_data(rows, positions).items():
        n = sum(len(y) for _, _, y in parts)

        def rmse(prm, parts=parts, n=n):
            return np.sqrt(sum(((y - _predict_array(a, b, prm)) ** 2).sum() for a, b, y in parts) / n)

        best[p] = min(GRID, key=rmse)
    return best


def nested_cv(df, origins=range(3, 9)):
    rows = build_eval_frame(df, origins)
    out = []
    for i, (f, base) in enumerate(rows):
        train = [r for j, r in enumerate(rows) if j != i]
        prm = tune(train)
        x = f.copy()
        x["pred"] = predict(x, base, prm)
        # keepers: league keeper mean
        gm = x.pos == "G"
        x.loc[gm, "pred"] = base.get("G", {}).get("tot", np.nan)
        out.append(x)
    return pd.concat(out)


def p_play_table(df, origins=range(3, 9)):
    rec = []
    for t in origins:
        a = df[df.gw <= t].groupby("pid").agg(app3=("played", lambda x: x.tail(3).sum()), n=("played", "size"))
        nx = df[df.gw == t + 1].set_index("pid").played
        a = a[a.index.isin(nx.index) & (a.n >= 3)]
        a["y"] = nx.reindex(a.index)
        rec.append(a)
    A = pd.concat(rec)
    return A.groupby("app3").y.mean().to_dict()


if __name__ == "__main__":
    s = load_state()
    df = prepared(weekly_rows(s))
    rows = build_eval_frame(df, range(3, 9))
    best = tune(rows)
    print("tuned (all origins):")
    [print(p, v) for p, v in best.items()]
    cv = nested_cv(df)
    rm = lambda y, p: np.sqrt(((y - p) ** 2).mean())
    cv["base"] = cv.base_tot
    cv["season_raw"] = cv.fp_s
    cv["k4"] = (cv.n * cv.fp_s + 4 * cv.prior.fillna(cv.base_tot)) / (cv.n + 4)
    print("n player-weeks", len(cv))
    for c in ["base", "season_raw", "k4", "pred"]:
        print(c, round(rm(cv.y, cv[c]), 3), {p: round(rm(cv[cv.pos == p].y, cv[cv.pos == p][c]), 3) for p in "DMFG"})
    # bootstrap by player: pred vs base, pred vs k4
    ids = cv.index.unique()
    rng = np.random.default_rng(1)
    d1 = []
    d2 = []
    for _ in range(500):
        samp = rng.choice(ids, len(ids))
        x = cv.loc[samp]
        d1.append(rm(x.y, x.base) - rm(x.y, x.pred))
        d2.append(rm(x.y, x.k4) - rm(x.y, x.pred))
    print("RMSE gain vs position mean", np.mean(d1).round(3), np.percentile(d1, [2.5, 97.5]).round(3))
    print("RMSE gain vs old K=4 blend ", np.mean(d2).round(3), np.percentile(d2, [2.5, 97.5]).round(3))
    print("R2 vs position mean", round(1 - (rm(cv.y, cv.pred) / rm(cv.y, cv.base)) ** 2, 3))
    print("P(plays) by appearances in last 3", {k: round(v, 2) for k, v in p_play_table(df).items()})


def holdout_gains(df, origins=range(3, 9)):
    """How much better the current model's single-week miss (RMSE, points) is than two simpler predictors,
    each origin scored only on the next gameweek and tuned without it. None until there is data."""
    cv = nested_cv(df, origins)
    if cv.empty:
        return None

    def rmse(pred):
        return float(np.sqrt(((cv.y - pred) ** 2).mean()))

    old_blend = (cv.n * cv.fp_s + 4 * cv.prior.fillna(cv.base_tot)) / (cv.n + 4)
    return {
        "vs_position_average": rmse(cv.base_tot) - rmse(cv.pred),
        "vs_old_blend": rmse(old_blend) - rmse(cv.pred),
        "first_gw": origins[0] + 1,
        "last_gw": origins[-1] + 1,
        "player_weeks": len(cv),
    }


_MEMO = {}


def current_expectations(state=None, origins=range(3, 9)):
    """Expected FP/G if he plays, P(plays), and expected points for the next gameweek, for every player."""
    state = state or load_state()
    key = (len(state["player_weeks"]), state["meta"].get("elapsed_gw"), len(state.get("claim_pairs", [])))
    if key in _MEMO:
        return _MEMO[key]
    df = prepared(weekly_rows(state))
    last = int(df.gw.max())
    rows = build_eval_frame(df, origins)
    prm = tune(rows)
    f = features(df, last)
    base = base_levels(f)
    f["exp_play"] = predict(f, base, prm)
    gm = f.pos == "G"
    f.loc[gm, "exp_play"] = base.get("G", {}).get("tot", np.nan)
    pp = p_play_table(df, origins)
    f["p_play"] = f.app3.map(lambda a: pp.get(int(a), 0.0))
    f["exp_week"] = f.exp_play * f.p_play
    first4 = df[df.gw <= 4].groupby("pid").played.sum()
    late5 = df[df.gw >= 5].groupby("pid").played.sum()
    f["app_first4"] = first4.reindex(f.index).fillna(0)
    f["app_last5"] = late5.reindex(f.index).fillna(0)
    f["vs_prior"] = f.exp_play - f.prior
    _MEMO[key] = (f, prm, last)
    return f, prm, last


# ---------------------------------------------------------------- club tests


def club_tests(df, fx, seed=0):
    """Do clubs and their players move together, and does club form predict player points?"""
    cr = club_results(df, fx)
    out = {}
    # 1) teammates' same-week deviations (after removing each player's own mean)
    P = df[df.played == 1].copy()
    P["n"] = P.groupby("pid").fp.transform("size")
    P = P[P.n >= 4]
    P["res"] = (P.fp - P.groupby("pid").fp.transform("mean")) * np.sqrt(P.n / (P.n - 1))
    rng = np.random.default_rng(seed)

    def pair_corr(fr, by):
        num = den = 0.0
        for _, g in fr.groupby([by, "gw"]):
            r = g.res.values
            n = len(r)
            if n < 2:
                continue
            num += (r.sum() ** 2 - (r**2).sum()) / (n * (n - 1))
            den += (r**2).mean()
        return num / den

    for name, poss in (("D+G", ["D", "G"]), ("M+F", ["M", "F"])):
        sub = P[P.pos.isin(poss)].copy()
        obs = pair_corr(sub, "team")
        nulls = []
        for _ in range(60):
            sub["fake"] = sub.groupby("gw")["team"].transform(lambda x: rng.permutation(x.values))
            nulls.append(pair_corr(sub, "fake"))
        out["co_" + name] = (obs, float(np.mean(nulls)), float(np.std(nulls)))
    # 2) result swing: mean deviation when the club wins / loses
    m = P.merge(cr[["club", "gw", "pts"]], left_on=["team", "gw"], right_on=["club", "gw"])
    out["swing"] = {
        p: (float(m[(m.pos == p) & (m.pts == 3)].res.mean()), float(m[(m.pos == p) & (m.pts == 0)].res.mean()))
        for p in "DMFG"
    }
    # 3) club persistence, odd vs even gameweeks (Spearman-Brown full length)
    vol = (
        df[df.pos != "G"]
        .groupby(["team", "gw"])[["SOT", "KP", "TkW", "CLR", "AER"]]
        .sum()
        .reset_index()
        .rename(columns={"team": "club"})
    )
    c = cr.merge(vol, on=["club", "gw"])
    pers = {}
    for col, lab in (
        ("pts", "Points"),
        ("GF", "Goals for"),
        ("GA", "Goals against"),
        ("KP", "Key passes"),
        ("TkW", "Tackles won"),
        ("AER", "Aerials won"),
        ("CLR", "Clearances"),
    ):
        a = c[c.gw % 2 == 1].groupby("club")[col].mean()
        b = c[c.gw % 2 == 0].groupby("club")[col].mean()
        r = float(np.corrcoef(a, b.reindex(a.index))[0, 1])
        pers[lab] = (r, 2 * r / (1 + r))
    out["persist"] = pers
    # 4) does own-club / opponent form add anything to a player's next-week prediction (out of sample)?
    lg = cr.GF.mean()
    recs = []
    for t in range(3, 9):
        f = features(df, t)
        base = base_levels(f)
        nxt = df[(df.gw == t + 1) & (df.played == 1)].set_index("pid").fp
        f = f[f.index.isin(nxt.index)].copy()
        f["y"] = nxt.reindex(f.index)
        f["t"] = t
        f["pred"] = f.apply(
            lambda r: (
                base.get(r.pos, {}).get("tot", np.nan)
                + r.n / (r.n + 6) * (r.fp_s - base.get(r.pos, {}).get("tot", np.nan))
            ),
            axis=1,
        )
        for pid, r in f.iterrows():
            fxx = fx.get(t + 1, {}).get(r.team)
            if not fxx:
                continue
            opp, ha = fxx

            def tr(club, col):
                v = cr[(cr.club == club) & (cr.gw <= t)][col].mean()
                return (v * t + lg * 3) / (t + 3) - lg

            att = r.pos in ("M", "F")
            recs.append(
                dict(
                    t=t,
                    y=r.y - r.pred,
                    own=tr(r.team, "GF" if att else "GA"),
                    opp=tr(opp, "GA" if att else "GF"),
                    home=1 if ha == "H" else 0,
                    pos=r.pos,
                )
            )
    X = pd.DataFrame(recs)
    gain = {}
    for p in ("D", "M", "F"):
        S = X[X.pos == p]
        pr = pd.Series(index=S.index, dtype=float)
        for t in sorted(S.t.unique()):
            tr_, te = S[S.t != t], S[S.t == t]
            b = np.linalg.lstsq(np.c_[np.ones(len(tr_)), tr_[["own", "opp", "home"]].values], tr_.y.values, rcond=None)[
                0
            ]
            pr[te.index] = np.c_[np.ones(len(te)), te[["own", "opp", "home"]].values] @ b
        gain[p] = (float(np.sqrt((S.y**2).mean())), float(np.sqrt(((S.y - pr) ** 2).mean())))
    out["club_feat"] = gain
    # 5) pre-season club rank vs live points
    try:
        pj = pd.read_csv(REFERENCE / "projections_2627_v2.csv").groupby("Team").teamRank.first()
        pts = cr.groupby("club").pts.sum()
        out["pre_rank_r"] = float(
            np.corrcoef(pj.reindex(pts.index).dropna(), pts.reindex(pj.reindex(pts.index).dropna().index))[0, 1]
        )
    except Exception:
        out["pre_rank_r"] = None
    out["table"] = (
        cr.groupby("club").agg(P=("pts", "sum"), GF=("GF", "sum"), GA=("GA", "sum")).sort_values("P", ascending=False)
    )
    return out
