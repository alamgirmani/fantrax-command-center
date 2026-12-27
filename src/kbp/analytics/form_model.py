"""The points to expect of every player next gameweek: what he should give if he plays, times the chance that he plays.

  points if he plays   the rate of the player forecast (kbp.analytics.player_rates): this season, a quarter of each
                       season back and four games of his position's average
  chance he plays      half how often players with as many appearances in the last three gameweeks played the next one,
                       half the share of the weeks the player forecast gives him
  expected             the one times the other

Until 0.8.0 the points came from a model of their own, tuned on this season (repeatable points and events apart, with
the pre-season projection for a prior). The forecast's rate, which has nothing to tune, told the next week better in 12
of the 13 weeks it could be tried on (a typical miss of 6.44 points against 6.48, position averages 6.83), and one rate
for every page ends their disagreeing. Half of each chance told who would play better than either in 10 of 13 weeks.
Keepers get the average keeper: their own record has not told their next week clearly better.

`as_it_stood` gives every number as it was after a past gameweek, so the tests on past weeks ask the same model."""

from collections.abc import Iterable, Mapping
from typing import Any, Final

import numpy as np
import pandas as pd

from kbp.analytics import player_rates
from kbp.analytics.form_data import Fixtures, club_results, weekly_rows
from kbp.analytics.player_rates import Past, Weeks
from kbp.ingest import loaders
from kbp.records import SeasonState

FIRST: Final = 3  # the first gameweek a forecast is tested from: enough games to have a form
LATELY: Final = 3  # gameweeks whose appearances tell who plays the next one
AVERAGED: Final = 3  # games before a player counts towards his position's average

type Expectations = tuple[pd.DataFrame, int]  # (the players, the last gameweek they were told from)


def features(df: pd.DataFrame, t: int) -> pd.DataFrame:
    """One row per player with an appearance through gameweek t, from the weeks to t only: his games `n`, his average
    over them, the last three and the last one, and his appearances in the last three gameweeks (`app3`)."""
    known = df[df.gw <= t].sort_values("gw")
    games = known[known.played == 1].groupby("pid")
    lately = known[known.played == 1].groupby("pid").tail(LATELY).groupby("pid")
    f = pd.DataFrame(
        {
            "name": games.name.first(),
            "pos": games.pos.first(),
            "n": games.size(),
            "fp_s": games.fp.mean(),
            "fp_l3": lately.fp.mean(),
            "fp_l1": games.fp.last(),
        }
    )
    # his club at gameweek t, even when he has not played for it yet: transfers happen mid-season
    f["team"] = known.groupby("pid").team.last().reindex(f.index)
    f["app3"] = known.groupby("pid").tail(LATELY).groupby("pid").played.sum().reindex(f.index)
    return f


def base_levels(f: pd.DataFrame) -> dict[str, float]:
    """{position: the average points a game of its players}."""
    return {str(p): float(x.fp_s.mean()) for p, x in f[f.n >= AVERAGED].groupby("pos")}


def origins_for(df: pd.DataFrame) -> range:
    """The gameweeks to forecast from: FIRST to the last one with a next week to score against, so the test window
    grows with the season."""
    return range(FIRST, int(df.gw.max()))


def p_play_table(df: pd.DataFrame, origins: Iterable[int] | None = None) -> dict[int, float]:
    """{appearances in the last three weeks: share of such players who played the week after}, over every origin.
    Three weeks is tested (docs/research/scripts/windows.py, out of sample on GW5-13): two and three tie, both well
    ahead of one week, four to six, or the season's share of weeks played."""
    rec = []
    for t in origins_for(df) if origins is None else origins:
        a = df[df.gw <= t].groupby("pid").agg(app3=("played", lambda x: x.tail(LATELY).sum()), n=("played", "size"))
        nx = df[df.gw == t + 1].set_index("pid").played
        a = a[a.index.isin(nx.index) & (a.n >= LATELY)]
        a["y"] = nx.reindex(a.index)
        rec.append(a)
    return pd.concat(rec).groupby("app3").y.mean().to_dict()


def as_it_stood(df: pd.DataFrame, w: Weeks, t: int, past: Past, chance: Mapping[int, float]) -> pd.DataFrame:
    """Every player with an appearance through gameweek `t`, with `exp_play`, `p_play` and `exp_week` for the next one,
    from the weeks to `t` only. `chance` is `p_play_table` of weeks before it."""
    f = features(df, t)
    f["exp_play"] = pd.Series(player_rates.rate(w, t, past), index=w.pids).reindex(f.index)
    keepers = f.pos == "G"
    f.loc[keepers, "exp_play"] = base_levels(f).get("G", np.nan)
    share = pd.Series(player_rates.share(w, t, past), index=w.pids).reindex(f.index)
    f["p_play"] = (f.app3.map(lambda a: chance.get(int(a), 0.0)) + share) / 2
    f["exp_week"] = f.exp_play * f.p_play
    return f


def current_expectations(state: SeasonState, past: Past | None = None) -> Expectations | None:
    """Points if he plays, the chance he plays and expected points for the next gameweek, for every player. None before
    GW4: who plays is learned from weeks that have a week after them, from GW3 on. `past` is the finished seasons."""
    df = weekly_rows(state)
    if not origins_for(df):
        return None
    w = Weeks(df)
    return as_it_stood(df, w, w.last, loaders.past_lines() if past is None else past, p_play_table(df)), w.last


def tested(df: pd.DataFrame, past: Past) -> pd.DataFrame:
    """Every player-week from GW4 on: what each way of reading his games said the week before (`base_tot` his position's
    average, `exp_play` this model), and `y`, what he gave. Empty before there is one."""
    w, out = Weeks(df), []
    for t in origins_for(df):
        f = as_it_stood(df, w, t, past, {})
        f["base_tot"] = f.pos.map(base_levels(f))
        after = df[(df.gw == t + 1) & (df.played == 1)].set_index("pid").fp
        f["y"] = after.reindex(f.index)
        out.append(f[f.y.notna() & f.base_tot.notna()].assign(t=t))
    return pd.concat(out) if out else pd.DataFrame()


# ---------------------------------------------------------------- club tests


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
            lambda r, base=base: base.get(r.pos, np.nan) + r.n / (r.n + 6) * (r.fp_s - base.get(r.pos, np.nan)),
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


def club_form_gain(df: pd.DataFrame, fx: Fixtures) -> dict[str, tuple[float, float]] | None:
    """Out of sample (leave one origin week out): per position, (rmse of the plain model's miss, rmse after
    adding own/opponent club form and home advantage). None with fewer than two origins: each week is asked of the
    others."""
    if len(origins_for(df)) < 2:
        return None
    X = _club_feature_records(df, fx, club_results(df, fx))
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
