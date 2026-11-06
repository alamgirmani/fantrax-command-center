"""Edge Lab primitives shared by the test modules: the league's scoring rulebook, one row per player-week
with the points split into categories, and the small statistics helpers (a correlation that refuses thin or
flat data, split-half rates) the tests are built from."""

import collections
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, TypedDict

import numpy as np

from kbp.paths import SCORING_RULES
from kbp.records import Pid, SeasonState

RULES: dict[str, Any] = json.loads(Path(SCORING_RULES).read_text())


# Categories that are outcomes of rare events rather than repeatable actions.
NOISE_CATS = {"G", "AT", "YC", "RC", "PKM", "OG", "PKS", "GA"}


SEASON_WEEKS = 38


class WeekRow(TypedDict):
    """One player-week with GP > 0: points split by scoring category."""

    pid: Pid
    name: str
    pos: str
    team: str
    gw: int  # zero-based index of the loaded week
    gp: float
    real: float  # FPts actually scored that week
    comps: dict[str, float]  # category -> points reconstructed from the league's own weights


def _f(x: Any) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _weight(pos: str, cat: str, gk: bool) -> float:
    if gk:
        return RULES["GK"]["default"].get(cat, 0)
    return RULES["OF"].get(pos, {}).get(cat, RULES["OF"]["default"].get(cat, 0))


def weekly_rows(state: SeasonState) -> list[WeekRow]:
    """One row per player-week with GP>0: category-level points reconstructed from
    the cumulative category counts and the league's own scoring weights. For
    multi-position players the eligible position that reconciles best to the
    real weekly points is used (the league scores by the position played)."""
    pw = state["player_weeks"]
    rows: list[WeekRow] = []
    for i in range(len(pw)):
        for pid, s in pw[i]["stats"].items():
            prev = pw[i - 1]["stats"].get(pid) if i > 0 else None
            gp = s["GP"] - (prev["GP"] if prev else 0)
            if gp <= 0:
                continue
            a = s["raw"]
            b = prev["raw"] if prev else {}
            real = s["FPts"] - (prev["FPts"] if prev else 0)
            elig = ["G"] if s["pos"] == "G" else (s.get("posEligible") or [s["pos"]])
            best: tuple[float, str, dict[str, float]] | None = None
            for pos in elig:
                gk = pos == "G"
                cats = RULES["GK"]["default"] if gk else RULES["OF"]["default"]
                comps = {c: (_f(a.get(c)) - _f(b.get(c))) * _weight(pos, c, gk) for c in cats}
                err = abs(sum(comps.values()) - real)
                if best is None or err < best[0]:
                    best = (err, pos, comps)
            assert best is not None
            _, pos, comps = best
            rows.append(
                {
                    "pid": pid,
                    "name": s["name"],
                    "pos": pos,
                    "team": s["team"],
                    "gw": i,
                    "gp": gp,
                    "real": real,
                    "comps": comps,
                }
            )
    return rows


def corr(x: Sequence[float], y: Sequence[float]) -> float | None:
    """Pearson correlation, or None for fewer than 8 points or a series with no spread."""
    xa, ya = np.asarray(x, float), np.asarray(y, float)
    if len(xa) < 8 or xa.std() == 0 or ya.std() == 0:
        return None
    return float(np.corrcoef(xa, ya)[0, 1])


def odd_even_rates(
    bp: Mapping[Pid, Sequence[WeekRow]], posn: str, fn: Callable[[WeekRow], float], min_gp: float
) -> tuple[list[float], list[float]]:
    """Per-game rate of fn over odd and over even gameweeks, for each player at the position with at least
    min_gp games in both halves: the paired series a split-half reliability is computed from."""
    xs: list[float] = []
    ys: list[float] = []
    for rs in bp.values():
        if rs[0]["pos"] != posn:
            continue
        odd = [r for r in rs if r["gw"] % 2 == 1]
        even = [r for r in rs if r["gw"] % 2 == 0]
        go, ge = sum(r["gp"] for r in odd), sum(r["gp"] for r in even)
        if go < min_gp or ge < min_gp:
            continue
        xs.append(sum(fn(r) for r in odd) / go)
        ys.append(sum(fn(r) for r in even) / ge)
    return xs, ys


def by_player(rows: Sequence[WeekRow]) -> dict[Pid, list[WeekRow]]:
    bp: dict[Pid, list[WeekRow]] = collections.defaultdict(list)
    for r in rows:
        bp[r["pid"]].append(r)
    return bp


# --------------------------------------------------------------------------
def player_week_table(state: SeasonState) -> dict[Pid, dict[int, tuple[float, float, str]]]:
    pw = state["player_weeks"]
    t: dict[Pid, dict[int, tuple[float, float, str]]] = {}
    for i in range(len(pw)):
        for pid, s in pw[i]["stats"].items():
            prev = pw[i - 1]["stats"].get(pid) if i > 0 else None
            t.setdefault(pid, {})[i] = (
                s["GP"] - (prev["GP"] if prev else 0),
                s["FPts"] - (prev["FPts"] if prev else 0),
                s["pos"],
            )
    return t
