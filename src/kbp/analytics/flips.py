"""Lineup decisions that changed a result: for each matchup, would a different starting XI from the same roster
have flipped the winner? Thin margins and unverifiable stored lineups are flagged, never asserted."""

from collections.abc import Collection, Sequence

from kbp import gameweek
from kbp.domain.rules import week_points
from kbp.records import GwLabel, Manager, Pid, PlayerIndex, PlayerStat, Row, SeasonState

THIN_MARGIN = 2.5  # a flip smaller than this many points is thin and not asserted


VERIFY_TOL = 3.0  # a stored lineup this far from the real score is unverified


def outcome_flipping_decisions(
    state: SeasonState, players: PlayerIndex, thin_margin: float = THIN_MARGIN, verify_tol: float = VERIFY_TOL
) -> list[Row]:
    """Lost or tied matchups that a different starting XI from the same roster would have won: a bench player
    outscored the lowest-scoring same-position starter by enough to beat the opponent.

    Autosub rule: a starter with zero games that week (raw GP unchanged between exports; there is no minutes
    column) is replaced at the end of the gameweek by the best like-for-like bench player who played. The
    effective lineup applies that first: non-playing starters are swapped out, autosubbed bench players are not
    candidates, and a non-playing starter is never "started instead". Over 80 team-weeks, the plain snapshot
    matched the real score 0 times where a starter did not play, the autosub version 5 times.

    Caveats are in the output, not hidden. starting_xi is the final snapshot of the week; mid-week swaps and
    the 5-minute lock before each player's own kickoff mean the manager could not always have known.
    `snapshot_gap` = real score minus the snapshot lineup's points (after autosub); the flip is `unverified`
    when abs(gap) > verify_tol. Only the single best same-position swap is tried and formation limits are not
    re-validated, so `margin` is reported and a flip under `thin_margin` points is `thin`, not asserted.

    Returns rows sorted by margin, largest first."""
    ctx = _FlipContext(state, players)
    out: list[Row] = []
    for i, gw in enumerate(ctx.labels):
        rosters = (state.get("team_rosters") or {}).get(gw) or {}
        xis = (state.get("starting_xi") or {}).get(gw) or {}
        for m in (state.get("matchups") or {}).get(gw, []):
            for mgr, own, opp_mgr, opp in (
                (m["away"], m["awayFPts"], m["home"], m["homeFPts"]),
                (m["home"], m["homeFPts"], m["away"], m["awayFPts"]),
            ):
                if own > opp:
                    continue
                flip = _week_flip(ctx, i, rosters.get(mgr, []), set(xis.get(mgr, [])), own, opp)
                if flip:
                    out.append(_flip_row(ctx, gw, mgr, opp_mgr, own, opp, flip, thin_margin, verify_tol))
    out.sort(key=lambda r: -r["margin"])
    return out


def _raw_gp(row: PlayerStat) -> float | None:
    """The GP column of a stats row as exported, or None when it is missing or not a number."""
    try:
        return float((row.get("raw") or {}).get("GP"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


class _FlipContext:
    """Names, positions and per-week scoring lookups shared by the flip search."""

    def __init__(self, state: SeasonState, players: PlayerIndex) -> None:
        self.pw = state.get("player_weeks") or []
        self.labels = [gameweek.label(i + 1) for i in range(len(self.pw))]
        self.names: dict[Pid, str] = {pid: p["name"] for pid, p in players.items()}
        self.poss: dict[Pid, str | None] = {pid: p["pos"] for pid, p in players.items()}
        self.elig = {pid: set(p.get("posEligible") or []) for pid, p in players.items()}
        for w in self.pw:
            for pid, row in (w.get("stats") or {}).items():
                self.names.setdefault(pid, row.get("name") or pid)
                self.poss.setdefault(pid, row.get("pos"))

    def name(self, pid: Pid) -> str:
        return self.names.get(pid) or pid

    def eligible(self, pid: Pid) -> set[str]:
        return self.elig.get(pid) or set(str(self.poss.get(pid) or "").split(","))

    def delta(self, pid: Pid, i: int) -> float:
        """Points scored in week i (FPts is cumulative)."""
        return week_points(self.pw, i, pid) or 0.0

    def gp_delta(self, pid: Pid, i: int) -> float | None:
        """Games played in week i (raw GP is cumulative); None if unreadable."""
        row = self.pw[i]["stats"].get(pid)
        if row is None:
            return None
        cur = _raw_gp(row)
        if cur is None:
            return None
        prev = 0.0
        if i > 0:
            prow = self.pw[i - 1]["stats"].get(pid)
            if prow:
                prev_gp = _raw_gp(prow)
                if prev_gp is None:
                    return None
                prev = prev_gp
        return cur - prev


def _best_sub(ctx: _FlipContext, i: int, starter: Pid, bench: Sequence[Pid], used: Collection[Pid]) -> Pid | None:
    """The bench player who covers a starter that did not play: unused, played, shares a position with him, and the
    highest scorer of those."""
    cands = [
        b
        for b in bench
        if b not in used and (ctx.gp_delta(b, i) or 0) > 0 and (ctx.eligible(b) & ctx.eligible(starter))
    ]
    return max(cands, key=lambda b: ctx.delta(b, i)) if cands else None


def _apply_autosubs(
    ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid]
) -> tuple[list[Pid], list[Pid], list[tuple[Pid, Pid]]]:
    """Like-for-like replacement of 0-game starters by the best same-position bench player who played.
    Returns (effective lineup, bench players not used, [(did-not-play starter, replacement)])."""
    dnp = [pid for pid in roster if pid in starters and ctx.gp_delta(pid, i) == 0]
    bench_all = [pid for pid in roster if pid not in starters]
    used: set[Pid] = set()
    subs: list[tuple[Pid, Pid]] = []
    for d in dnp:
        if (b := _best_sub(ctx, i, d, bench_all, used)) is not None:
            used.add(b)
            subs.append((d, b))
    effective = [pid for pid in roster if pid in starters and pid not in dnp] + [b for _, b in subs]
    return effective, [b for b in bench_all if b not in used], subs


def _best_swap(ctx: _FlipContext, i: int, effective: Sequence[Pid], bench: Sequence[Pid]) -> Row | None:
    """The single bench player who most outscored the lowest-scoring same-position starter, or None."""
    starts = [(pid, ctx.delta(pid, i), ctx.poss.get(pid)) for pid in effective]
    best: Row | None = None
    for pid in bench:
        bd, bpos = ctx.delta(pid, i), ctx.poss.get(pid)
        same = [s for s in starts if s[2] == bpos]
        if not same:
            continue
        worst = min(same, key=lambda s: s[1])
        gain = bd - worst[1]
        if gain > 0 and (best is None or gain > best["gain"]):
            best = {"gain": gain, "bench": pid, "bench_pts": bd, "started": worst[0], "started_pts": worst[1]}
    return best


def _week_flip(
    ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid], own: float, opp: float
) -> Row | None:
    """The swap that would have turned this lost/tied week into a win, with the autosub context, or None."""
    effective, bench, subs = _apply_autosubs(ctx, i, roster, starters)
    best = _best_swap(ctx, i, effective, bench)
    if not best or own + best["gain"] <= opp:
        return None
    return {**best, "subs": subs, "snapshot_gap": own - sum(ctx.delta(pid, i) for pid in effective)}


def _flip_row(
    ctx: _FlipContext,
    gw: GwLabel,
    mgr: Manager,
    opp_mgr: Manager,
    own: float,
    opp: float,
    flip: Row,
    thin_margin: float,
    verify_tol: float,
) -> Row:
    new = own + flip["gain"]
    thin = (new - opp) < thin_margin
    unverified = abs(flip["snapshot_gap"]) > verify_tol
    return {
        "gw": gw,
        "mgr": mgr,
        "opp": opp_mgr,
        "own": own,
        "opp_score": opp,
        "old_result": "T" if own == opp else "L",
        "bench_player": ctx.name(flip["bench"]),
        "bench_pts": flip["bench_pts"],
        "started_player": ctx.name(flip["started"]),
        "started_pts": flip["started_pts"],
        "pos": ctx.poss.get(flip["bench"]),
        "new_score": new,
        "margin": new - opp,
        "thin": thin,
        "autosubs": [(ctx.name(d), ctx.name(b)) for d, b in flip["subs"]],
        "snapshot_gap": flip["snapshot_gap"],
        "unverified": unverified,
        "asserted": not (thin or unverified),
    }
