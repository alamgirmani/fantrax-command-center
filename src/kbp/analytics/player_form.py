"""Form against the season rate: is a player's run real? Rebuilt on every pull from the weekly stats.

Every gameweek's export is cumulative, so each player's points and games over any stretch of weeks are the difference
of two exports. For every week t of this season that has FORM weeks behind it and AHEAD weeks after it, each player
with enough games gives one case: his rate over the season to t, over the last FORM weeks to t, last season's rate
(this season's scoring rules, kbp.ingest.loaders.load_season_lines), and the rate he went on to score over the next
AHEAD weeks. A least-squares fit on those cases says how much of a hot or cold run carried on, and the same fit
gives every player's expected rate now.

What it found (docs/research/scripts/player_form.py): through GW14 of 2026-27, players running at least 3 points a
game above their season rate (4.3 on average) scored 0.1 above it over the next four weeks; the season rate alone
predicted the next four weeks better than the last four alone, and last season's rate still carried more weight
than this season's. The card shows the runs and what the fit expects of them."""

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final

import numpy as np

from kbp.ingest.fantrax_api import manager_of
from kbp.league import League
from kbp.records import Row

FORM: Final = 4  # weeks in a run
AHEAD: Final = 4  # weeks a run is tested against
FIRST: Final = 6  # the earliest week a case is taken at
MIN_GP: Final = 5  # games to date a case or a listed player needs
MIN_WINDOW_GP: Final = 3  # games in each of the run and the weeks after it
HOT: Final = 3.0  # points a game above or below the season rate that make a run
SHOWN: Final = 12  # runs listed each way

type Weeks = Sequence[Mapping[Any, Any]]  # each gameweek's cumulative stats, {pid: {FPts, GP, ...}}


def _span(weeks: Weeks, pid: str, a: int, b: int) -> tuple[float, float] | None:
    """(points, games) over weeks a+1..b; None when the player is missing from either export."""
    end = weeks[b - 1].get(pid)
    start = weeks[a - 1].get(pid) if a > 0 else {"FPts": 0.0, "GP": 0.0}
    if end is None or start is None:
        return None
    return float(end["FPts"]) - float(start["FPts"]), float(end["GP"]) - float(start["GP"])


def _rate(span: tuple[float, float] | None, games: float) -> float | None:
    return span[0] / span[1] if span and span[1] >= games else None


def _case(weeks: Weeks, pid: str, t: int, last: Mapping[str, float]) -> Row | None:
    season = _rate(_span(weeks, pid, 0, t), MIN_GP)
    form = _rate(_span(weeks, pid, t - FORM, t), MIN_WINDOW_GP)
    nxt = _rate(_span(weeks, pid, t, t + AHEAD), MIN_WINDOW_GP)
    if season is None or form is None or nxt is None:
        return None
    return {"t": t, "season": season, "form": form, "next": nxt, "last": last.get(pid)}


def cases(weeks: Weeks, last: Mapping[str, float]) -> list[Row]:
    """Every (player, week) with a run behind it and the weeks after it played."""
    return [
        c
        for t in range(FIRST, len(weeks) - AHEAD + 1)
        for pid in weeks[t - 1]
        if (c := _case(weeks, pid, t, last)) is not None
    ]


def _design(rows: Sequence[Row], with_last: bool) -> np.ndarray:
    cols = [
        np.ones(len(rows)),
        np.array([r["season"] for r in rows]),
        np.array([r["form"] - r["season"] for r in rows]),
    ]
    if with_last:
        cols.append(np.array([r["last"] for r in rows], float))
    return np.column_stack(cols)


def fit(rows: Sequence[Row]) -> Row | None:
    """{base: [intercept, season, form gap], prior: [..., last season] or None}: the next-weeks rate as a blend."""
    if len(rows) < 30:
        return None
    y = np.array([r["next"] for r in rows])
    base = np.linalg.lstsq(_design(rows, False), y, rcond=None)[0]
    known = [r for r in rows if r["last"] is not None]
    prior = None
    if len(known) >= 30:
        prior = np.linalg.lstsq(_design(known, True), np.array([r["next"] for r in known]), rcond=None)[0].tolist()
    return {"base": base.tolist(), "prior": prior}


def expect(coef: Row, season: float, form: float, last: float | None) -> float:
    """The fit's expected rate for the weeks ahead."""
    if last is not None and coef["prior"]:
        b = coef["prior"]
        return b[0] + b[1] * season + b[2] * (form - season) + b[3] * last
    b = coef["base"]
    return b[0] + b[1] * season + b[2] * (form - season)


def _runs(rows: Sequence[Row], sign: int) -> Row | None:
    """How runs of one direction went: count, the average gap, and the average next-weeks rate against the season."""
    picked = [r for r in rows if sign * (r["form"] - r["season"]) >= HOT]
    if not picked:
        return None
    return {
        "n": len(picked),
        "gap": round(float(np.mean([r["form"] - r["season"] for r in picked])), 2),
        "after": round(float(np.mean([r["next"] - r["season"] for r in picked])), 2),
    }


def _rmse(train: Sequence[Row], test: Sequence[Row], features: Callable[[Sequence[Row]], np.ndarray]) -> float:
    b = np.linalg.lstsq(features(train), np.array([r["next"] for r in train]), rcond=None)[0]
    miss = features(test) @ b - np.array([r["next"] for r in test])
    return round(float(np.sqrt(np.mean(miss**2))), 2)


def _season_only(rows: Sequence[Row]) -> np.ndarray:
    return _design(rows, False)[:, :2]


def _form_only(rows: Sequence[Row]) -> np.ndarray:
    return np.column_stack([np.ones(len(rows)), np.array([r["form"] for r in rows])])


def _both(rows: Sequence[Row]) -> np.ndarray:
    return _design(rows, False)


def _holdout(rows: Sequence[Row]) -> Row | None:
    """Root mean square miss on the later half of the weeks, fitted on the earlier half: season rate alone, the last
    FORM weeks alone, and both."""
    weeks = sorted({r["t"] for r in rows})
    cut = weeks[max(len(weeks) // 2 - 1, 0)]
    train, test = [r for r in rows if r["t"] <= cut], [r for r in rows if r["t"] > cut]
    if len(train) < 30 or not test:
        return None
    return {
        "fit_through": cut,
        "tested": f"GW{min(r['t'] for r in test)}-GW{weeks[-1]}",
        **{
            name: _rmse(train, test, f) for name, f in (("season", _season_only), ("form", _form_only), ("both", _both))
        },
    }


def owner(st: Mapping[str, Any]) -> str:
    """Who held a player when the weekly export was taken: its short team code, or "wire"."""
    raw = str((st.get("raw") or {}).get("Status") or "")
    return "wire" if raw.startswith(("W", "FA")) else raw


def owners(snapshot: Mapping[str, Any] | None, lg: League) -> dict[str, str] | None:
    """{player id: manager} from the newest roster pull (loaders.load_wire_snapshot), or None without one. The
    weekly export is days old by the time waivers clear; the daily pull is not."""
    if not snapshot:
        return None
    return {i["id"]: manager_of(k, team, lg) for k, team in snapshot["rosters"].items() for i in team["rosterItems"]}


def reown(rows: Sequence[Row], held: Mapping[str, str] | None) -> None:
    """Set each row's owner from the newest roster pull (anyone on no roster is "wire"); keep the export's without
    one."""
    if held is not None:
        for r in rows:
            r["owner"] = held.get(r["pid"], "wire")


def _now(weeks: Weeks, pid: str, st: Mapping[str, Any], coef: Row, last: Mapping[str, float]) -> Row | None:
    n = len(weeks)
    season = _rate(_span(weeks, pid, 0, n), MIN_GP)
    form = _rate(_span(weeks, pid, n - FORM, n), MIN_WINDOW_GP)
    if season is None or form is None:
        return None
    prev = last.get(pid)
    return {
        "pid": pid,
        "name": st.get("name") or pid,
        "team": st.get("team") or "",
        "pos": st.get("pos") or "",
        "owner": owner(st),
        "gp": float(st["GP"]),
        "season": round(season, 2),
        "form": round(form, 2),
        "gap": round(form - season, 2),
        "last": round(prev, 2) if prev is not None else None,
        "expected": round(expect(coef, season, form, prev), 2),
    }


def current(weeks: Weeks, coef: Row, last: Mapping[str, float]) -> list[Row]:
    """Every player with enough games now, with his run and what the fit expects of him."""
    return [r for pid, st in weeks[-1].items() if (r := _now(weeks, pid, st, coef, last)) is not None]


def _rounded(v: Sequence[float] | None) -> list[float] | None:
    return [round(x, 3) for x in v] if v else None


def _listed(now: Sequence[Row]) -> Row:
    """The players running hot and cold now, the biggest runs first."""
    return {
        "hot_now": sorted((r for r in now if r["gap"] >= HOT), key=lambda r: -r["gap"])[:SHOWN],
        "cold_now": sorted((r for r in now if r["gap"] <= -HOT), key=lambda r: r["gap"])[:SHOWN],
    }


def board(weeks: Weeks, last_season: Mapping[str, Row], labels: Sequence[str]) -> Row | None:
    """The form board, or None before there are enough weeks to test a run against the weeks after it."""
    last = {pid: r["pts"] / r["gp"] for pid, r in last_season.items() if r.get("gp", 0) >= 10}
    rows = cases(weeks, last)
    coef = fit(rows)
    if coef is None:
        return None
    return {
        "through": labels[-1] if labels else f"GW{len(weeks)}",
        "cases": len(rows),
        "weeks": [rows[0]["t"], rows[-1]["t"]],
        "form_weeks": FORM,
        "ahead": AHEAD,
        "hot_gap": HOT,
        "coef": {"base": _rounded(coef["base"]), "prior": _rounded(coef["prior"])},
        "hot": _runs(rows, 1),
        "cold": _runs(rows, -1),
        "holdout": _holdout(rows),
        **_listed(current(weeks, coef, last)),
    }
