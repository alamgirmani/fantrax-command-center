"""Weekly per-player rows, club fixtures and reconstructed club results.
player_weeks are CUMULATIVE per export; one game per gameweek; the Opponent
column on export g is the fixture for GW g+1 (GW1 fixtures come from the
pre-season players_<code>_live.csv)."""

import re
from typing import Any

import pandas as pd

from kbp import gameweek
from kbp.domain import rules
from kbp.ingest import loaders
from kbp.records import SeasonState

type Fixtures = dict[int, dict[str, tuple[str, str]]]  # gameweek -> club -> (opponent, 'H' | 'A')

CATS = ["G", "KP", "AT", "SOT", "TkW", "Int", "CLR", "AER", "CoS", "ACNC", "DIS", "YC", "RC", "CS", "GAD", "OG"]


def weekly_rows(state: SeasonState) -> pd.DataFrame:
    """one row per player per GW with that week's appearance and points (diff of cumulative)."""
    prev: dict[str, dict[str, float]] = {}
    rows: list[dict[str, Any]] = []
    weeks: list[int | None] = []
    for wk in rules.consecutive_weeks(state["player_weeks"]):
        g = gameweek.number(wk["label"])
        weeks.append(g)
        for pid, d in wk["stats"].items():
            raw = d.get("raw") or {}
            cur = {"fp": float(d["FPts"]), "gp": float(d["GP"])}
            for c in (*CATS, "GA", "Sv", "HCS"):
                cur[c] = float(raw.get(c, 0) or 0)
            p = prev.get(pid, dict.fromkeys(cur, 0.0))
            r: dict[str, Any] = {
                "pid": pid,
                "name": d["name"],
                "team": d["team"],
                "pos": d["pos"].split(",")[0],
                "gw": g,
            }
            for k in cur:
                r[k] = cur[k] - p[k]
            rows.append(r)
            prev[pid] = cur
        # players absent from this export keep their prior cumulative
    df = pd.DataFrame(rows)
    df["played"] = (df["gp"] > 0).astype(int)
    return df


def _opp(s: str | None) -> tuple[str | None, str | None]:
    m = re.match(r"(@?)([A-Z]{3})", s or "")
    return (m.group(2), "A" if m.group(1) else "H") if m else (None, None)


_PLAYED = re.compile(r"^([A-Z]{3}) \d+<br/>@([A-Z]{3}) \d+")


def _fixture(team: str, s: str | None) -> tuple[int, str | None, str | None]:
    """(gameweeks ahead of the export, opponent, 'H'/'A') for a club from the export's Opponent text. An export
    taken before a gameweek names the coming fixture ("@BOU Wed 9:15PM": one ahead); one taken after it shows the
    result ("BRF 0<br/>@BHA 2 F": away side first, the week just played, none ahead)."""
    if m := _PLAYED.match(s or ""):
        away, home = m.groups()
        return 0, *{home: (away, "H"), away: (home, "A")}.get(team, (None, None))
    return 1, *_opp(s)


def fixtures(state: SeasonState) -> Fixtures:
    """{gw: {club: (opp, 'H'/'A')}} for GW1..latest+1, from whichever of the two Opponent formats each export used."""
    fx: Fixtures = {}
    pre = loaders.load_live_fixtures_table()
    fx[1] = {}
    for _, r in pre.iterrows():
        o, ha = _opp(str(r["Opponent"]))
        if o and ha:
            fx[1][r["Team"]] = (o, ha)
    for wk in rules.consecutive_weeks(state["player_weeks"]):
        g = gameweek.number(wk["label"])
        assert g is not None, wk["label"]
        for d in wk["stats"].values():
            ahead, o, ha = _fixture(d["team"], (d.get("raw") or {}).get("Opponent"))
            if o and ha:
                fx.setdefault(g + ahead, {})[d["team"]] = (o, ha)
        fx.setdefault(g + 1, {})
    return fx


def club_results(df: pd.DataFrame, fx: Fixtures) -> pd.DataFrame:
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
