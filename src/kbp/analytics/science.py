"""In-season behavioural and player science, recomputed from the state on every build.

Each function answers one question from docs/research/2026-12-05-league-patterns.md with this season's data:

    hot_hand       do managers buy players at a peak? (points per appearance before and after the claim)
    add_vs_drop    over the next four weeks, did the player added outscore the one dropped?
    bid_market     in contested claims, how far above the best losing bid did the winner pay?
    rotation       does a player who missed last week play this week?
    slot_edge      how many points a dual-position player gains or loses by the slot he is started in
    positions      what an appearance is worth, and how often it is a blank, at each position

A week is indexed by its gameweek number (the label's number); claims are effective before the gameweek they are
for, so a claim "for GW7" counts GW7 onward for the new owner and GW5-6 as the two weeks before it."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import mean, median
from typing import Any

from kbp import gameweek
from kbp.domain import rules
from kbp.ingest import loaders
from kbp.ingest.csv_parsers import norm_name
from kbp.records import Manager, Pid, Row, SeasonState

SLOTS = ("G", "D", "M", "F")
HOT = 10.0  # points per appearance over the two weeks before a claim that make the player "hot"
AFTER_WEEKS = 4  # weeks after a claim that are compared
MIN_AFTER = 2  # weeks after a claim needed before it is scored
MIN_CLAIMS = 3  # claims a manager needs before a per-manager number is shown as more than a sample
REGULAR_APPS = 8  # appearances that make a player a regular, for the position profile
ROTATION_APPS = 6  # appearances that make a player a rotation candidate rather than a fringe player
DUAL_APPS = 5  # appearances a dual-position player needs before his slot gap is shown
EVEN = 0.05  # points an appearance between two slots: less would show as 0.0


@dataclass
class PlayerWeeks:
    """Per player, per gameweek number: appearances, real points, and the points he would have scored in each slot
    he is eligible for."""

    gp: dict[Pid, dict[int, float]] = field(default_factory=lambda: defaultdict(dict))
    pts: dict[Pid, dict[int, float]] = field(default_factory=lambda: defaultdict(dict))
    slot: dict[Pid, dict[int, dict[str, float]]] = field(default_factory=lambda: defaultdict(dict))  # every slot
    week_elig: dict[Pid, dict[int, list[str]]] = field(default_factory=lambda: defaultdict(dict))
    pos: dict[Pid, str] = field(default_factory=dict)
    elig: dict[Pid, list[str]] = field(default_factory=dict)
    name: dict[Pid, str] = field(default_factory=dict)
    weeks: list[int] = field(default_factory=list)

    def rate(self, pid: Pid | None, weeks: Iterable[int]) -> tuple[float | None, float]:
        """(points per appearance, appearances) over the given weeks; the rate is None without an appearance."""
        if pid is None:
            return None, 0.0
        ws = [w for w in weeks if w in self.weeks]
        apps = sum(self.gp.get(pid, {}).get(w, 0.0) for w in ws)
        if not apps:
            return None, 0.0
        return sum(self.pts[pid].get(w, 0.0) for w in ws) / apps, apps

    def per_week(self, pid: Pid | None, weeks: Iterable[int]) -> float | None:
        """Points per week over the given weeks, blanks included; None when none of them is loaded."""
        ws = [w for w in weeks if w in self.weeks]
        if not ws or not pid:
            return None
        return sum(self.pts.get(pid, {}).get(w, 0.0) for w in ws) / len(ws)


def _eligible(stat: Mapping[str, Any]) -> list[str]:
    return ["G"] if stat.get("pos") == "G" else [s for s in (stat.get("posEligible") or [stat.get("pos", "")]) if s]


def player_weeks(state: SeasonState) -> PlayerWeeks:
    """The weekly table every function here reads, from the cumulative snapshots."""
    scoring = loaders.load_scoring_rules()
    out = PlayerWeeks()
    prev: dict[Pid, Mapping[str, Any]] = {}
    for week in rules.consecutive_weeks(state["player_weeks"]):
        n = gameweek.number(week["label"]) or 0
        out.weeks.append(n)
        for pid, st in week["stats"].items():
            before = prev.get(pid)
            out.gp[pid][n] = st["GP"] - (before["GP"] if before else 0)
            out.pts[pid][n] = st["FPts"] - (before["FPts"] if before else 0)
            elig = _eligible(st)
            slots = ("G",) if elig == ["G"] else ("D", "M", "F")  # any outfielder can be scored in any outfield slot
            out.slot[pid][n] = {s: rules.slot_points(scoring, st, before, s) for s in slots}
            out.week_elig[pid][n] = elig
            out.pos[pid], out.elig[pid], out.name[pid] = (elig[0] if elig else ""), elig, st["name"]
        prev = {**prev, **week["stats"]}
    return out


def _r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None else round(x, nd)


def _mean(xs: Sequence[float]) -> float | None:
    return mean(xs) if xs else None


# ---- managers ------------------------------------------------------------------------------


def claims_with_history(state: SeasonState, pw: PlayerWeeks) -> list[Row]:
    """Every executed claim with two weeks before it and at least two loaded weeks after it, with the added
    player's rate before, after and earlier in the season, and both players' points per week after."""
    last = max(pw.weeks, default=0)
    out = []
    for c in state["claim_pairs"]:
        g = gameweek.number(c.get("gw")) or 0
        if g < 3 or g + MIN_AFTER - 1 > last or not c.get("addPid"):
            continue
        after = range(g, g + AFTER_WEEKS)
        before, _ = pw.rate(c["addPid"], (g - 2, g - 1))
        out.append(
            {
                "manager": c["manager"],
                "gw": g,
                "player": c.get("addPlayer"),
                "bid": float(c.get("bid") or 0),
                "before": before,
                "after": pw.rate(c["addPid"], after)[0],
                "earlier": pw.rate(c["addPid"], range(1, g - 2))[0],
                "add_pw": pw.per_week(c["addPid"], after),
                "drop_pw": pw.per_week(c.get("dropPid"), after),
            }
        )
    return out


def _ranked(rows: list[Row], key: str) -> list[Row]:
    """Rows by `key`, highest first, rows without a value last."""
    return sorted(rows, key=lambda r: (r[key] is None, -float(r[key] or 0)))


def _share_true(flags: Sequence[bool]) -> float | None:
    return _r(sum(flags) / len(flags)) if flags else None


def _chase_row(m: Manager, drops: Sequence[float]) -> Row:
    return {"manager": m, "chase": _r(_mean(drops)), "claims": len(drops), "sample": len(drops) >= MIN_CLAIMS}


def hot_hand(claims: Sequence[Row], managers: Sequence[Manager]) -> Row:
    """Hot claims (a hot fortnight before the claim) against what the player did next; per manager, the chase
    index: the mean drop in points per appearance from the fortnight before a claim to the weeks after it."""
    scored = [c for c in claims if c["before"] is not None and c["after"] is not None]
    rows = [_chase_row(m, [c["before"] - c["after"] for c in scored if c["manager"] == m]) for m in managers]
    return {
        **_hot_summary([c for c in scored if c["before"] >= HOT]),
        "scored": len(scored),
        "managers": _ranked(rows, "chase"),
    }


def _lasted(before: float | None, after: float | None, earlier: float | None) -> float | None:
    """The share of a jump over what the players gave earlier in the season that was still there after the claim."""
    if before is None or after is None or earlier is None or before <= earlier:
        return None
    return min(max((after - earlier) / (before - earlier), 0.0), 1.0)


def _hot_summary(hot: Sequence[Row]) -> Row:
    """The hot claims: how many, the rate before and after, the earlier-season rate, how much of the jump `lasted`, and
    the latest few."""
    before, after = (_r(_mean([c[k] for c in hot])) for k in ("before", "after"))
    earlier = _r(_mean([c["earlier"] for c in hot if c["earlier"] is not None]))
    return {
        "hot": len(hot),
        "before": before,
        "after": after,
        "earlier": earlier,
        "lasted": _lasted(before, after, earlier),
        "recent": [
            {k: c[k] for k in ("manager", "gw", "player", "bid", "before", "after")}
            for c in sorted(hot, key=lambda c: -c["gw"])[:8]
        ],
        "threshold": HOT,
    }


def _move_row(m: Manager, nets: Sequence[float]) -> Row:
    return {
        "manager": m,
        "net": _r(_mean(nets)),
        "gained": _share_true([n > 0 for n in nets]),
        "moves": len(nets),
        "sample": len(nets) >= MIN_CLAIMS,
    }


def add_vs_drop(claims: Sequence[Row], managers: Sequence[Manager]) -> Row:
    """Per manager, the added player's points per week over the next four weeks minus the dropped player's."""
    moves = [c for c in claims if c["add_pw"] is not None and c["drop_pw"] is not None]
    rows = [_move_row(m, [c["add_pw"] - c["drop_pw"] for c in moves if c["manager"] == m]) for m in managers]
    return {
        "moves": len(moves),
        "add": _r(_mean([c["add_pw"] for c in moves])),
        "drop": _r(_mean([c["drop_pw"] for c in moves])),
        "gained": _share_true([c["add_pw"] > c["drop_pw"] for c in moves]),
        "managers": _ranked(rows, "net"),
    }


def _bid_key(player: str | None, dt: str | None) -> str:
    """The same player in the same waiver run: a name key plus the run's date."""
    return re.sub(r"[^a-z]", "", norm_name(player)) + str(dt or "")[:10]


def _contested(state: SeasonState) -> tuple[list[Row], dict[str, list[Row]]]:
    """Paid claims that beat at least one losing bid, with the best losing bid; and the losing bids by key."""
    losing: dict[str, list[Row]] = defaultdict(list)
    for f in state.get("failed_bids") or []:
        losing[_bid_key(f.get("player"), f.get("dt"))].append(dict(f))
    won = []
    for c in state["claim_pairs"]:
        key = _bid_key(c.get("addPlayer"), c.get("dt"))
        if c.get("pool") == "paid_bid" and key in losing:
            second = max(float(f.get("bid") or 0) for f in losing[key])
            won.append({"manager": c["manager"], "key": key, "bid": float(c["bid"]), "second": second})
    return won, losing


def rival_bids(state: SeasonState) -> list[float]:
    """The best losing bid behind every paid claim of the season; 0 for the ones nobody else bid on."""
    won, _losing = _contested(state)
    paid = sum(c.get("pool") == "paid_bid" for c in state["claim_pairs"])
    return [w["second"] for w in won] + [0.0] * (paid - len(won))


def _median(xs: Sequence[float], nd: int = 2) -> float | None:
    return _r(median(xs), nd) if xs else None


def _market_row(m: Manager, won: Sequence[Row], losing: Mapping[str, Sequence[Row]]) -> Row:
    over = [w["bid"] - w["second"] for w in won if w["manager"] == m]
    ratios = [
        float(f.get("bid") or 0) / w["bid"] for w in won if w["bid"] for f in losing[w["key"]] if f.get("manager") == m
    ]
    return {
        "manager": m,
        "won": len(over),
        "overpaid": _r(sum(over), 0),
        "median_over": _median(over, 0),
        "lost": len(ratios),
        "loss_ratio": _median(ratios),
    }


def bid_market(state: SeasonState, managers: Sequence[Manager]) -> Row:
    """What winning a contested claim cost above the best losing bid (the money a sealed bid leaves on the
    table), per winner; and, per loser, how close their losing bids came (losing bid / winning bid)."""
    won, losing = _contested(state)
    spent = sum(w["bid"] for w in won)
    over = [w["bid"] - w["second"] for w in won]
    return {
        "contested": len(won),
        "overpaid": _r(sum(over), 0),
        "median_over": _median(over, 0),
        "share": _r(sum(over) / spent) if spent else None,
        "managers": _ranked([_market_row(m, won, losing) for m in managers], "overpaid"),
    }


# ---- players ---------------------------------------------------------------------------------


def _transitions(pw: PlayerWeeks) -> dict[tuple[bool, bool], int]:
    """Counts of (played week t, played week t+1) over consecutive loaded weeks, for rotation candidates."""
    pairs = {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    for by_week in pw.gp.values():
        if sum(by_week.values()) >= ROTATION_APPS:
            for a, b in zip(pw.weeks, pw.weeks[1:], strict=False):
                pairs[(by_week.get(a, 0) > 0, by_week.get(b, 0) > 0)] += 1
    return pairs


def _missed_last(pw: PlayerWeeks, roster: Sequence[Pid]) -> list[Row]:
    """Players on `roster` with an appearance this season who did not appear in the last loaded week."""
    last = pw.weeks[-1] if pw.weeks else None
    out = [
        {"name": pw.name[p], "pos": pw.pos[p], "apps": sum(pw.gp[p].values())}
        for p in roster
        if p in pw.gp and sum(pw.gp[p].values()) >= 1 and not pw.gp[p].get(last or -1)
    ]
    return sorted(out, key=lambda r: -r["apps"])


def rotation(pw: PlayerWeeks, rosters: Mapping[Manager, Sequence[Pid]]) -> Row:
    """P(plays | played last week) against P(plays | missed last week), for players with ROTATION_APPS+
    appearances; and, by manager, the players on each of the `rosters` who missed the last loaded week."""
    pairs = _transitions(pw)
    played, missed = pairs[(True, True)] + pairs[(True, False)], pairs[(False, True)] + pairs[(False, False)]
    return {
        "after_played": _r(pairs[(True, True)] / played) if played else None,
        "after_missed": _r(pairs[(False, True)] / missed) if missed else None,
        "pairs": played + missed,
        "absent": {m: _missed_last(pw, roster) if pw.weeks else [] for m, roster in rosters.items()},
        "last_week": pw.weeks[-1] if pw.weeks else None,
    }


def _slot_gaps(pw: PlayerWeeks, a: str, b: str) -> list[Row]:
    """Players eligible at both slots with DUAL_APPS+ appearances: points per appearance at `a` minus at `b`."""
    out = []
    for pid, elig in pw.elig.items():
        if a not in elig or b not in elig:
            continue
        weeks = [w for w, g in pw.gp[pid].items() if g > 0 and {a, b} <= set(pw.week_elig[pid][w])]
        apps = sum(pw.gp[pid][w] for w in weeks)
        if apps < DUAL_APPS:
            continue
        gap = sum(pw.slot[pid][w][a] - pw.slot[pid][w][b] for w in weeks) / apps
        out.append({"pid": pid, "name": pw.name[pid], "gap": round(gap, 2), "apps": apps})
    return sorted(out, key=lambda r: -r["gap"])


def _misslots(state: SeasonState, pw: PlayerWeeks) -> dict[Manager, Row]:
    """Per manager, D-eligible starters played in an M slot: how often, and the points that cost."""
    out: dict[Manager, Row] = defaultdict(lambda: {"starts": 0, "cost": 0.0})
    for label, by_mgr in (state.get("lineup_slots") or {}).items():
        n = gameweek.number(label) or 0
        for mgr, slots in by_mgr.items():
            for pid, slot in slots.items():
                pts = pw.slot.get(pid, {}).get(n, {})
                if slot == "M" and "D" in pw.week_elig[pid].get(n, []) and pw.gp[pid].get(n, 0) > 0:
                    out[mgr]["starts"] += 1
                    out[mgr]["cost"] += pts["D"] - pts["M"]
    return out


def _dual_on(roster: Sequence[Pid], dm: Sequence[Row], mf: Sequence[Row]) -> list[Row]:
    """The dual-position players on a roster, each with the two slots compared, but for slots that come out even."""
    told = ((r, slots) for rows, slots in ((dm, "D/M"), (mf, "M/F")) for r in rows if r["pid"] in roster)
    return [{**r, "slots": slots} for r, slots in told if abs(r["gap"]) >= EVEN]


def slot_edge(
    state: SeasonState, pw: PlayerWeeks, managers: Sequence[Manager], rosters: Mapping[Manager, Sequence[Pid]]
) -> Row:
    """D/M players at D against M, and M/F players at M against F; who started D/M players at M, at what cost;
    and, by manager, the dual-position players on each of the `rosters`."""
    dm, mf = _slot_gaps(pw, "D", "M"), _slot_gaps(pw, "M", "F")
    mis = _misslots(state, pw)
    return {
        "dm": {"n": len(dm), "gap": _r(_mean([r["gap"] for r in dm])), "better": _r(_share(dm))},
        "mf": {"n": len(mf), "gap": _r(_mean([r["gap"] for r in mf])), "better": _r(_share(mf))},
        "misslots": sorted(
            [
                {"manager": m, "starts": mis[m]["starts"], "cost": round(mis[m]["cost"], 1)}
                for m in managers
                if m in mis
            ],
            key=lambda r: -r["cost"],
        ),
        "duals": {m: _dual_on(roster, dm, mf) for m, roster in rosters.items()},
    }


def _share(rows: Sequence[Row]) -> float | None:
    return sum(r["gap"] > 0 for r in rows) / len(rows) if rows else None


def positions(pw: PlayerWeeks) -> list[Row]:
    """Per position, for regulars: mean points per appearance, its spread, and how often an appearance is a
    blank (1 point or fewer) or a haul (15 or more)."""
    by_pos: dict[str, list[float]] = defaultdict(list)
    for pid, by_week in pw.gp.items():
        if sum(by_week.values()) < REGULAR_APPS:
            continue
        by_pos[pw.pos[pid]] += [pw.pts[pid][w] / g for w, g in by_week.items() if g > 0]
    out = []
    for p in SLOTS:
        xs = by_pos.get(p, [])
        if len(xs) < 2:
            continue
        m = mean(xs)
        sd = (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5
        out.append(
            {
                "pos": p,
                "n": len(xs),
                "mean": round(m, 2),
                "sd": round(sd, 2),
                "blank": round(sum(x <= 1 for x in xs) / len(xs), 2),
                "haul": round(sum(x >= 15 for x in xs) / len(xs), 2),
            }
        )
    return out


def current_roster(state: SeasonState, manager: Manager) -> list[Pid]:
    """The manager's roster in the newest roster snapshot."""
    rosters = state.get("team_rosters") or {}
    if not rosters:
        return []
    newest = max(rosters, key=lambda label: gameweek.number(label) or 0)
    return list(rosters[newest].get(manager, []))
