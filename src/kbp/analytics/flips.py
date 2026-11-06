"""Lineup decisions that changed a result: for each matchup, would a different starting XI from the same roster
have flipped the winner? Thin margins and unverifiable stored lineups are flagged, never asserted."""

from kbp import gameweek

THIN_MARGIN = 2.5  # a flip smaller than this many points is thin and not asserted


VERIFY_TOL = 3.0  # a stored lineup this far from the real score is unverified


def outcome_flipping_decisions(state, players, thin_margin=THIN_MARGIN, verify_tol=VERIFY_TOL):
    """Lineup decisions that, on the final-snapshot lineup, flipped a real
    L/T into a W: a bench player outscored the lowest-scoring SAME-POSITION
    starter by enough to beat the opponent. Added 2026-10-13 (user: "yes" to
    a card for this).

    AUTOSUB (user, 2026-10-25): a starter with 0 minutes is replaced at the end
    of the gameweek by the highest-scoring bench player of the SAME position
    (like for like). Here "0 minutes" = zero games played that week (raw GP
    unchanged between weekly exports; the export has no minutes column). The
    effective lineup is built with that rule first: non-playing starters are
    swapped for their autosub, autosubbed bench players are not candidates, and
    a non-playing starter is never the 'started instead' player. Tested over 80
    team-weeks (autosub_test.py): in the 19 team-weeks with a non-playing
    starter the plain snapshot matched the real score 0 times, the autosub
    version 5 times, and moved closer in 14 of 19.

    Caveats baked into the output, not hidden:
      - starting_xi is the FINAL snapshot of the week; mid-week swaps and the
        5-minute-before-own-kickoff lock mean the user could not always have
        known (house-rules #5). `snapshot_gap` = real score minus the snapshot
        lineup's points (after autosub); a big gap means the snapshot is not
        the lineup that scored, and the flip is marked unverified when
        abs(gap) > verify_tol.
      - single best same-position swap only; formation limits not
        re-validated, so `margin` (new_score - opp_score) is reported and
        cases under `thin_margin` pts are marked thin, not asserted.
    Returns list of dicts sorted by margin desc."""
    ctx = _FlipContext(state, players)
    out = []
    for i, gw in enumerate(ctx.labels):
        rosters = (state.get("team_rosters") or {}).get(gw) or {}
        xis = (state.get("starting_xi") or {}).get(gw) or {}
        for m in (state.get("matchups") or {}).get(gw, []):
            for side, opp_side in (("away", "home"), ("home", "away")):
                mgr, own, opp = m[side], m[f"{side}FPts"], m[f"{opp_side}FPts"]
                if own > opp:
                    continue
                flip = _week_flip(ctx, i, rosters.get(mgr, []), set(xis.get(mgr, [])), own, opp)
                if flip:
                    out.append(_flip_row(ctx, gw, mgr, m[opp_side], own, opp, flip, thin_margin, verify_tol))
    out.sort(key=lambda r: -r["margin"])
    return out


class _FlipContext:
    """Names, positions and per-week scoring lookups shared by the flip search."""

    def __init__(self, state, players):
        self.pw = state.get("player_weeks") or []
        self.labels = [gameweek.label(i + 1) for i in range(len(self.pw))]
        self.names = {pid: p.get("name") for pid, p in players.items()}
        self.poss = {pid: p.get("pos") for pid, p in players.items()}
        self.elig = {pid: set(p.get("posEligible") or []) for pid, p in players.items()}
        for w in self.pw:
            for pid, row in (w.get("stats") or {}).items():
                self.names.setdefault(pid, row.get("name") or row.get("Player") or pid)
                self.poss.setdefault(pid, row.get("pos") or row.get("Pos"))

    def name(self, pid):
        return self.names.get(pid) or pid

    def eligible(self, pid):
        return self.elig.get(pid) or set(str(self.poss.get(pid) or "").split(","))

    def delta(self, pid, i):
        """Points scored in week i (FPts is cumulative)."""
        row = self.pw[i]["stats"].get(pid)
        if row is None:
            return 0.0
        prev = self.pw[i - 1]["stats"].get(pid, {}).get("FPts", 0.0) if i > 0 else 0.0
        return row["FPts"] - prev

    def gp_delta(self, pid, i):
        """Games played in week i (raw GP is cumulative); None if unreadable."""
        row = self.pw[i]["stats"].get(pid)
        if row is None:
            return None
        try:
            cur = float((row.get("raw") or {}).get("GP"))
            prev = 0.0
            if i > 0:
                prow = self.pw[i - 1]["stats"].get(pid)
                prev = float((prow.get("raw") or {}).get("GP")) if prow else 0.0
            return cur - prev
        except (TypeError, ValueError):
            return None


def _apply_autosubs(ctx, i, roster, starters):
    """Like-for-like replacement of 0-game starters by the best same-position bench player who played.
    Returns (effective lineup, bench players not used, [(did-not-play starter, replacement)])."""
    dnp = [pid for pid in roster if pid in starters and ctx.gp_delta(pid, i) == 0]
    bench_all = [pid for pid in roster if pid not in starters]
    used, subs = set(), []
    for d in dnp:
        cands = [
            b
            for b in bench_all
            if b not in used and (ctx.gp_delta(b, i) or 0) > 0 and (ctx.eligible(b) & ctx.eligible(d))
        ]
        if cands:
            b = max(cands, key=lambda b: ctx.delta(b, i))
            used.add(b)
            subs.append((d, b))
    effective = [pid for pid in roster if pid in starters and pid not in dnp] + [b for _, b in subs]
    return effective, [b for b in bench_all if b not in used], subs


def _best_swap(ctx, i, effective, bench):
    """The single bench player who most outscored the lowest-scoring same-position starter, or None."""
    starts = [(pid, ctx.delta(pid, i), ctx.poss.get(pid)) for pid in effective]
    best = None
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


def _week_flip(ctx, i, roster, starters, own, opp):
    """The swap that would have turned this lost/tied week into a win, with the autosub context, or None."""
    effective, bench, subs = _apply_autosubs(ctx, i, roster, starters)
    best = _best_swap(ctx, i, effective, bench)
    if not best or own + best["gain"] <= opp:
        return None
    return {**best, "subs": subs, "snapshot_gap": own - sum(ctx.delta(pid, i) for pid in effective)}


def _flip_row(ctx, gw, mgr, opp_mgr, own, opp, flip, thin_margin, verify_tol):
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
