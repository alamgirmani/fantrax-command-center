"""Lineup decisions that changed a result: for each matchup, would a different starting XI from the same roster
have flipped the winner? Thin margins and unverifiable stored lineups are flagged, never asserted."""

import statistics
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence

from kbp import gameweek
from kbp.domain.rules import SlotScore, autosub, slot_points, week_points, week_span
from kbp.ingest import loaders
from kbp.records import GwLabel, Manager, Matchup, Pid, PlayerIndex, PlayerStat, Row, SeasonState

VERIFY_TOL = 3.0  # a stored lineup this far from the real score is unverified


def _sides(m: Matchup) -> tuple[tuple[Manager, float, Manager, float], tuple[Manager, float, Manager, float]]:
    """A matchup from each side: (manager, own score, opponent, opponent score)."""
    return (
        (m["away"], m["awayFPts"], m["home"], m["homeFPts"]),
        (m["home"], m["homeFPts"], m["away"], m["awayFPts"]),
    )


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
        self.slots = state.get("lineup_slots") or {}
        self.scoring = loaders.load_scoring_rules()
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

    def lineup_slots(self, i: int, mgr: Manager) -> dict[Pid, str]:
        """Where each of the manager's players played in week i, or {} when the week's slots are not stored."""
        return (self.slots.get(self.labels[i]) or {}).get(mgr) or {}

    def scorer(self, i: int, slotted: bool) -> SlotScore:
        """Points in week i at a slot: scored at the slot when the week's slots are known (Fantrax's way), else the
        exports' FPts at the player's own position. A week spanning several gameweeks scores zero, like `delta`."""
        if not slotted or week_span(self.pw, i) != 1:
            return lambda pid, _slot: self.delta(pid, i)
        now, before = self.pw[i]["stats"], self.pw[i - 1]["stats"] if i else {}
        return lambda pid, slot: slot_points(self.scoring, now.get(pid), before.get(pid), slot)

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


type Fielded = tuple[dict[Pid, str], list[Pid], list[tuple[Pid, Pid]], SlotScore]


def _apply_autosubs(
    ctx: _FlipContext, i: int, roster: Sequence[Pid], starters: Collection[Pid], slots: Mapping[Pid, str]
) -> Fielded:
    """Fantrax's autosubs on the stored XI. Returns (effective lineup {pid: slot}, bench players not used,
    [(did-not-play starter, replacement)], the week's points-at-a-slot)."""
    lineup = {pid: slots.get(pid) or _primary_pos(ctx, pid) for pid in roster if pid in starters}
    bench = [pid for pid in roster if pid not in starters]
    score = ctx.scorer(i, bool(slots))

    def played(pid: Pid) -> bool:  # a starter with unreadable games is left alone; a cover must have played
        gp = ctx.gp_delta(pid, i)
        return gp != 0 if pid in lineup else (gp or 0) > 0

    after, subs = autosub(lineup, bench, played, score, ctx.eligible)
    return after, [b for b in bench if b not in after], [(s.out, s.into) for s in subs], score


def _points(lineup: Mapping[Pid, str], score: SlotScore) -> float:
    return sum(score(pid, slot) for pid, slot in lineup.items())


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
    ctx: _FlipContext, i: int, mgr: Manager, roster: Sequence[Pid], starters: Collection[Pid], own: float
) -> list[Pid] | None:
    """The XI effectively fielded (stored XI after autosubs), or None when it misses the real score by over
    VERIFY_TOL, which means the stored roster or lineup cannot be trusted for that week."""
    effective, _bench, _subs, score = _apply_autosubs(ctx, i, roster, starters, ctx.lineup_slots(i, mgr))
    if not roster or abs(own - _points(effective, score)) > VERIFY_TOL:
        return None
    return list(effective)


def _week_leak(
    ctx: _FlipContext, i: int, mgr: Manager, roster: Sequence[Pid], starters: Collection[Pid], own: float
) -> float | None:
    """Hindsight-best XI minus the real score for one manager-week, or None when the stored lineup does not reproduce
    the real score (so the stored roster cannot be trusted for that week) or no legal XI exists."""
    if _fielded(ctx, i, mgr, roster, starters, own) is None:
        return None
    best = hindsight_best({p: ctx.delta(p, i) for p in roster}, {p: _primary_pos(ctx, p) for p in roster}, roster)
    return None if best is None else max(best - own, 0.0)


def _week_leaks(ctx: _FlipContext, state: SeasonState, i: int) -> Iterator[tuple[Manager, float]]:
    gw = ctx.labels[i]
    rosters = (state.get("team_rosters") or {}).get(gw) or {}
    xis = (state.get("starting_xi") or {}).get(gw) or {}
    for m in (state.get("matchups") or {}).get(gw, []):
        for mgr, own, _opp, _theirs in _sides(m):
            leak = _week_leak(ctx, i, mgr, rosters.get(mgr, []), set(xis.get(mgr, [])), own)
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
            if (effective := _fielded(ctx, i, mgr, rosters.get(mgr, []), set(xis.get(mgr, [])), own)) is not None:
                out[mgr] = effective
    return out


def verified_lineups(state: SeasonState) -> dict[GwLabel, dict[Manager, list[Pid]]]:
    """{gameweek: {manager: the XI he effectively fielded}}: the stored XI after autosubs, kept only where it
    reproduces the real score within VERIFY_TOL and the week covers one gameweek."""
    ctx = _FlipContext(state, {})
    return {ctx.labels[i]: _verified_week(ctx, state, i) for i in range(len(ctx.labels)) if week_span(ctx.pw, i) == 1}


def _week_points(ctx: _FlipContext, state: SeasonState, i: int, mgr: Manager) -> dict[Pid, float]:
    gw = ctx.labels[i]
    roster, xi = state["team_rosters"][gw][mgr], set(state["starting_xi"][gw][mgr])
    effective, _bench, _subs, score = _apply_autosubs(ctx, i, roster, xi, ctx.lineup_slots(i, mgr))
    return {pid: score(pid, slot) for pid, slot in effective.items()}


def fielded_points(state: SeasonState) -> dict[Manager, list[dict[Pid, float]]]:
    """{manager: [{player: points scored for the team}, one per verified week]}, after autosubs."""
    ctx = _FlipContext(state, {})
    out: dict[Manager, list[dict[Pid, float]]] = {}
    for gw, lineups in verified_lineups(state).items():
        for mgr in lineups:
            out.setdefault(mgr, []).append(_week_points(ctx, state, ctx.labels.index(gw), mgr))
    return out


type Rescue = tuple[int, float, int]  # (autosubs, points the subs scored, starters who did not play and had no cover)


def _week_rescue(ctx: _FlipContext, state: SeasonState, i: int, mgr: Manager) -> Rescue:
    gw = ctx.labels[i]
    roster, xi = state["team_rosters"][gw][mgr], set(state["starting_xi"][gw][mgr])
    effective, _bench, subs, score = _apply_autosubs(ctx, i, roster, xi, ctx.lineup_slots(i, mgr))
    absent = sum(1 for p in roster if p in xi and ctx.gp_delta(p, i) == 0)
    return len(subs), sum(score(b, effective[b]) for _, b in subs), absent - len(subs)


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
