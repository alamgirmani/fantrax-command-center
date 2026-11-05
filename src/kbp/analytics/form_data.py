"""Weekly per-player rows, club fixtures and reconstructed club results.
player_weeks are CUMULATIVE per export; one game per gameweek; the Opponent
column on export g is the fixture for GW g+1 (GW1 fixtures come from the
pre-season players_2627_live.csv)."""

import json
import re

import pandas as pd

from kbp import gameweek
from kbp.paths import RAW_SEASON, STATE_PATH

CATS = ["G", "KP", "AT", "SOT", "TkW", "Int", "CLR", "AER", "CoS", "ACNC", "DIS", "YC", "RC", "CS", "GAD", "OG"]


def load_state():
    return json.load(open(STATE_PATH))


def weekly_rows(state):
    """one row per player per GW with that week's appearance and points (diff of cumulative)."""
    prev, rows, weeks = {}, [], []
    for wk in state["player_weeks"]:
        g = gameweek.number(wk["label"])
        weeks.append(g)
        for pid, d in wk["stats"].items():
            raw = d.get("raw") or {}
            cur = {"fp": float(d["FPts"]), "gp": float(d["GP"])}
            for c in CATS + ["GA", "Sv", "HCS"]:
                cur[c] = float(raw.get(c, 0) or 0)
            p = prev.get(pid, dict.fromkeys(cur, 0.0))
            r = {"pid": pid, "name": d["name"], "team": d["team"], "pos": d["pos"].split(",")[0], "gw": g}
            for k in cur:
                r[k] = cur[k] - p[k]
            rows.append(r)
            prev[pid] = cur
        # players absent from this export keep their prior cumulative
    df = pd.DataFrame(rows)
    df["played"] = (df["gp"] > 0).astype(int)
    return df


def _opp(s):
    m = re.match(r"(@?)([A-Z]{3})", s or "")
    return (m.group(2), "A" if m.group(1) else "H") if m else (None, None)


def fixtures(state):
    """{gw: {club: (opp, 'H'/'A')}} for GW1..latest+1."""
    fx = {}
    pre = pd.read_csv(RAW_SEASON / "players_2627_live.csv")
    fx[1] = {}
    for _, r in pre.iterrows():
        o, ha = _opp(str(r["Opponent"]))
        if o:
            fx[1][r["Team"]] = (o, ha)
    for wk in state["player_weeks"]:
        g = gameweek.number(wk["label"])
        fx[g + 1] = {}
        for d in wk["stats"].values():
            o, ha = _opp((d.get("raw") or {}).get("Opponent"))
            if o:
                fx[g + 1][d["team"]] = (o, ha)
    return fx


def club_results(df, fx):
    """Per club per GW: opponent, venue, GF, GA, points. GA from the keeper(s) who played
    (GA is cumulative per keeper); GF = opponent GA. Cross-checked against summed player goals."""
    ga = dict(df[df.pos == "G"].groupby(["team", "gw"])["GA"].sum().items())
    out = []
    for w in sorted(df.gw.unique()):
        for club, (opp, ha) in fx.get(w, {}).items():
            gA, gF = ga.get((club, w)), ga.get((opp, w))
            goals_players = df[(df.team == club) & (df.gw == w)]["G"].sum()
            og_opp = df[(df.team == opp) & (df.gw == w)]["OG"].sum()
            out.append(
                {"club": club, "gw": w, "opp": opp, "ha": ha, "GA": gA, "GF": gF, "GF_players": goals_players + og_opp}
            )
    r = pd.DataFrame(out)
    r["pts"] = r.apply(
        lambda x: None if pd.isna(x.GF) or pd.isna(x.GA) else (3 if x.GF > x.GA else 1 if x.GF == x.GA else 0), axis=1
    )
    return r


if __name__ == "__main__":
    s = load_state()
    df = weekly_rows(s)
    fx = fixtures(s)
    cr = club_results(df, fx)
    print(df.shape, cr.shape)
    ok = cr.dropna(subset=["GF", "GA"])
    print("rows with result", len(ok), "GF==sum player goals (+opp OG):", (ok.GF_players == ok.GF).mean().round(3))
    print(cr[cr.gw == 9].head(6))
    print(sorted(fx))
