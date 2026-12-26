"""Expected FP/G if the player plays (and P(plays)) for the coming gameweek,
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
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Final

import numpy as np
import pandas as pd

from kbp.analytics.form_data import Fixtures, club_results, weekly_rows
from kbp.domain.rules import stat_weight
from kbp.ingest import loaders
from kbp.records import Row, SeasonState

STAB = ["TkW", "KP", "CoS", "Int", "AER", "CLR", "SOT", "ACNC", "DIS", "YC"]


def prior_table() -> tuple[pd.Series, pd.DataFrame]:
    return loaders.load_projections().set_index("PlayerID")["proj_FPG"], loaders.load_prior_season_stats()


def prepared(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    scoring = loaders.load_scoring_rules()
    df["rep"] = 0.0
    for k in STAB:
        df["rep"] += df.pos.map(lambda p, k=k: stat_weight(scoring, p, k) if p != "G" else 0) * df[k]
    pj, prev = prior_table()

    def pr(pid: str) -> float:
        if pid in pj.index:
            return pj[pid]
        if pid in prev.index and prev.loc[pid, "GP"] >= 8:
            return prev.loc[pid, "FP/G"]
        return np.nan

    df["prior"] = df.pid.map(pr)
    return df


def features(df: pd.DataFrame, t: int) -> pd.DataFrame:
    """one row per player with >=1 appearance through gameweek t (data through t only)."""
    P = df[(df.gw <= t) & (df.played == 1)].sort_values("gw")
    g = P.groupby("pid")
    f = pd.DataFrame(
        {
            "name": g.name.first(),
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
    # his club at gameweek t, even when he has not played for it yet: transfers happen mid-season
    f["team"] = df[df.gw <= t].sort_values("gw").groupby("pid").team.last().reindex(f.index)
    f["evt_s"] = f.fp_s - f.rep_s
    f["prior"] = df.drop_duplicates("pid").set_index("pid").prior.reindex(f.index)
    allp = df[df.gw <= t].groupby("pid").agg(g_all=("played", "size"), app3=("played", lambda x: x.tail(3).sum()))
    f = f.join(allp)
    return f


def base_levels(f: pd.DataFrame) -> dict[str, dict[str, float]]:
    return {
        p: {"rep": x.rep_s.mean(), "evt": x.evt_s.mean(), "tot": x.fp_s.mean()} for p, x in f[f.n >= 3].groupby("pos")
    }


def _arrays(x: pd.DataFrame, b: Mapping[str, float]) -> dict[str, np.ndarray]:
    """The columns `_predict_array` needs, as plain numpy arrays (one position's rows, its base levels)."""
    return {
        "n": x.n.to_numpy(float),
        "n3": x.n3.to_numpy(float),
        "rep_s": x.rep_s.to_numpy(float),
        "rep_l3": x.rep_l3.to_numpy(float),
        "evt_s": x.evt_s.to_numpy(float),
        "prior": x.prior.fillna(b["tot"]).to_numpy(float),
    }


def _predict_array(a: Mapping[str, np.ndarray], b: Mapping[str, float], pp: Mapping[str, float]) -> np.ndarray:
    """Expected FP/G for one position's players: shrink repeatable and event parts toward the position average
    by n/(n+K), and lean on the pre-season prior while few games are in."""
    w = a["n"] / (a["n"] + pp["K"])
    rep_obs = np.where(a["n3"] >= 2, (1 - pp["lam"]) * a["rep_s"] + pp["lam"] * a["rep_l3"], a["rep_s"])
    rep_hat = b["rep"] + w * (rep_obs - b["rep"])
    evt_hat = b["evt"] + pp["kappa"] * w * (a["evt_s"] - b["evt"])
    return rep_hat + evt_hat + (1 - w) * pp["rho"] * (a["prior"] - b["tot"])


def predict(
    f: pd.DataFrame, base: Mapping[str, Mapping[str, float]], prm: Mapping[str, Mapping[str, float]]
) -> pd.Series:
    out = pd.Series(index=f.index, dtype=float)
    for p, x in f.groupby("pos"):
        if p not in base:
            continue
        out[x.index] = _predict_array(_arrays(x, base[p]), base[p], prm.get(p) or prm["M"])
    return out


GRID = [
    {"K": K, "lam": lam, "kappa": kappa, "rho": rho}
    for K, lam, kappa, rho in itertools.product(
        [1, 2, 3, 5, 8], [0, 0.3, 0.5], [0.25, 0.4, 0.6, 1.0], [0, 0.4, 0.7, 1.0]
    )
]


def build_eval_frame(df: pd.DataFrame, origins: Iterable[int]) -> pd.DataFrame:
    rows = []
    for t in origins:
        f = features(df, t)
        base = base_levels(f)
        nxt = df[(df.gw == t + 1) & (df.played == 1)].set_index("pid").fp
        f = f[f.index.isin(nxt.index)].copy()
        f["y"] = nxt.reindex(f.index)
        f["t"] = t
        f["base_tot"] = f.pos.map(lambda p, base=base: base.get(p, {}).get("tot", np.nan))
        rows.append((f, base))
    return rows


def _tuning_data(rows: pd.DataFrame, positions: Iterable[str]) -> Any:
    """Per position, one (arrays, base, y) triple per origin: built once, scanned by every grid point."""
    data: dict[str, list[Any]] = {p: [] for p in positions}
    for f, base in rows:
        for p in positions:
            x = f[f.pos == p]
            if not x.empty:
                data[p].append((_arrays(x, base[p]), base[p], x.y.to_numpy(float)))
    return data


def tune(rows: pd.DataFrame, positions: Iterable[str] = ("D", "M", "F")) -> dict[str, dict[str, float]]:
    """for each position pick the grid point with the lowest pooled error over `rows`."""
    best = {}
    for p, parts in _tuning_data(rows, positions).items():
        n = sum(len(y) for _, _, y in parts)

        def rmse(prm: Mapping[str, float], parts: Any = parts, n: int = n) -> float:
            return np.sqrt(sum(((y - _predict_array(a, b, prm)) ** 2).sum() for a, b, y in parts) / n)

        best[p] = min(GRID, key=rmse)
    return best


type Expectations = tuple[pd.DataFrame, dict[str, dict[str, float]], int]  # the players, the tuning, the last week


def origins_for(df: pd.DataFrame) -> range:
    """The forecast origins to score: from GW3 (enough games to have a form) to the last gameweek with a next week
    to score against, so the test window grows with the season."""
    return range(3, int(df.gw.max()))


def nested_cv(df: pd.DataFrame, origins: Iterable[int] | None = None) -> pd.DataFrame:
    """Every origin's next week, predicted by the model tuned on the other origins; empty with fewer than two."""
    rows = build_eval_frame(df, origins_for(df) if origins is None else origins)
    if len(rows) < 2:
        return pd.DataFrame()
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


def p_play_table(df: pd.DataFrame, origins: Iterable[int] | None = None) -> dict[int, float]:
    """{appearances in the last three weeks: share of such players who played the week after}, over every origin.
    Three weeks is tested (docs/research/scripts/windows.py, out of sample on GW5-13): two and three tie, both well
    ahead of one week, four to six, or the season's share of weeks played."""
    rec = []
    for t in origins_for(df) if origins is None else origins:
        a = df[df.gw <= t].groupby("pid").agg(app3=("played", lambda x: x.tail(3).sum()), n=("played", "size"))
        nx = df[df.gw == t + 1].set_index("pid").played
        a = a[a.index.isin(nx.index) & (a.n >= 3)]
        a["y"] = nx.reindex(a.index)
        rec.append(a)
    A = pd.concat(rec)
    return A.groupby("app3").y.mean().to_dict()


def holdout_gains(df: pd.DataFrame, origins: Sequence[int] | None = None) -> Row | None:
    """How much better the current model's single-week miss (RMSE, points) is than two simpler predictors,
    each origin scored only on the next gameweek and tuned without it. None until there is data."""
    origins = origins or origins_for(df)
    cv = nested_cv(df, origins)
    if cv.empty:
        return None

    def rmse(pred: Any) -> float:
        return float(np.sqrt(((cv.y - pred) ** 2).mean()))

    old_blend = (cv.n * cv.fp_s + 4 * cv.prior.fillna(cv.base_tot)) / (cv.n + 4)
    return {
        "vs_position_average": rmse(cv.base_tot) - rmse(cv.pred),
        "vs_old_blend": rmse(old_blend) - rmse(cv.pred),
        "first_gw": origins[0] + 1,
        "last_gw": origins[-1] + 1,
        "player_weeks": len(cv),
    }


def current_expectations(state: SeasonState, origins: Sequence[int] | None = None) -> Expectations | None:
    """Expected FP/G if he plays, P(plays), and expected points for the next gameweek, for every player. None before
    GW4: the model is tuned on weeks that have a week after them, from GW3 on."""
    df = prepared(weekly_rows(state))
    last = int(df.gw.max())
    origins = origins or origins_for(df)
    if not origins:
        return None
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
    return f, prm, last


# ---------------------------------------------------------------- club tests


def club_tests(df: pd.DataFrame, fx: Fixtures, seed: int = 0) -> Row | None:
    """Do clubs and their players move together, and does club form predict player points? None with fewer than two
    origins: the last question is asked of each week with the others."""
    if len(origins_for(df)) < 2:
        return None
    cr = club_results(df, fx)
    P = teammate_residuals(df)
    out = _teammate_correlation(P, np.random.default_rng(seed))
    out["swing"] = _result_swing(P, cr)
    out["persist"] = _club_persistence(df, cr)
    out["club_feat"] = _club_feature_gain(df, fx, cr)
    out["pre_rank_r"] = _preseason_rank_corr(cr)
    out["table"] = (
        cr.groupby("club").agg(P=("pts", "sum"), GF=("GF", "sum"), GA=("GA", "sum")).sort_values("P", ascending=False)
    )
    return out


LINE_GROUPS: Final = (("D+G", ("D", "G")), ("M+F", ("M", "F")))  # keepers and defenders share clean sheets


def teammate_residuals(df: pd.DataFrame) -> pd.DataFrame:
    """Every appearance of a player with four or more, with `res`: his points less his own mean (scaled so the
    deviations are unbiased), the series teammates' same-week correlation is measured on."""
    P = df[df.played == 1].copy()
    P["n"] = P.groupby("pid").fp.transform("size")
    P = P[P.n >= 4]
    P["res"] = (P.fp - P.groupby("pid").fp.transform("mean")) * np.sqrt(P.n / (P.n - 1))
    return P


def teammate_link(df: pd.DataFrame) -> dict[str, float]:
    """{line group: mean same-week correlation between teammates' deviations}, 0.0 for a group with no pairs."""
    P = teammate_residuals(df)
    return {name: pair_corr(P[P.pos.isin(poss)], "team") for name, poss in LINE_GROUPS}


def pair_corr(fr: pd.DataFrame, by: Any) -> float:
    """Mean pairwise correlation of same-week deviations among players grouped by `by` (0.0 without any pair)."""
    num = den = 0.0
    for _, g in fr.groupby([by, "gw"]):
        r = g.res.values
        n = len(r)
        if n < 2:
            continue
        num += (r.sum() ** 2 - (r**2).sum()) / (n * (n - 1))
        den += (r**2).mean()
    return num / den if den else 0.0


def _teammate_correlation(P: pd.DataFrame, rng: np.random.Generator) -> Row:
    """Teammates' same-week deviations (after removing each player's own mean) against a null where the club
    labels are shuffled within each gameweek. {co_<group>: (observed, null mean, null sd)}."""
    out = {}
    for name, poss in LINE_GROUPS:
        sub = P[P.pos.isin(poss)].copy()
        nulls = []
        for _ in range(60):
            sub["fake"] = sub.groupby("gw")["team"].transform(lambda x: rng.permutation(x.values))
            nulls.append(pair_corr(sub, "fake"))
        out["co_" + name] = (pair_corr(sub, "team"), float(np.mean(nulls)), float(np.std(nulls)))
    return out


def _result_swing(P: pd.DataFrame, cr: pd.DataFrame) -> Row:
    """Mean deviation by position when the club wins / loses."""
    m = P.merge(cr[["club", "gw", "pts"]], left_on=["team", "gw"], right_on=["club", "gw"])
    return {
        p: (float(m[(m.pos == p) & (m.pts == 3)].res.mean()), float(m[(m.pos == p) & (m.pts == 0)].res.mean()))
        for p in "DMFG"
    }


_PERSIST_COLUMNS = (
    ("pts", "Points"),
    ("GF", "Goals for"),
    ("GA", "Goals against"),
    ("KP", "Key passes"),
    ("TkW", "Tackles won"),
    ("AER", "Aerials won"),
    ("CLR", "Clearances"),
)


def _club_persistence(df: pd.DataFrame, cr: pd.DataFrame) -> dict[str, tuple[float, float]]:
    """Odd- vs even-gameweek correlation of each club metric, with the Spearman-Brown full-length value."""
    vol = (
        df[df.pos != "G"]
        .groupby(["team", "gw"])[["SOT", "KP", "TkW", "CLR", "AER"]]
        .sum()
        .reset_index()
        .rename(columns={"team": "club"})
    )
    c = cr.merge(vol, on=["club", "gw"])
    pers = {}
    for col, lab in _PERSIST_COLUMNS:
        a = c[c.gw % 2 == 1].groupby("club")[col].mean()
        b = c[c.gw % 2 == 0].groupby("club")[col].mean()
        r = float(np.corrcoef(a, b.reindex(a.index))[0, 1])
        pers[lab] = (r, 2 * r / (1 + r))
    return pers


def _club_feature_records(df: pd.DataFrame, fx: Fixtures, cr: pd.DataFrame) -> pd.DataFrame:
    """One row per (origin week, player) with the next-week miss of the plain model and the own/opponent
    club-form features known at the origin."""
    lg = cr.GF.mean()

    def form(club: str, col: str, t: int) -> float:
        v = cr[(cr.club == club) & (cr.gw <= t)][col].mean()
        return (v * t + lg * 3) / (t + 3) - lg

    recs = []
    for t in origins_for(df):
        f = features(df, t)
        base = base_levels(f)
        nxt = df[(df.gw == t + 1) & (df.played == 1)].set_index("pid").fp
        f = f[f.index.isin(nxt.index)].copy()
        f["y"] = nxt.reindex(f.index)
        f["pred"] = f.apply(
            lambda r, base=base: (
                base.get(r.pos, {}).get("tot", np.nan)
                + r.n / (r.n + 6) * (r.fp_s - base.get(r.pos, {}).get("tot", np.nan))
            ),
            axis=1,
        )
        for _, r in f.iterrows():
            fixture = fx.get(t + 1, {}).get(r.team)
            if not fixture:
                continue
            opp, ha = fixture
            att = r.pos in ("M", "F")
            recs.append(
                {
                    "t": t,
                    "y": r.y - r.pred,
                    "own": form(r.team, "GF" if att else "GA", t),
                    "opp": form(opp, "GA" if att else "GF", t),
                    "home": 1 if ha == "H" else 0,
                    "pos": r.pos,
                }
            )
    return pd.DataFrame(recs)


def _club_feature_gain(df: pd.DataFrame, fx: Fixtures, cr: pd.DataFrame) -> Row:
    """Out of sample (leave one origin week out): per position, (rmse of the plain model's miss, rmse after
    adding own/opponent club form and home advantage)."""
    X = _club_feature_records(df, fx, cr)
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
    return gain


def _preseason_rank_corr(cr: pd.DataFrame) -> float | None:
    """Correlation between a club's pre-season projected rank and its live points; None when unavailable."""
    try:
        pj = loaders.load_projections().groupby("Team").teamRank.first()
    except (OSError, ValueError):
        return None
    pts = cr.groupby("club").pts.sum()
    ranks = pj.reindex(pts.index).dropna()
    if len(ranks) < 3:
        return None
    return float(np.corrcoef(ranks, pts.reindex(ranks.index))[0, 1])
