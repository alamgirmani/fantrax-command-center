"""What a player's stat categories say about his next weeks, beyond his points. Rebuilt on every pull.

Volume repeats and conversion does not: across 2024-25, 2025-26 and this season, a player's key passes, crosses,
interceptions, clearances and aerials a game held their rank from one season (or half-season) to the next far better
than his points did, and his goals and assists a game far worse (docs/research/scripts/stat_signals.py). So:

- **Stats say**: next weeks' points a game from every category rate, a ridge fit (standardised rates, RIDGE) of a
  season's points a game on the season before's category rates, position and points a game. Fitted on the last
  two finished seasons; applied to this season's rates to date.
- **Points say**: the same from his points a game and position alone.

How far the two lie apart is one of the signs of kbp.analytics.outlook, which tests it on every build."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np

from kbp.records import Row

CATS: Final = (
    "G",
    "KP",
    "AT",
    "SOT",
    "TkW",
    "TLM",
    "DIS",
    "YC",
    "ACNC",
    "Int",
    "CLR",
    "CoS",
    "AER",
    "BCM",
    "GAD",
    "CS",
)
RIDGE: Final = 10.0  # ridge penalty on the standardised rates
MIN_GP: Final = 15  # games in each finished season a player needs to be fitted on

type Lines = Mapping[str, Mapping[str, Any]]  # pid -> {pos, gp, pts, <category totals>}


def rates(p: Mapping[str, Any]) -> dict[str, float]:
    """Points and every category a game."""
    gp = float(p["gp"])
    return {k: float(p.get(k) or 0.0) / gp for k in (*CATS, "pts")}


def _row(p: Mapping[str, Any], cats: Sequence[str]) -> list[float]:
    r = rates(p)
    return [r["pts"], float(p["pos"] == "D"), float(p["pos"] == "F"), *(r[k] for k in cats)]


def _ridge(x: np.ndarray, y: np.ndarray, penalty: float) -> Row:
    mu, sd = x.mean(0), x.std(0) + 1e-9
    z = np.column_stack([np.ones(len(x)), (x - mu) / sd])
    pen = np.eye(z.shape[1]) * np.sqrt(penalty)
    pen[0, 0] = 0.0  # the intercept is not penalised
    beta = np.linalg.lstsq(np.vstack([z, pen]), np.concatenate([y, np.zeros(z.shape[1])]), rcond=None)[0]
    return {"beta": beta.tolist(), "mu": mu.tolist(), "sd": sd.tolist()}


def _pair(before: Lines, after: Lines) -> list[str]:
    return [
        pid
        for pid, q in after.items()
        if q["pos"] != "G" and q["gp"] >= MIN_GP and before.get(pid, {}).get("gp", 0) >= MIN_GP
    ]


def fit(before: Lines, after: Lines) -> Row | None:
    """Two fits of `after`'s points a game on `before`'s, for outfielders with MIN_GP games in both: from points a
    game and position alone ("points say"), and from those plus every category, ridge-penalised ("stats say")."""
    both = _pair(before, after)
    if len(both) < 50:
        return None
    y = np.array([float(after[pid]["pts"]) / float(after[pid]["gp"]) for pid in both])
    return {
        "points": _ridge(np.array([_row(before[pid], ()) for pid in both]), y, 0.0),
        "stats": _ridge(np.array([_row(before[pid], CATS) for pid in both]), y, RIDGE),
        "n": len(both),
    }


def _apply(m: Row, row: list[float]) -> float:
    z = (np.array(row) - np.array(m["mu"])) / np.array(m["sd"])
    return float(m["beta"][0] + z @ np.array(m["beta"][1:]))


def say(model: Row, p: Mapping[str, Any]) -> tuple[float, float]:
    """(points say, stats say): each fit's points a game for a player's rates."""
    return _apply(model["points"], _row(p, ())), _apply(model["stats"], _row(p, CATS))


def snapshot(stats_now: Mapping[Any, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """A cumulative weekly export (the state's player_weeks stats) as {pid: {pos, gp, pts, <category totals>}}."""
    return {
        str(pid): {
            "pos": st.get("pos") or "M",
            "gp": float(st.get("GP") or 0),
            "pts": float(st.get("FPts") or 0),
            **{k: float((st.get("raw") or {}).get(k) or 0) for k in CATS},
        }
        for pid, st in stats_now.items()
    }
