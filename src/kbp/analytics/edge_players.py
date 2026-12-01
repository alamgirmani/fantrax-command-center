"""Edge Lab player-level tests: does last week's score carry information beyond the season average, do a
manager's waiver adds beat matched free agents, and do clean sheets and goals against persist."""

import collections
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from kbp import gameweek
from kbp.analytics.edge_core import WeekRow, by_player, corr, odd_even_rates, player_week_table
from kbp.domain import rules
from kbp.records import ClaimPair, Pid, Row, SeasonState

_RECENCY_BUCKETS = (
    (-99, 0, "blank (0 or less)"),
    (0, 5, "0-5"),
    (5, 10, "5-10"),
    (10, 15, "10-15"),
    (15, 20, "15-20"),
    (20, 99, "20+"),
)


def _recency_sample(
    d: Mapping[int, tuple[float, float, str]], w: int
) -> tuple[tuple[float, float], float, float] | None:
    """(season average before week w and week w's score per game, games next week, points next week) for a player
    who played in week w and had at least two games before it; None otherwise."""
    if d.get(w, (0, 0, ""))[0] < 1:
        return None
    earlier = [(d[k][0], d[k][1]) for k in range(0, w) if k in d]
    ge = sum(a for a, b in earlier)
    if ge < 2:
        return None
    nx = d.get(w + 1)
    return (sum(b for a, b in earlier) / ge, d[w][1] / d[w][0]), (nx[0] if nx else 0), (nx[1] if nx else 0.0)


def _recency_samples(state: SeasonState) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """One sample per (player, week t) with >=2 prior games: season average, week-t score per game,
    next week's games and points. Returns (X[avg, last], games_next, points_next, player_ids)."""
    t = player_week_table(state)
    n_weeks = len(rules.consecutive_weeks(state["player_weeks"]))
    X, gpn, ptn, ids = [], [], [], []
    for pid, d in t.items():
        for w in range(3, n_weeks - 1):
            if (sample := _recency_sample(d, w)) is not None:
                X.append(sample[0])
                gpn.append(sample[1])
                ptn.append(sample[2])
                ids.append(pid)
    return np.array(X), np.array(gpn), np.array(ptn), np.array(ids)


def _recency_buckets(X: np.ndarray, gpn: np.ndarray, ptn: np.ndarray) -> list[Row]:
    """Next-week outcome by this week's score bucket."""
    played = gpn > 0
    rows = []
    for lo, hi, label in _RECENCY_BUCKETS:
        s = (X[:, 1] > lo) & (X[:, 1] <= hi)
        mm = s & played
        if s.sum() < 15 or mm.sum() < 10:
            continue
        rows.append(
            {
                "bucket": label,
                "n": int(s.sum()),
                "prior": float(X[s, 0].mean()),
                "pPlay": float((gpn[s] > 0).mean()),
                "next": float((ptn[mm] / gpn[mm]).mean()),
            }
        )
    return rows


def _last_week_weight(
    X: np.ndarray, gpn: np.ndarray, ptn: np.ndarray, ids: np.ndarray, draws: int = 200, seed: int = 5
) -> tuple[float, float, tuple[float, float], int]:
    """OLS of next-week points/game on [season avg, last week]; cluster-bootstrap (by player) CI on the last-week weight."""
    played = gpn > 0
    A = np.column_stack([np.ones(played.sum()), X[played]])
    y = ptn[played] / gpn[played]
    beta = np.linalg.lstsq(A, y, rcond=None)[0]
    uniq = np.unique(ids)
    index = {u: np.where((ids == u) & played)[0] for u in uniq}
    pos_in_played = {i: j for j, i in enumerate(np.where(played)[0])}
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(draws):
        pick = rng.choice(uniq, len(uniq))
        sel = np.concatenate([index[u] for u in pick if len(index[u])])
        sel_j = np.array([pos_in_played[i] for i in sel])
        boots.append(np.linalg.lstsq(A[sel_j], y[sel_j], rcond=None)[0][2])
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return float(beta[1]), float(beta[2]), (float(lo), float(hi)), int(played.sum())


def recency_table(state: SeasonState) -> Row | None:
    """Players with >=3 prior games who played in week t: bucket by that week's
    score and look at the next week. Plus the regression weight on last week
    after controlling for the season average (cluster bootstrap by player)."""
    X, gpn, ptn, ids = _recency_samples(state)
    if len(X) < 100:
        return None
    w_season, w_last, ci_last, n = _last_week_weight(X, gpn, ptn, ids)
    return {
        "rows": _recency_buckets(X, gpn, ptn),
        "wSeason": w_season,
        "wLast": w_last,
        "ciLast": ci_last,
        "n": n,
    }


# --------------------------------------------------------------------------
@dataclass(frozen=True)
class _PointsTable:
    """Per-player, per-gameweek (games, points) with the rates the claim study needs."""

    table: Mapping[Pid, Mapping[int, tuple[float, float, str]]]
    weeks: int

    def week(self, pid: Pid, i: int) -> tuple[float, float]:
        v = self.table.get(pid, {}).get(i)
        return (v[0], v[1]) if v else (0, 0.0)

    def pre_rate(self, pid: Pid, g: int) -> tuple[float, float]:
        """(games, points per game) before the claim's gameweek."""
        pre = [self.week(pid, i) for i in range(0, g - 1)]
        gp = sum(a for a, _ in pre)
        return gp, (sum(b for _, b in pre) / gp if gp else 0.0)

    def per_week_after(self, pid: Pid, g: int) -> float:
        return sum(self.week(pid, i)[1] for i in range(g - 1, self.weeks)) / (self.weeks - (g - 1))


def _matched_controls(
    state: SeasonState,
    tbl: _PointsTable,
    pid: Pid,
    g: int,
    prefpg: float,
    owned: Mapping[int, set[Pid]],
    ctrl_band: float,
) -> list[float]:
    """Points per week after gameweek g of the players who could have been claimed instead: same position,
    unowned at the prior lock, with a similar points-per-game before it."""
    last_stats = rules.consecutive_weeks(state["player_weeks"])[-1]["stats"]

    def pos_of(p: Pid) -> str | None:
        stat = last_stats.get(p)
        return stat["pos"] if stat else None

    def similar(q: Pid) -> bool:
        qgp, qfpg = tbl.pre_rate(q, g)
        return qgp >= 1 and abs(qfpg - prefpg) <= ctrl_band

    return [
        tbl.per_week_after(q, g)
        for q in state["player_weeks"][g - 2]["stats"]
        if q != pid and q not in owned.get(g - 1, set()) and pos_of(q) == pos_of(pid) and similar(q)
    ]


def _claim_alpha_row(
    state: SeasonState, tbl: _PointsTable, c: ClaimPair, owned: Mapping[int, set[Pid]], ctrl_band: float, min_ctrl: int
) -> Row | None:
    """One completed claim's alpha: the added player's points per week after the claim minus the matched free
    agents', or None when there is no later week, no history before the claim or too few matched controls."""
    g, pid = gameweek.number(c["gw"]), c.get("addPid")
    if not pid or g is None or not 2 <= g <= tbl.weeks:
        return None
    gp, prefpg = tbl.pre_rate(pid, g)
    if gp < 1:
        return None
    ctrl = _matched_controls(state, tbl, pid, g, prefpg, owned, ctrl_band)
    if len(ctrl) < min_ctrl:
        return None
    return {
        "mgr": c["manager"],
        "alpha": tbl.per_week_after(pid, g) - float(np.mean(ctrl)),
        "name": c["addPlayer"],
        "gw": g,
        "bid": c.get("bid") or 0,
        "pool": c.get("pool"),
    }


def claim_alpha(state: SeasonState, ctrl_band: float = 2.0, min_ctrl: int = 5) -> Row | None:
    """For each completed claim with at least one later gameweek: points per week
    of the added player after the claim minus the average of matched free
    agents (same position, similar pre-claim FP/G, unowned at the prior lock)."""
    n_weeks = len(rules.consecutive_weeks(state["player_weeks"]))
    tbl = _PointsTable(player_week_table(state), n_weeks)
    owned = {
        g: {p for ids in state["team_rosters"].get(gameweek.label(g), {}).values() for p in ids}
        for g in range(1, n_weeks + 1)
    }
    rows = (_claim_alpha_row(state, tbl, c, owned, ctrl_band, min_ctrl) for c in state["claim_pairs"])
    out = [row for row in rows if row is not None]
    return _alpha_summary(out) if out else None


def _alpha_summary(out: Sequence[Row]) -> Row:
    """League-wide and per-manager mean alpha with bootstrap 95% intervals, and the paid/free split."""
    rng = np.random.default_rng(3)

    def ci(v: Sequence[float]) -> tuple[float, float]:
        arr = np.asarray(v)
        b = [arr[rng.integers(0, len(arr), len(arr))].mean() for _ in range(1000)]
        return float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))

    by: dict[str, list[float]] = collections.defaultdict(list)
    for r in out:
        by[r["mgr"]].append(r["alpha"])
    mgr_rows: list[Row] = []
    for m, v in by.items():
        lo, hi = ci(v)
        mgr_rows.append({"mgr": m, "n": len(v), "alpha": float(np.mean(v)), "lo": lo, "hi": hi})
    mgr_rows.sort(key=lambda r: -r["alpha"])
    allv = [r["alpha"] for r in out]
    lo, hi = ci(allv)
    return {
        "managers": mgr_rows,
        "n": len(out),
        "alpha": float(np.mean(allv)),
        "lo": lo,
        "hi": hi,
        "paid": float(np.mean([r["alpha"] for r in out if r["pool"] == "paid_bid"] or [np.nan])),
        "free": float(np.mean([r["alpha"] for r in out if r["pool"] == "free_pickup"] or [np.nan])),
    }


# --------------------------------------------------------------------------
def defense_reality(rows: Sequence[WeekRow]) -> Row:
    """What do clean sheets and goals-against actually contribute, and do they repeat?"""
    bp = by_player(rows)

    def split(posn: str, fn: Callable[[WeekRow], float], min_gp: float = 3) -> tuple[float | None, int]:
        xs, ys = odd_even_rates(bp, posn, fn, min_gp)
        return (corr(xs, ys), len(xs))

    def defense(r: WeekRow) -> float:
        return r["comps"].get("CS", 0) + r["comps"].get("GAD", 0)

    def actions(r: WeekRow) -> float:
        return sum(r["comps"].get(c, 0) for c in ("Int", "TkW", "CLR", "AER", "KP"))

    out: Row = {}
    for pos in "DM":
        tot = sum(r["real"] for r in rows if r["pos"] == pos)
        net = sum(defense(r) for r in rows if r["pos"] == pos)
        out[pos] = {"netShare": net / tot if tot else None}
    out["D_total"] = split("D", lambda r: r["real"])
    out["D_defense"] = split("D", defense)
    out["D_goals"] = split("D", lambda r: r["comps"].get("G", 0))
    out["D_actions"] = split("D", actions)
    out["G_total"] = split("G", lambda r: r["real"])
    out["G_cs"] = split("G", lambda r: r["comps"].get("CS", 0))
    out["club_cs"] = _club_clean_sheet_persistence(rows)
    return out


def _club_clean_sheet_persistence(rows: Sequence[WeekRow]) -> tuple[float | None, int]:
    """(correlation, n clubs) between a club's clean-sheet rate in odd and in even gameweeks, from keeper rows."""
    cw: dict[tuple[str, int], list[float]] = collections.defaultdict(lambda: [0.0, 0.0])  # [clean sheets, games]
    for r in rows:
        if r["pos"] == "G":
            cw[(r["team"], r["gw"])][0] += r["comps"].get("CS", 0) / 8.0
            cw[(r["team"], r["gw"])][1] += r["gp"]

    def rate(club: str, weeks: Iterable[int]) -> float | None:
        have = [w for w in weeks if (club, w) in cw]
        games = sum(cw[(club, w)][1] for w in have)
        return sum(cw[(club, w)][0] for w in have) / games if games else None

    xs: list[float] = []
    ys: list[float] = []
    for club in sorted({k[0] for k in cw}):
        odd, even = rate(club, range(1, 20, 2)), rate(club, range(0, 20, 2))
        if odd is not None and even is not None:
            xs.append(odd)
            ys.append(even)
    return (corr(xs, ys), len(xs))
