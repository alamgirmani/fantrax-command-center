"""Player-level tests: do a manager's waiver adds beat matched free agents, and do clean sheets and goals against
persist."""

import collections
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from kbp import gameweek
from kbp.analytics import links
from kbp.analytics.edge_core import player_week_table
from kbp.domain import rules
from kbp.records import ClaimPair, Pid, Row, SeasonState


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
        pre = [self.week(pid, i) for i in range(g - 1)]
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
        "apart": links.apart(by.values()),
        "paid": float(np.mean([r["alpha"] for r in out if r["pool"] == "paid_bid"] or [np.nan])),
        "free": float(np.mean([r["alpha"] for r in out if r["pool"] == "free_pickup"] or [np.nan])),
    }
