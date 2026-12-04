"""Lineup decisions that changed a result: for each matchup, would a different starting XI from the same roster
have flipped the winner? Thin margins and unverifiable stored lineups are flagged, never asserted."""

import statistics
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence

from kbp import gameweek
from kbp.domain.rules import week_points, week_span
from kbp.records import GwLabel, Manager, Matchup, Pid, PlayerIndex, PlayerStat, Row, SeasonState

THIN_MARGIN = 2.5  # a flip smaller than this many points is thin and not asserted


VERIFY_TOL = 3.0  # a stored lineup this far from the real score is unverified


def _sides(m: Matchup) -> tuple[tuple[Manager, float, Manager, float], tuple[Manager, float, Manager, float]]:
    """A matchup from each side: (manager, own score, opponent, opponent score)."""
    return (
        (m["away"], m["awayFPts"], m["home"], m["homeFPts"]),
        (m["home"], m["homeFPts"], m["away"], m["awayFPts"]),
    )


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
    out = [row for i in range(len(ctx.labels)) for row in _week_flips(ctx, state, i, thin_margin, verify_tol)]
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
        self._learn_players_from_stats()

    def _learn_players_from_stats(self) -> None:
        """Players the draft-day index never held (waiver finds, new signings) are named from their stats rows."""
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


def _cover_absentees(ctx: _FlipContext, i: int, absent: Sequence[Pid], bench: Sequence[Pid]) -> list[tuple[Pid, Pid]]:
    """Each starter who did not play paired with the bench player covering him, best cover first come first served."""
    used: set[Pid] = set()
    subs: list[tuple[Pid, Pid]] = []
    for d in absent:
        if (b := _best_sub(ctx, i, d, bench, used)) is not None:
            used.add(b)
            subs.append((d, b))
    return subs


def _split_roster(
    ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid]
) -> tuple[list[Pid], list[Pid], list[Pid]]:
    """(starters who played, starters who did not, bench) for gameweek i."""
    starting = [pid for pid in roster if pid in starters]
    bench = [pid for pid in roster if pid not in starters]
    absent = [pid for pid in starting if ctx.gp_delta(pid, i) == 0]
    return [pid for pid in starting if pid not in absent], absent, bench


def _apply_autosubs(
    ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid]
) -> tuple[list[Pid], list[Pid], list[tuple[Pid, Pid]]]:
    """Like-for-like replacement of 0-game starters by the best same-position bench player who played.
    Returns (effective lineup, bench players not used, [(did-not-play starter, replacement)])."""
    playing, absent, bench = _split_roster(ctx, i, roster, starters)
    subs = _cover_absentees(ctx, i, absent, bench)
    covers = [b for _, b in subs]
    return playing + covers, [b for b in bench if b not in covers], subs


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


def _week_flips(ctx: _FlipContext, state: SeasonState, i: int, thin_margin: float, verify_tol: float) -> list[Row]:
    """Every lost or tied matchup of gameweek i that a different XI would have won."""
    gw = ctx.labels[i]
    rosters = (state.get("team_rosters") or {}).get(gw) or {}
    xis = (state.get("starting_xi") or {}).get(gw) or {}
    out: list[Row] = []
    for m in (state.get("matchups") or {}).get(gw, []):
        for mgr, own, opp_mgr, opp in _sides(m):
            if own > opp:
                continue
            flip = _week_flip(ctx, i, rosters.get(mgr, []), set(xis.get(mgr, [])), own, opp)
            if flip:
                out.append(_flip_row(ctx, gw, mgr, opp_mgr, own, opp, flip, thin_margin, verify_tol))
    return out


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


# ---- lineup leak: points a manager's lineup choices leave on the bench -------------------------------------------

LINEUP_CAPS = {"D": 5, "M": 5, "F": 3}  # the league's outfield limits; one keeper and ten outfielders
OUTFIELD = 10


def _primary_pos(ctx: _FlipContext, pid: Pid) -> str:
    return str(ctx.poss.get(pid) or "").replace("/", ",").split(",")[0]


def hindsight_best(points: Mapping[Pid, float], positions: Mapping[Pid, str], roster: Sequence[Pid]) -> float | None:
    """The most a legal XI from `roster` could have scored (one keeper, ten outfielders within LINEUP_CAPS), or None
    when no legal XI exists. Greedy is exact here: per-position caps under a total size form a matroid."""
    keepers = [points[p] for p in roster if positions.get(p) == "G"]
    if not keepers:
        return None
    taken: dict[str, int] = dict.fromkeys(LINEUP_CAPS, 0)
    total, n = max(keepers), 0
    for p in sorted((p for p in roster if positions.get(p) in LINEUP_CAPS), key=lambda p: -points[p]):
        pos = positions[p]
        if n < OUTFIELD and taken[pos] < LINEUP_CAPS[pos]:
            taken[pos] += 1
            total, n = total + points[p], n + 1
    return total if n == OUTFIELD else None


def _fielded(
    ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid], own: float
) -> list[Pid] | None:
    """The XI effectively fielded (stored XI after autosubs), or None when it misses the real score by over
    VERIFY_TOL, which means the stored roster or lineup cannot be trusted for that week."""
    effective, _bench, _subs = _apply_autosubs(ctx, i, roster, starters)
    if not roster or abs(own - sum(ctx.delta(p, i) for p in effective)) > VERIFY_TOL:
        return None
    return effective


def _week_leak(ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid], own: float) -> float | None:
    """Hindsight-best XI minus the real score for one manager-week, or None when the stored lineup does not reproduce
    the real score (so the stored roster cannot be trusted for that week) or no legal XI exists."""
    if _fielded(ctx, i, roster, starters, own) is None:
        return None
    best = hindsight_best({p: ctx.delta(p, i) for p in roster}, {p: _primary_pos(ctx, p) for p in roster}, roster)
    return None if best is None else max(best - own, 0.0)


def _week_leaks(ctx: _FlipContext, state: SeasonState, i: int) -> Iterator[tuple[Manager, float]]:
    gw = ctx.labels[i]
    rosters = (state.get("team_rosters") or {}).get(gw) or {}
    xis = (state.get("starting_xi") or {}).get(gw) or {}
    for m in (state.get("matchups") or {}).get(gw, []):
        for mgr, own, _opp, _theirs in _sides(m):
            leak = _week_leak(ctx, i, rosters.get(mgr, []), set(xis.get(mgr, [])), own)
            if leak is not None:
                yield mgr, leak


def lineup_leaks(state: SeasonState, players: PlayerIndex) -> dict[Manager, list[float]]:
    """{manager: [points left on the bench, one per verified week]}: the best legal XI from the week's roster, in
    hindsight, minus the real score. Nobody scores zero here, since lineups lock before the games; what tells
    managers apart is how far each sits above the league's typical leak. Weeks whose stored lineup misses the real
    score by more than VERIFY_TOL, or that span several gameweeks, are left out."""
    ctx = _FlipContext(state, players)
    out: dict[Manager, list[float]] = {}
    for i in range(len(ctx.labels)):
        if week_span(ctx.pw, i) == 1:
            for mgr, leak in _week_leaks(ctx, state, i):
                out.setdefault(mgr, []).append(leak)
    return out


def _verified_week(ctx: _FlipContext, state: SeasonState, i: int) -> dict[Manager, list[Pid]]:
    gw = ctx.labels[i]
    rosters = (state.get("team_rosters") or {}).get(gw) or {}
    xis = (state.get("starting_xi") or {}).get(gw) or {}
    out: dict[Manager, list[Pid]] = {}
    for m in (state.get("matchups") or {}).get(gw, []):
        for mgr, own, _opp, _theirs in _sides(m):
            if (effective := _fielded(ctx, i, rosters.get(mgr, []), set(xis.get(mgr, [])), own)) is not None:
                out[mgr] = effective
    return out


def verified_lineups(state: SeasonState) -> dict[GwLabel, dict[Manager, list[Pid]]]:
    """{gameweek: {manager: the XI he effectively fielded}}: the stored XI after autosubs, kept only where it
    reproduces the real score within VERIFY_TOL and the week covers one gameweek."""
    ctx = _FlipContext(state, {})
    return {ctx.labels[i]: _verified_week(ctx, state, i) for i in range(len(ctx.labels)) if week_span(ctx.pw, i) == 1}


type Rescue = tuple[int, float, int]  # (autosubs, points the subs scored, starters who did not play and had no cover)


def _week_rescue(ctx: _FlipContext, state: SeasonState, i: int, mgr: Manager) -> Rescue:
    gw = ctx.labels[i]
    roster, xi = state["team_rosters"][gw][mgr], set(state["starting_xi"][gw][mgr])
    _effective, _bench, subs = _apply_autosubs(ctx, i, roster, xi)
    absent = sum(1 for p in roster if p in xi and ctx.gp_delta(p, i) == 0)
    return len(subs), sum(ctx.delta(b, i) for _, b in subs), absent - len(subs)


def autosub_record(state: SeasonState) -> dict[Manager, list[Rescue]]:
    """{manager: [(autosubs, their points, uncovered absences), one per verified week]}: what the bench gave back
    when a starter did not play."""
    ctx = _FlipContext(state, {})
    out: dict[Manager, list[Rescue]] = {}
    for gw, lineups in verified_lineups(state).items():
        i = ctx.labels.index(gw)
        for mgr in lineups:
            out.setdefault(mgr, []).append(_week_rescue(ctx, state, i, mgr))
    return out


def games_and_points(state: SeasonState) -> Callable[[Pid, int], tuple[float | None, float]]:
    """(games played, points) for a player in loaded week i, as the flip search reads them."""
    ctx = _FlipContext(state, {})
    return lambda pid, i: (ctx.gp_delta(pid, i), ctx.delta(pid, i))


MIN_LEAK_WEEKS = 3  # verified weeks before a manager's leak says anything


def _leak_weight(leaks: Mapping[Manager, Sequence[float]], n: int) -> float:
    """How much of a manager's distance from the league's leak, over n weeks, is his rather than noise: the
    empirical-Bayes weight n*b / (n*b + w), with w the week-to-week variance within a manager and b the variance
    between managers' true leaks (the spread of their means less what noise alone would put there)."""
    series = [s for s in leaks.values() if len(s) > 1]
    if len(series) < MIN_LEAK_WEEKS:
        return 0.0
    within = statistics.fmean(statistics.variance(s) for s in series)
    means = [statistics.fmean(s) for s in series]
    between = statistics.variance(means) - within / statistics.fmean(len(s) for s in series)
    return n * between / (n * between + within) if between > 0 else 0.0


def leak_gap(leaks: Mapping[Manager, Sequence[float]], mgr: Manager) -> Row | None:
    """How many more points a week than the league's typical manager `mgr` leaves on his bench, shrunk toward
    zero by how much of the difference the data can vouch for; None under MIN_LEAK_WEEKS verified weeks."""
    mine = leaks.get(mgr) or []
    if len(mine) < MIN_LEAK_WEEKS:
        return None
    league = statistics.fmean(v for s in leaks.values() for v in s)
    weight = _leak_weight(leaks, len(mine))
    return {
        "weeks": len(mine),
        "leak": round(statistics.fmean(mine), 1),
        "league": round(league, 1),
        "weight": round(weight, 2),
        "gap": round((statistics.fmean(mine) - league) * weight, 1),
    }
