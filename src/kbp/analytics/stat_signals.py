"""What a player's stat categories say about his next weeks, beyond his points. Rebuilt on every pull.

Volume repeats and conversion does not: across 2024-25, 2025-26 and this season, a player's key passes, crosses,
interceptions, clearances and aerials a game held their rank from one season (or half-season) to the next far better
than his points did, and his goals and assists a game far worse (docs/research/scripts/stat_signals.py). So:

- **Stats say**: next weeks' points a game from every category rate, a ridge fit (standardised rates, RIDGE) of a
  season's points a game on the season before's category rates, position and points a game. Fitted on the last
  two finished seasons; applied to this season's rates to date.
- **Hot finisher**: in the top third for shots on target a game and the top third for goals per shot on target.
  **Cold finisher**: the same shots, the bottom third for goals per shot.
- **Creating without assists**: the top third for key passes a game, the bottom third for assists per key pass.

Each pull also tests the signals on this season: flagged from the stats to its middle week, against the points a
game each player then scored to the latest week."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np
from scipy import stats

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
MIN_NOW: Final = 5  # games to date a player needs to be listed or flagged
MIN_HALF: Final = 4  # games in each half of this season for the test
SHOWN: Final = 12  # players listed each way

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


def _ratio(num: float, den: float) -> float:
    return num / den if den else 0.0


FLAGS: Final = ("hot finisher", "cold finisher", "creating without assists")


def _top_third(r: Mapping[str, Mapping[str, float]], key: str) -> list[str]:
    """The players in the top third for `key` a game (and above zero)."""
    cut = np.quantile([v[key] for v in r.values()], 2 / 3)
    return [pid for pid, v in r.items() if v[key] >= cut and v[key] > 0]


def _finishing(pool: Lines, shooters: Sequence[str]) -> dict[str, str]:
    """Hot or cold finisher, by goals per shot on target among the shooters."""
    conv = {pid: _ratio(pool[pid]["G"], pool[pid]["SOT"]) for pid in shooters}
    if not conv:
        return {}
    lo, hi = np.quantile(list(conv.values()), [1 / 3, 2 / 3])
    return {pid: FLAGS[0] if c >= hi else FLAGS[1] for pid, c in conv.items() if c >= hi or c <= lo}


def _creating(pool: Lines, creators: Sequence[str]) -> list[str]:
    """The creators in the bottom third for assists per key pass."""
    assist = {pid: _ratio(pool[pid]["AT"], pool[pid]["KP"]) for pid in creators}
    if not assist:
        return []
    lo = np.quantile(list(assist.values()), 1 / 3)
    return [pid for pid, a in assist.items() if a <= lo]


def flags(players: Lines) -> dict[str, list[str]]:
    """{pid: flags} for outfielders with MIN_NOW games: hot or cold finisher, creating without assists."""
    pool = {pid: p for pid, p in players.items() if p["pos"] != "G" and p["gp"] >= MIN_NOW}
    if len(pool) < 9:
        return {}
    r = {pid: rates(p) for pid, p in pool.items()}
    out: dict[str, list[str]] = {pid: [f] for pid, f in _finishing(pool, _top_third(r, "SOT")).items()}
    for pid in _creating(pool, _top_third(r, "KP")):
        out.setdefault(pid, []).append(FLAGS[2])
    return out


def _half(first: Lines, last: Lines) -> dict[str, dict[str, Any]]:
    """This season after the middle week: each player's totals over the second half."""
    out = {}
    for pid, q in last.items():
        p = first.get(pid)
        if p and q["pos"] != "G":
            out[pid] = {
                "pos": q["pos"],
                **{k: float(q.get(k) or 0) - float(p.get(k) or 0) for k in (*CATS, "pts", "gp")},
            }
    return out


def _mean(xs: Sequence[float]) -> float | None:
    return round(float(np.mean(xs)), 2) if xs else None


def _p(a: Sequence[float], b: Sequence[float]) -> float | None:
    return round(float(stats.mannwhitneyu(a, b).pvalue), 3) if len(a) >= 3 and len(b) >= 3 else None


def _gap(model: Row, p: Mapping[str, Any]) -> float:
    points, stats_ = say(model, p)
    return stats_ - points


def _changes(first: Lines, last: Lines) -> dict[str, float]:
    """The change in points a game from the first half of the season to the second, for players with MIN_HALF games
    in each."""
    second = _half(first, last)
    ok = [pid for pid, q in second.items() if q["gp"] >= MIN_HALF and first[pid]["gp"] >= MIN_HALF]
    return {
        pid: second[pid]["pts"] / second[pid]["gp"] - float(first[pid]["pts"]) / float(first[pid]["gp"]) for pid in ok
    }


def _fifths(change: Mapping[str, float], gap: Mapping[str, float]) -> tuple[list[float], list[float]]:
    """The changes of the fifth the stats rate most above their points, and of the fifth most below."""
    lo, hi = np.quantile(list(gap.values()), [0.2, 0.8])
    return [change[p] for p in change if gap[p] >= hi], [change[p] for p in change if gap[p] <= lo]


def _groups(change: Mapping[str, float], fl: Mapping[str, list[str]]) -> dict[str, list[float]]:
    return {name: [change[p] for p in change if name in fl.get(p, [])] for name in FLAGS}


def test(model: Row, first: Lines, last: Lines) -> Row | None:
    """The signals flagged at the middle week against the change in points a game after it."""
    change = _changes(first, last)
    if len(change) < 30:
        return None
    up, down = _fifths(change, {pid: _gap(model, first[pid]) for pid in change})
    group = _groups(change, flags({pid: first[pid] for pid in change}))
    return {
        "n": len(change),
        "up": _mean(up),
        "down": _mean(down),
        "p": _p(up, down),
        "all": _mean(list(change.values())),
        "flags": {name: {"n": len(v), "change": _mean(v)} for name, v in group.items()},
        "finishing_p": _p(group[FLAGS[0]], group[FLAGS[1]]),
    }


def _listed(
    model: Row, players: Lines, names: Mapping[Any, Mapping[str, Any]], fl: Mapping[str, list[str]]
) -> list[Row]:
    out = []
    for pid, p in players.items():
        if p["pos"] == "G" or p["gp"] < MIN_NOW:
            continue
        points, s = say(model, p)
        info = names.get(pid, {})
        out.append(
            {
                "pid": pid,
                "name": info.get("name") or pid,
                "team": info.get("team") or "",
                "pos": p["pos"],
                "owner": info.get("owner") or "",
                "gp": p["gp"],
                "now": round(float(p["pts"]) / float(p["gp"]), 2),
                "points_say": round(points, 2),
                "stats_say": round(s, 2),
                "gap": round(s - points, 2),
                "flags": fl.get(pid, []),
            }
        )
    return out


def board(
    past: Sequence[Lines], first: Lines, last: Lines, middle: str, names: Mapping[Any, Mapping[str, Any]]
) -> Row | None:
    """The stat signals: the fit (on the last two finished seasons), this season's test at its middle week, and the
    players whose stats say most above and below their points. `past` is the finished seasons, oldest first."""
    model = fit(past[-2], past[-1]) if len(past) >= 2 else None
    if model is None:
        return None
    fl = flags(last)
    rows = _listed(model, last, names, fl)
    return {
        "fit_n": model["n"],
        "test": test(model, first, last),
        "middle": middle,
        "up": sorted((r for r in rows if r["gap"] > 0), key=lambda r: -r["gap"])[:SHOWN],
        "down": sorted((r for r in rows if r["gap"] < 0), key=lambda r: r["gap"])[:SHOWN],
        "flag_counts": {
            name: sum(name in f for f in fl.values())
            for name in ("hot finisher", "cold finisher", "creating without assists")
        },
    }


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
