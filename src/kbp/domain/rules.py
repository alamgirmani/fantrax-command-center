"""kbp.domain.rules -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

import re

from kbp.ingest.csv_parsers import norm_name


# ---------------------------------------------------------------------------
# Free-agent vs. paid-claim classification, added 2026-09-06.
#
# Fantrax runs two separate paid pools (per the user, 2026-09-06): Free
# Agents clear every weekday Mon-Fri, and after the Friday clear specifically
# any FA still unclaimed becomes free -- no bid, first-come-first-served --
# until 5 minutes before that player's own kickoff. Waivers are a second,
# separate pool clearing only Tue/Thu. The raw claims/drops export doesn't
# label which pool a row came from -- every add is a plain "Claim" -- so this
# was flagged as an open data gap the same day.
#
# The user then proposed a rule to close that gap: a $0 Bid IS the free
# post-Friday-clear pickup. Verified against every one of this season's 75
# real claim pairs before encoding it (never take a proposed rule on faith --
# same discipline as every other correction in this project): zero
# exceptions. All 19 $0-bid claims land Friday-after-18:30 through Monday
# (the free-pickup window); all 56 nonzero-bid claims land at exactly 18:30
# on a Tue/Wed/Thu/Fri (the shared competitive-batch-clear time). A paid
# claim still can't be split between the FA pool and the Waiver pool from
# this data alone (both clear as a competitive bid) -- that finer distinction
# stays an open gap -- but "free pickup vs. paid bid" is now a verified,
# confident signal.
def classify_claim_pool(bid):
    """bid: the Bid value off a raw claim/drop row (0.0 if blank/missing).
    Returns 'free_pickup' for a $0 bid (the post-Friday-clear free-agent
    grab), 'paid_bid' otherwise (a competitive bid -- FA pool Mon-Fri or
    Waiver pool Tue/Thu, indistinguishable from bid amount alone)."""
    return "free_pickup" if not bid else "paid_bid"


def _build_trade_event(rows, players_index, season_fpts_fn):
    name_idx = {norm_name(p.get("name")): pid for pid, p in players_index.items()}
    teams = [t for t in dict.fromkeys([r["from"] for r in rows] + [r["to"] for r in rows]) if t != "(Drop)"]
    assets = []
    for r in rows:
        bm = re.search(r"Budget Amount:?\s*\$?([\d.]+)", r["player"] or "", re.I)
        if bm:
            assets.append({"type": "budget", "amount": float(bm.group(1)), "from": r["from"], "to": r["to"]})
            continue
        pid = name_idx.get(norm_name(r["player"]))
        pl = players_index.get(pid) if pid else None
        assets.append(
            {
                "type": "player",
                "player": r["player"],
                "team": r["playerTeam"],
                "pos": r["pos"],
                "from": r["from"],
                "to": r["to"],
                "fairValue": pl.get("fairValue") if pl else None,
                "fpts": season_fpts_fn(pid) if pid else None,
            }
        )
    return {"dt": rows[0]["dateRaw"], "gw": rows[0]["gw"], "teams": teams, "assets": assets}


def group_trades(rows, players_index, season_fpts_fn):
    executed = [r for r in rows if r["gw"] != ""]
    failed_raw = [r for r in rows if r["gw"] == ""]

    def by_dt(lst):
        g = {}
        for r in lst:
            g.setdefault(r["dateRaw"], []).append(r)
        return list(g.values())

    return {
        "events": [_build_trade_event(g, players_index, season_fpts_fn) for g in by_dt(executed)],
        "failedEvents": [_build_trade_event(g, players_index, season_fpts_fn) for g in by_dt(failed_raw)],
    }


# ---------------------------------------------------------------------------
# Starting XI accuracy check (NEW — user supplies the starting 11 in chat text)
# ---------------------------------------------------------------------------

# Fantrax active-roster legal shape for this league (per SWOT prose: "3-5 active
# defenders", "3-max active forwards" mentioned for EU's roster) — used only to
# label a position group, not to enforce a hard formation rule here.
POS_ORDER = ["G", "D", "M", "F"]


def match_starters_to_pids(starter_names, players_index):
    """starter_names: list[str] of plain-text player names as the user typed them.
    Returns (matched: {pid: name}, unmatched: [name])."""
    name_idx = {norm_name(p.get("name")): pid for pid, p in players_index.items()}
    matched, unmatched = {}, []
    for nm in starter_names:
        pid = name_idx.get(norm_name(nm))
        if pid:
            matched[pid] = nm
        else:
            unmatched.append(nm)
    return matched, unmatched


def starting_xi_report(manager, roster_pids, starter_pids, week_stats, players_index, prior_week_stats=None):
    """Computes: team FPts from just the starting 11 (auto-sub corrected — see
    below), which started players' real-world no-shows were auto-subbed
    (`autoSubs`), which started players were outscored by a same-position
    bench player that week purely descriptively (`benchOutscored`), and which
    bench players outscored a starter at their position (`undervaluedBench`).

    METHODOLOGY (corrected AGAIN 2026-08-27, per the user directly refuting
    the previous same-day "kickoff order" correction below): a roster slot
    locks 5 minutes before THAT PLAYER'S OWN kickoff, but that cuts BOTH
    ways — a bench player also locks 5 minutes before HIS OWN kickoff, at
    which point his slot (bench) is frozen too. To swap bench player B into
    the XI for starter A, the move has to happen before BOTH locks — i.e.
    before whichever of A's or B's kickoff comes FIRST. But B hasn't played
    yet at that point (his match hasn't kicked off), so his actual score is
    never knowable at the moment the swap would still be legal. There is
    therefore NO case where "bench player B outscored starter A" was ever
    foreseeable/actionable at selection time — the previous revision's
    "kickoff order" framing was wrong (it assumed a manager could react to
    B's own completed match to bench A, but by the time B's match is done, B
    is already locked out of being moved). This reverts to the 2026-08-26
    correction's purely descriptive framing for `benchOutscored`: never a
    critique of the manager's decision. The season-long bench-watch trend
    (`update_bench_watch`) remains the one fair read — a player who keeps
    doing it is a real signal even though no single week's cameo was
    foreseeable.

    NEW (2026-08-27): this league runs an auto-sub rule the user described —
    if a started player never features at all in the real match (an unused
    substitute or completely out of the matchday squad, i.e. zero real-world
    minutes), Fantrax automatically swaps them out at the end of the
    gameweek for the highest-scoring LIKE-FOR-LIKE-position bench player.
    The manager doesn't choose the replacement and can't prevent it — this
    is Fantrax's own scoring engine running, not a lineup decision, so it
    must never be framed as a manager mistake. `featured()` detects a
    real-world no-show via that gameweek's GP delta (0 = didn't play at
    all); `autoSubs` records what got swapped, and `teamPtsFromXI` reflects
    the auto-subbed total (so it matches what Fantrax itself would report,
    not the naive as-selected XI)."""

    starters = [pid for pid in roster_pids if pid in starter_pids]
    bench = [pid for pid in roster_pids if pid not in starter_pids]
    starter_rows = [_xi_row(pid, week_stats, prior_week_stats, players_index) for pid in starters]
    bench_rows = [_xi_row(pid, week_stats, prior_week_stats, players_index) for pid in bench]

    effective_starter_rows, auto_subs = _apply_auto_subs(starter_rows, bench_rows)
    bench_outscored = _bench_outscored(starter_rows, bench_rows, {a["starterOut"]["pid"] for a in auto_subs})
    # one entry per bench player, however many starters he outscored
    undervalued_bench = list({e["benchBeat"]["pid"]: e["benchBeat"] for e in bench_outscored}.values())

    return {
        "manager": manager,
        "teamPtsFromXI": round(sum(r["pts"] for r in effective_starter_rows), 2),
        "starters": starter_rows,
        "bench": bench_rows,
        "autoSubs": auto_subs,
        "benchOutscored": bench_outscored,
        "undervaluedBench": undervalued_bench,
    }


def _week_pts(pid, week_stats, prior_week_stats):
    cur = week_stats.get(pid)
    if not cur:
        return 0.0
    if prior_week_stats is None:
        return cur["FPts"]
    prior = prior_week_stats.get(pid)
    return cur["FPts"] - (prior["FPts"] if prior else 0.0)


def _featured(pid, week_stats, prior_week_stats):
    """True if the player recorded at least one real-world appearance THIS gameweek (GP delta >= 1 vs the
    prior snapshot, or GP >= 1 outright in the first loaded week). False means an unused substitute or out of
    the matchday squad: the trigger for this league's auto-sub rule."""
    cur = week_stats.get(pid)
    if not cur:
        return False
    cur_gp = cur.get("GP", 0)
    if prior_week_stats is None:
        return cur_gp >= 1
    return (cur_gp - (prior_week_stats.get(pid) or {}).get("GP", 0)) >= 1


def _xi_row(pid, week_stats, prior_week_stats, players_index):
    p = players_index.get(pid, {})
    return {
        "pid": pid,
        "name": p.get("name", pid),
        "pos": p.get("pos", ""),
        "pts": round(_week_pts(pid, week_stats, prior_week_stats), 2),
        "featured": _featured(pid, week_stats, prior_week_stats),
    }


def _pos_group(row):
    return (row["pos"] or "")[:1]


def _apply_auto_subs(starter_rows, bench_rows):
    """Each non-featuring starter is replaced by the best-scoring like-for-like bench player not already used.
    With no cover available he stays in the XI. Returns (effective XI rows, [{starterOut, benchIn}])."""
    auto_subs, used, effective = [], set(), []
    for s in starter_rows:
        if s["featured"]:
            effective.append(s)
            continue
        candidates = [b for b in bench_rows if _pos_group(b) == _pos_group(s) and b["pid"] not in used]
        if not candidates:
            effective.append(s)
            continue
        best = max(candidates, key=lambda b: b["pts"])
        auto_subs.append({"starterOut": s, "benchIn": best})
        used.add(best["pid"])
        effective.append(best)
    return effective, auto_subs


def _bench_outscored(starter_rows, bench_rows, auto_subbed_out_pids):
    """Purely descriptive: bench players who scored more than a same-position starter this week, excluding
    starters handled by an auto-sub (a different, automatic story). NOT a critique: see the methodology note
    on starting_xi_report for why this is never knowable at selection time."""
    out = []
    for s in starter_rows:
        if s["pid"] in auto_subbed_out_pids:
            continue
        beaters = [b for b in bench_rows if _pos_group(b) == _pos_group(s) and b["pts"] > s["pts"]]
        if beaters:
            best = max(beaters, key=lambda b: b["pts"])
            out.append({"started": s, "benchBeat": best, "ptsDiff": round(best["pts"] - s["pts"], 2)})
    return out


def update_bench_watch(state, gw_label, starting_xi_reports):
    """Tracks, across gameweeks, how many times each (manager, player) has
    quietly outscored a starter at their position from the bench. A single
    week of this is noise (see the caveat on starting_xi_report — could just
    be an unpredictable sub cameo); a player who does it repeatedly is a real,
    fairly-knowable signal that they've become selection-worthy, which the
    per-gameweek check alone can't distinguish from one-off luck.
    state['bench_watch'][mgr][pid] = {name, pos, weeksFlagged, gws: [gwLabel,...]}"""
    state.setdefault("bench_watch", {})
    for mgr, rep in starting_xi_reports.items():
        state["bench_watch"].setdefault(mgr, {})
        for b in rep.get("undervaluedBench", []):
            pid = b["pid"]
            entry = state["bench_watch"][mgr].setdefault(
                pid, {"name": b["name"], "pos": b["pos"], "weeksFlagged": 0, "gws": []}
            )
            if gw_label not in entry["gws"]:
                entry["gws"].append(gw_label)
                entry["weeksFlagged"] = len(entry["gws"])
            entry["name"] = b["name"]  # keep name current in case of a data refresh
    return state


# ---------------------------------------------------------------------------
# Player live metrics (mirrors metricsFor) — cost-points / fair-value use
# ---------------------------------------------------------------------------


def _canon_gw_label(v):
    """Normalizes a gameweek reference to 'GW<n>' form. The claims/trades
    files store the raw 'Gameweek' column as a bare number ('2'), while
    player_weeks snapshots are labeled 'GW2' by the weekly driver -- without
    this the two never match and points_since_acquisition always falls back
    to the full-season baseline."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    m = re.search(r"(\d+)", s)
    return f"GW{m.group(1)}" if m else s


def points_since_acquisition(pid, acquired_gw, player_weeks):
    """Cumulative live FPts a player has put up SINCE a given manager acquired
    them off waivers -- not their season-cumulative total, which could include
    points scored before they were on this manager's roster (e.g. GW1 output
    while they were still a free agent, or on someone else's team). Finds the
    cumulative-FPts snapshot from the gameweek immediately before
    `acquired_gw` as the baseline (0 if no such snapshot exists -- e.g. they
    hadn't played yet) and subtracts it from the latest cumulative snapshot.
    Added 2026-08-26 per the user: waiver cost-efficiency should be evaluated
    on points gained AFTER acquiring the player, full stop."""
    if not player_weeks:
        return 0.0
    acquired_gw = _canon_gw_label(acquired_gw)
    labels = [w["label"] for w in player_weeks]
    latest_row = player_weeks[-1]["stats"].get(pid)
    latest_fpts = latest_row["FPts"] if latest_row else 0.0

    if acquired_gw in labels:
        idx = labels.index(acquired_gw)
        baseline_week = player_weeks[idx - 1] if idx > 0 else None
        baseline_fpts = baseline_week["stats"].get(pid, {}).get("FPts", 0.0) if baseline_week else 0.0
        return round(max(latest_fpts - baseline_fpts, 0.0), 2)

    # acquired_gw hasn't been loaded yet. Common case: a claim processed
    # "for GW2" while only GW1 stats exist yet (Fantrax claims execute for
    # the UPCOMING gameweek) -- this manager hasn't owned the player for any
    # loaded week, so the honest answer is 0, not the full season total
    # (which would wrongly credit points scored before the claim took
    # effect). Only fall back to the full-season total when the acquisition
    # can't be placed at all (e.g. predates every week we have loaded).
    def _gw_num(label):
        m = re.search(r"(\d+)", label or "")
        return int(m.group(1)) if m else None

    acquired_num, latest_num = _gw_num(acquired_gw), _gw_num(labels[-1])
    if acquired_num is not None and latest_num is not None and acquired_num > latest_num:
        return 0.0
    return round(max(latest_fpts, 0.0), 2)


# ---------------------------------------------------------------------------
# Asset timeline / drop-pattern analysis — added 2026-08-27 per the user's
# request for a new tab: "tracks players movement right from auction along
# with points scored until the time they were dropped... total points as
# well as points gained by the manager rostering the players... insights
# into drop patterns... who's holding it too long or who's getting value by
# holding it too long or cutting off the loss early."
# ---------------------------------------------------------------------------


def points_between(pid, start_gw, end_gw, player_weeks, start_inclusive=False, end_inclusive=False):
    """Cumulative FPts scored by pid within a gameweek window, using the
    season-cumulative snapshots already stored per gameweek in player_weeks.
    end_gw=None means through the latest loaded week (inclusive, regardless
    of end_inclusive — there's no "event" at the latest week, just the edge
    of loaded data).

    Both start_gw and end_gw are gw LABELS attached to a real transaction
    ("added for GW2", "dropped for GW2") — per Fantrax's own mechanics, now
    fully resolved by the user (2026-09-06, correcting/superseding the
    2026-08-27 "Mon-Thu bidding, Friday batch clear" simplification that was
    on record here before). There are actually TWO separate paid pools, not
    one:
      - FREE AGENTS: bid-based, clears every weekday Mon/Tue/Wed/Thu/Fri.
        After the FRIDAY clear specifically, any FA still unclaimed becomes
        free — no bid, first-come-first-served — right up until 5 minutes
        before that player's own real-world kickoff.
      - WAIVERS: also bid-based, but clears only Tuesday and Thursday.
        A player enters the waiver pool (as opposed to the open FA pool) the
        moment their own 5-minutes-before-kickoff lock passes.
    Fantrax's claims/drops export doesn't currently label which of the two a
    given row came from (both show up as a plain "Claim" type — see
    parse_claims_file/pair_claims) — a real, still-open data gap, not
    something this module guesses at. What DOES stay true regardless of
    which pool a transaction cleared through, and is all the logic below
    actually depends on: every clear happens before the labeled gameweek's
    own matches (bidding/clearing is always a pre-kickoff process on both
    pools), so a transaction labeled "for gameweek N" takes effect BEFORE gameweek N's
    games are played. That makes the natural boundary for both ends of a
    window EXCLUSIVE of the labeled gw's own week-before-value, i.e. the
    baseline is cumulative FPts through gw N-1: an acquisition "for GW N"
    correctly picks up GW N's own production (baseline excludes N, so N
    onward is counted); a departure "for GW N" correctly does NOT get
    credit for GW N's production (the same exclusive-of-N boundary applied
    as the window's END instead of its START) — ownership already moved on
    before those games were played. This is what makes a departing stint's
    points and the next owner's (or post-drop) points partition cleanly
    with no overlap and no gap, for any transaction bound by the standard
    waiver cycle. start_inclusive/end_inclusive default to this convention
    (False = exclusive-of-the-labeled-gw); pass True only for a boundary
    that is NOT a waiver-cycle transaction and genuinely should include the
    labeled gw itself (not currently used by any caller, kept for
    generality).

    Gameweek labels are compared by their NUMERIC value, not string order
    ('GW10' < 'GW2' lexicographically, which would be wrong).

    Both idx_through/idx_before below degrade gracefully when a boundary's
    labeled gw is ahead of every loaded week — they just resolve to the
    latest loaded week instead, on the reasoning already established and
    verified elsewhere in this module (points_since_acquisition): a
    transaction dated ahead of loaded data hasn't had a chance to produce
    anything YET, so 0 (not an "unknown" placeholder) is the honest answer.
    So this only returns None when there is literally no loaded data at
    all (player_weeks is empty)."""
    if not player_weeks:
        return None
    nums = [_gw_num(w["label"]) for w in player_weeks]

    if end_gw is None:
        # No explicit end event (through the latest loaded week): always inclusive, there is no
        # transaction boundary to be exclusive of.
        end_idx = len(nums) - 1
    else:
        end_idx = _boundary_index(nums, _gw_num(end_gw) if end_gw else None, end_inclusive)
    start_num = _gw_num(start_gw) if start_gw else None
    start_idx = None if start_num is None else _boundary_index(nums, start_num, start_inclusive)

    end_val = _cumulative_fpts(player_weeks, end_idx, pid)
    start_val = _cumulative_fpts(player_weeks, start_idx, pid)
    return round(max(end_val - start_val, 0.0), 2)


def _gw_num(label):
    """'GW10' -> 10; None when there is no number in the label."""
    if label is None:
        return None
    m = re.search(r"(\d+)", str(label))
    return int(m.group(1)) if m else None


def _boundary_index(nums, target_num, inclusive):
    """Index of the last loaded week at or before (inclusive) / strictly before the target gameweek number.
    An inclusive search with no target means the latest numbered week; an exclusive one finds nothing."""
    best = None
    for i, n in enumerate(nums):
        if n is None:
            continue
        if inclusive:
            if target_num is None or n <= target_num:
                best = i
        elif target_num is not None and n < target_num:
            best = i
    return best


def _cumulative_fpts(player_weeks, idx, pid):
    return player_weeks[idx]["stats"].get(pid, {}).get("FPts", 0.0) if idx is not None else 0.0


def dropped_at_label(gw):
    """Human-accurate 'dropped at' phrasing for a stint's endGw label,
    added 2026-08-28 per the user: 'I still need an accurate dropped at,
    can be GWx or between GWx and GWx+1 or before GW1.' A bare 'GWx' is
    misleading for a DROP specifically -- per the same exclusive-boundary
    convention points_between() already uses (Fantrax clears waivers
    Fri, before that gameweek's own games), a drop labeled 'for GWx' took
    effect BEFORE GWx's games, so 'GWx' alone reads as 'still theirs
    through GWx' when the truth is the opposite. This renders the honest
    version: 'before GW1' for the season's very first labeled drop
    (nothing earlier to be 'between'), otherwise 'between GW{x-1} and
    GW{x}'. Acquisitions don't need this treatment -- 'for GWx' is already
    an unambiguous positive statement (production starts counting AT GWx)
    -- so only drop-side callers should use this."""
    if gw is None:
        return None
    m = re.search(r"(\d+)", str(gw))
    if not m:
        return str(gw)
    n = int(m.group(1))
    return "before GW1" if n <= 1 else f"between GW{n - 1} and GW{n}"
