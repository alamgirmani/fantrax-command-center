"""Edge Lab out-of-sample form tests. They fit the form model many times, so they are slow and sit on a board
of their own (`edge_form`) rather than slowing the quick Edge Lab tests."""

from typing import Any

import numpy as np

from kbp.analytics import form_model as fm
from kbp.analytics.form_data import fixtures, weekly_rows
from kbp.records import Row, SeasonState


def form_windows(state: SeasonState) -> Row | None:
    """Out-of-sample (origins GW3-GW8, each scored on the next gameweek): which summary of a player's games predicts his
    next score?"""
    df = fm.prepared(weekly_rows(state))
    cv = fm.nested_cv(df)
    if cv.empty:
        return None

    def rm(y: Any, p: Any) -> float:
        return float(np.sqrt(((y - p) ** 2).mean()))

    cv["k4"] = (cv.n * cv.fp_s + 4 * cv.prior.fillna(cv.base_tot)) / (cv.n + 4)
    cv["shr"] = cv.base_tot + cv.n / (cv.n + 6) * (cv.fp_s - cv.base_tot)
    defs = [
        ("Position average (ignore the player)", "base_tot"),
        ("Last game only", "fp_l1"),
        ("Last 3 games, raw", "fp_l3"),
        ("Season average, raw", "fp_s"),
        ("Season average pulled toward the position (6 phantom games)", "shr"),
        ("Old blend: season plus pre-season at 4 phantom games", "k4"),
        ("Current model (pre-season + games, repeatable vs event split)", "pred"),
    ]
    rows: list[Row] = []
    for lab, col in defs:
        by_pos = {p: rm(cv[cv.pos == p].y, cv[cv.pos == p][col]) for p in "DMFG"}
        rows.append({"label": lab, "all": rm(cv.y, cv[col]), "pos": by_pos})
    ids = cv.index.unique()
    rng = np.random.default_rng(1)
    gains: list[tuple[float, float]] = []
    for _ in range(300):
        x = cv.loc[rng.choice(ids, len(ids))]
        gains.append((rm(x.y, x.base_tot) - rm(x.y, x.pred), rm(x.y, x.k4) - rm(x.y, x.pred)))
    g = np.array(gains)
    return {
        "rows": rows,
        "n": len(cv),
        "vsBase": (g[:, 0].mean(), *np.percentile(g[:, 0], [2.5, 97.5])),
        "vsOld": (g[:, 1].mean(), *np.percentile(g[:, 1], [2.5, 97.5])),
        "r2": 1 - (rm(cv.y, cv.pred) / rm(cv.y, cv.base_tot)) ** 2,
    }


def form_board(state: SeasonState) -> Row:
    """The out-of-sample tests that fit the form model many times: slow, so a board of their own."""
    df = fm.prepared(weekly_rows(state))
    return {"windows": form_windows(state), "club_form": fm.club_form_gain(df, fixtures(state))}
