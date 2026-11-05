"""kbp.analytics.movement -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

from datetime import datetime

from kbp.analytics.players import recent_window_avg
from kbp.domain.rules import classify_claim_pool, points_between
from kbp.ingest.csv_parsers import canon_mgr, norm_name
from kbp.league import DEPARTED_PLAYERS


def pair_claims(rows, players_index, season_fpts_fn):
    """players_index: {pid: {...}} (fairValue/verdict/name lookup).
    season_fpts_fn: pid -> float|None, latest-week FPts for that player."""
    name_idx = {norm_name(p.get("name")): pid for pid, p in players_index.items()}

    def find_pid(name):
        return name_idx.get(norm_name(name))

    executed = [r for r in rows if r["gw"] != ""]
    # A claim with no gameweek is one that lost the bid. Dates become strings here, the form the state stores.
    failed_bids = [{**r, "dt": str(r["dt"]) if r["dt"] else ""} for r in rows if r["gw"] == "" and r["type"] == "Claim"]
    by_mgr = {}
    for r in executed:
        by_mgr.setdefault(r["manager"], []).append(r)

    pairs, unmatched = [], []
    for mgr, g in by_mgr.items():
        g = sorted(g, key=lambda r: (r["dt"] or datetime.min, r["__i"]))
        claims = [r for r in g if r["type"] == "Claim"]
        drops = [r for r in g if r["type"] == "Drop"]
        n = min(len(claims), len(drops))
        for i in range(n):
            c, d = claims[i], drops[i]
            add_pid, drop_pid = find_pid(c["player"]), find_pid(d["player"])
            add_p = players_index.get(add_pid) if add_pid else None
            drop_p = players_index.get(drop_pid) if drop_pid else None
            pairs.append(
                {
                    "manager": mgr,
                    "dt": c["dt"].isoformat() if c["dt"] else None,
                    "gw": c["gw"],
                    "bid": c["bid"],
                    "pool": classify_claim_pool(c["bid"]),
                    "addPlayer": c["player"],
                    "addTeam": c["playerTeam"],
                    "addPos": c["pos"],
                    "addPid": add_pid,
                    "dropPlayer": d["player"],
                    "dropTeam": d["playerTeam"],
                    "dropPos": d["pos"],
                    "dropPid": drop_pid,
                    "addFairValue": add_p.get("fairValue") if add_p else None,
                    "addVerdict": add_p.get("verdict") if add_p else None,
                    "dropFairValue": drop_p.get("fairValue") if drop_p else None,
                    "addFPts": season_fpts_fn(add_pid) if add_pid else None,
                    "dropFPts": season_fpts_fn(drop_pid) if drop_pid else None,
                }
            )
        for i in range(n, len(claims)):
            unmatched.append(
                {"manager": mgr, "type": "Claim-only", "player": claims[i]["player"], "bid": claims[i]["bid"]}
            )
        for i in range(n, len(drops)):
            unmatched.append({"manager": mgr, "type": "Drop-only", "player": drops[i]["player"]})

    pairs.sort(key=lambda p: p["dt"] or "", reverse=True)
    return {"pairs": pairs, "unmatched": unmatched, "failedBids": failed_bids}


# ---------------------------------------------------------------------------
# holding-too-long watch
#
# Redesigned 2026-09-09 per the user's direct pushback on the first version:
# "If the player is still performing well and is still trending down, maybe
# there has to be a threshold on both metrics? Cost and output are always 2
# axes." The original version flagged anything tagged "Trending down" by
# player_traits() with NOTHING else gating it -- and that tag is just a
# slope on a 3-data-point line once min_weeks gameweeks are loaded, so at
# GW3 it flagged 63 of the league's ~180 rostered players, including Rayan
# Cherki (19.5 FPts/GW), Cole Palmer (16.8), and Bukayo Saka (14.5) -- three
# of the best attacking players in the pool, "trending down" only because
# their own opening stretch was a hard act to follow. None of those are a
# sunk-cost problem; a big name having a slightly-worse-than-blistering week
# is normal variance, not a mistake to fix.
#
# Two real gates now stand between "trending down" and "flagged":
#   1. COST -- a stint's bid must clear SUNK_COST_MIN_BID. A $1-3 waiver
#      flier trending down isn't sunk cost, there was nothing meaningfully
#      sunk; this card is about the psychological/roster-spot cost of NOT
#      cutting something real money went into.
#   2. OUTPUT LEVEL, not direction -- the player's own RECENT (last-3-GW,
#      not season-long) average must have actually fallen BELOW what's
#      sitting unclaimed on the waiver wire right now at the same position
#      (replacement_fpg_by_pos, from replacement_fpg_by_position() above).
#      This is the sharpest, least-obvious part: it's not "is this player
#      declining" but "is a free upgrade already available and you haven't
#      taken it" -- a real, actionable, and genuinely hidden signal (nobody
#      else in the league is diffing their bench against the live waiver
#      wire player-by-player every week).
# A player can be trending down hard and still clear both gates easily
# (Saka/Cherki/Palmer all do -- their recent output is still far above any
# available replacement) -- correctly excluded. Severity is cost * gap (both
# axes multiplied, not read separately) so a big-money bust that's also
# badly underwater sorts above a cheap claim that's only slightly underwater.
#
# 2026-09-09, moved here from build_player_movement.py: this function was
# ALSO imported and called by build_bias_map_live.py (its "drop-pattern
# personality" card feeds every manager's Impatient/Sunk-cost-risk verdict
# off the same 'cold holds' count) -- but that call site was still on the
# OLD 2-argument signature when the cost/replacement-level gates were added,
# meaning Bias Map's manager verdicts league-wide were still being computed
# off the pre-fix, 63-false-positive version even after Player Movement was
# corrected. The user caught this by asking "was the fix universally
# applied?" the same session. Moved to live_pipeline.py (rather than one
# builder importing internals from a sibling builder, the fragile pattern
# that let this drift happen) so every consumer shares one implementation
# and one correctness bar going forward.
SUNK_COST_MIN_BID = 5.0


def holding_too_long_watch(timeline, traits_result, player_weeks, replacement_fpg_by_pos):
    if not traits_result.get("ready"):
        return {
            "ready": False,
            "weeksLoaded": traits_result.get("weeksLoaded", 0),
            "weeksNeeded": traits_result.get("weeksNeeded", 3),
            "rows": [],
        }
    trending_down = {t["pid"]: t for t in traits_result["traits"] if "Trending down" in t["tags"]}
    rows = []
    for pid, t in timeline.items():
        if not t["stints"]:
            continue
        last = t["stints"][-1]
        if not (last["ongoing"] and pid in trending_down):
            continue
        cost = last.get("bid") or 0.0
        if cost < SUNK_COST_MIN_BID:
            continue  # nothing real sunk -- routine churn, not a bias to flag
        pos_primary = (t["pos"] or "").split(",")[0].strip()
        repl = replacement_fpg_by_pos.get(pos_primary)
        recent_avg = recent_window_avg(pid, player_weeks, n=3)
        if recent_avg is None or repl is None or recent_avg >= repl:
            continue  # still outproducing the best thing available on waivers -- not a mistake yet
        tr = trending_down[pid]
        gap = repl - recent_avg
        rows.append(
            {
                "name": t["name"],
                "pos": t["pos"],
                "posEligible": t.get("posEligible") or [],
                "owner": last["owner"],
                "startGw": last["startGw"],
                "cost": cost,
                "recentAvg": round(recent_avg, 2),
                "replacementFpg": round(repl, 2),
                "gap": round(gap, 2),
                "trendPct": tr["trendPct"],
                "seasonAvg": tr["avg"],
                "severity": round(cost * gap, 1),
            }
        )
    rows.sort(key=lambda r: -r["severity"])
    return {"ready": True, "rows": rows}


def _live_identities(player_weeks):
    """{pid: name/pos/posEligible/team} from the loaded gameweek stats, latest week winning. The player index
    comes from the draft-day files, so players who were never in them (waiver finds) are only known here."""
    out = {}
    for wk in player_weeks or []:
        for pid, d in wk["stats"].items():
            out[pid] = {k: d.get(k) for k in ("name", "pos", "posEligible", "team")}
    return out


def build_asset_timeline(state, players_orig, players_current, draft_picks=None):
    """Reconstructs each player's full ownership history this season —
    auction origin through every waiver claim/drop and trade — to power the
    Player Movement tab. `players_orig` MUST be a fresh, UNPATCHED
    build_players_index() call (draft-day truth: original owner + bid for
    all 180 drafted players) — apply_ownership_updates overwrites
    owner/bid/acquisition in place as a player churns, so the original
    drafter is otherwise unrecoverable from the patched index once a player
    has moved even once. `players_current` is the normal PATCHED index
    (current-owner truth), used only to read final status.

    Returns {pid: {name, pos, team, currentOwner, currentStatus, stints:
    [{owner, type, startGw, endGw, bid, pts, ongoing}, ...] (chronological),
    totalPts, postDropPts}}. `postDropPts` is points scored since the
    player's most recent departure if they're CURRENTLY a free agent (None
    if currently rostered by someone). Only covers players who have had at
    least one transaction (drafted, claimed, or traded) — a pure, never-
    drafted, never-claimed free agent has no story to tell here and is
    correctly omitted."""
    player_weeks = state.get("player_weeks") or []
    events = {}  # pid -> [(dt_sortkey, kind, manager_or_None, gw, bid), ...]

    # The auction. Fantrax's draft record is authoritative: the draft-day player index is built from rosters
    # taken after the first cuts, so a player drafted and released before GW1 shows there as undrafted.
    picks = draft_picks or [
        {"manager": p.get("owner"), "bid": p.get("bid"), "playerId": pid}
        for pid, p in players_orig.items()
        if p.get("owned")
    ]
    for pick in picks:
        events.setdefault(pick["playerId"], []).append(("", "auction", pick["manager"], None, pick["bid"]))

    for pair in state.get("claim_pairs") or []:
        dt = pair.get("dt") or ""
        if pair.get("addPid"):
            events.setdefault(pair["addPid"], []).append(
                (dt, "waiver_add", pair["manager"], pair.get("gw"), pair.get("bid"))
            )
        if pair.get("dropPid"):
            events.setdefault(pair["dropPid"], []).append((dt, "drop", None, pair.get("gw"), None))

    for evt in state.get("trade_events") or []:
        dt = evt.get("dt") or ""
        for asset in evt.get("assets", []):
            if asset.get("type") != "player":
                continue
            pid = next((cand for cand, pl in players_orig.items() if pl.get("name") == asset.get("player")), None)
            if pid:
                events.setdefault(pid, []).append((dt, "trade_in", asset.get("to"), evt.get("gw"), None))

    live = _live_identities(player_weeks)
    timeline = {}
    for pid, evs in events.items():
        evs.sort(key=lambda e: e[0])
        p_orig = players_orig.get(pid, {})
        p_cur = players_current.get(pid) or live.get(pid, {})  # waiver-only players are not in the index
        stints = []
        cur_owner = cur_type = cur_start_gw = cur_bid = None
        for dt, kind, mgr, gw, bid in evs:
            if kind in ("auction", "waiver_add", "trade_in"):
                if mgr == cur_owner:
                    # Same manager "re-claims" a player they already own —
                    # a real pattern in the raw export (e.g. a roster-slot
                    # correction claim), not an actual drop-and-reacquire.
                    # Treat as a no-op rather than splitting into two stints
                    # (which would misreport a clean hold as a churn event
                    # and could double-count points across the artificial
                    # boundary). The stint's original start/type/bid stand.
                    continue
                if cur_owner is not None:  # a genuine ownership change without an explicit drop event first
                    stints.append(
                        {
                            "owner": cur_owner,
                            "type": cur_type,
                            "startGw": cur_start_gw,
                            "endGw": gw,
                            "bid": cur_bid,
                            "ongoing": False,
                        }
                    )
                cur_owner, cur_type, cur_start_gw, cur_bid = mgr, kind, gw, bid
            elif kind == "drop" and cur_owner is not None:
                stints.append(
                    {
                        "owner": cur_owner,
                        "type": cur_type,
                        "startGw": cur_start_gw,
                        "endGw": gw,
                        "bid": cur_bid,
                        "ongoing": False,
                    }
                )
                cur_owner = cur_type = cur_start_gw = cur_bid = None
        if cur_owner is not None:
            stints.append(
                {
                    "owner": cur_owner,
                    "type": cur_type,
                    "startGw": cur_start_gw,
                    "endGw": None,
                    "bid": cur_bid,
                    "ongoing": True,
                }
            )

        for s in stints:
            s["pts"] = points_between(pid, s["startGw"], s["endGw"], player_weeks)

        # Free-agent gaps: for every COMPLETED stint, how many points pid
        # scored in the window between that stint ending and the next one
        # starting (or, if nobody's claimed them since, through the latest
        # loaded week). This is real production that belongs to neither the
        # outgoing nor the (not yet arrived) incoming manager — and it's
        # exactly the "the player already broke out AS A FREE AGENT, which
        # is why a bidding war followed" window (e.g. a player drafted then
        # cut before a ball was kicked, who then puts up a big week
        # unrostered before someone claims him). Attached directly on each
        # non-ongoing stint as gapPts/gapClaimedBy so drop_pattern_summary
        # and the Player Movement tab can render it without a second,
        # separately-indexed structure to keep in sync.
        for i, s in enumerate(stints):
            if s["ongoing"]:
                continue
            nxt = stints[i + 1] if i + 1 < len(stints) else None
            gap_end_gw = nxt["startGw"] if nxt else None
            s["gapPts"] = points_between(pid, s["endGw"], gap_end_gw, player_weeks)
            s["gapClaimedBy"] = nxt["owner"] if nxt else None

        total_pts = None
        if player_weeks:
            latest = player_weeks[-1]["stats"].get(pid)
            total_pts = latest["FPts"] if latest else 0.0

        owner_now = stints[-1]["owner"] if stints and stints[-1]["ongoing"] else None
        current_status = f"Rostered by {owner_now}" if owner_now else "Free agent"
        post_drop_pts = None
        if not owner_now and stints:
            # Currently unowned => the last stint is always the completed
            # one whose gapPts (computed above) already IS "points scored
            # since leaving" (nothing claimed them since, so gap_end_gw was
            # None and it ran through the latest loaded week). Just reuse
            # it rather than recomputing.
            post_drop_pts = stints[-1].get("gapPts")

        timeline[pid] = {
            # pos/team: prefer the PATCHED/current index (p_cur), which is
            # kept live-refreshed by refresh_positions_from_live_stats() --
            # fixed 2026-09-09 after this previously read p_orig FIRST
            # (the deliberately-unpatched draft-day snapshot), silently
            # making the live-refresh fix dead code for every player whose
            # pos/team had actually changed since draft day (e.g. Jack
            # Hinshelwood tagged 'D' here despite being a midfielder).
            "name": p_orig.get("name") or p_cur.get("name"),
            "pos": p_cur.get("pos") or p_orig.get("pos"),
            "posEligible": p_cur.get("posEligible") or p_orig.get("posEligible") or [],
            "team": p_cur.get("team") or p_orig.get("team"),
            "currentOwner": owner_now,
            "currentStatus": current_status,
            "stints": stints,
            "totalPts": total_pts,
            "postDropPts": post_drop_pts,
        }
    return timeline


def drop_pattern_summary(timeline):
    """Per-manager drop-discipline read from the asset timeline: how many
    times they've cut a player, how many points those players produced
    while rostered vs. after being let go (the 'regret' number — high means
    they walked away from a player who then kept producing; low/zero means
    the cut looks clean so far), and points gained from every add they've
    ever made (not just what's still on their roster).

    'Regret' = the FA-window gap production (gapPts — what the player did
    immediately after this drop, before anyone claimed them) PLUS whatever
    the next owner then went on to score with them, if anyone did. Both
    halves matter: a player who breaks out while still unclaimed (nobody's
    "gain" yet, but a real signal the drop was premature) needs to count
    just as much as one who broke out on a rival's roster — otherwise a
    drop-then-still-sits-as-FA case (or one where the claimer hasn't
    produced yet in loaded data) silently shows zero regret even though
    real production already happened. Returns {manager: {numDrops,
    totalHeldPts, totalPostDropPts, avgPostDropPts, regretDrops:
    [{name,pos,heldPts,gapPts,nextOwnerPts,postPts,gw,claimedBy}, ...]
    sorted worst-first, numAdds, totalAddedPts}}."""
    out = {}
    for pid, t in timeline.items():
        stints = t["stints"]
        for i, s in enumerate(stints):
            if s["owner"] is None:
                continue
            mgr = s["owner"]
            d = out.setdefault(
                mgr,
                {
                    "numDrops": 0,
                    "totalHeldPts": 0.0,
                    "totalPostDropPts": 0.0,
                    "regretDrops": [],
                    "numAdds": 0,
                    "totalAddedPts": 0.0,
                },
            )
            if s["type"] in ("waiver_add", "trade_in"):
                d["numAdds"] += 1
                d["totalAddedPts"] += s["pts"] or 0.0
            if not s["ongoing"]:
                d["numDrops"] += 1
                held_pts = s["pts"] or 0.0
                d["totalHeldPts"] += held_pts
                gap_pts = s.get("gapPts") or 0.0
                next_pts = (stints[i + 1]["pts"] if i + 1 < len(stints) else None) or 0.0
                post_pts = gap_pts + next_pts
                d["totalPostDropPts"] += post_pts
                if post_pts > 0 and t["name"] not in DEPARTED_PLAYERS:
                    d["regretDrops"].append(
                        {
                            "name": t["name"],
                            "pos": t["pos"],
                            "heldPts": round(held_pts, 1),
                            "gapPts": round(gap_pts, 1),
                            "nextOwnerPts": round(next_pts, 1),
                            "postPts": round(post_pts, 1),
                            "gw": s["endGw"],
                            "claimedBy": s.get("gapClaimedBy"),
                        }
                    )
    for mgr, d in out.items():
        d["regretDrops"].sort(key=lambda r: -r["postPts"])
        d["avgPostDropPts"] = round(d["totalPostDropPts"] / d["numDrops"], 2) if d["numDrops"] else None
    return out


def manager_verdict(d, num_cold_holds):
    """Classifies one manager's drop-pattern into a single label + note,
    from drop_pattern_summary()'s per-manager dict plus their current
    holding_too_long_watch() cold-holds count. Moved here from
    build_player_movement.py 2026-09-09 (architecture review) — this was
    ALSO imported directly by build_bias_map_live.py (`from
    build_player_movement import manager_verdict, VERDICT_COLOR`), the same
    sibling-builder-importing-sibling shape that caused the
    holding_too_long_watch drift bug earlier the same day. Moved alongside
    VERDICT_COLOR (its keys must always match this function's return
    strings exactly — a real coupling between the two, best kept in one
    place) so both live tabs that render a manager verdict read the one
    shared implementation."""
    n_regret = len(d["regretDrops"])
    regret_rate = (n_regret / d["numDrops"]) if d["numDrops"] else 0.0
    if d["numDrops"] == 0 and num_cold_holds == 0:
        return ("Passive", "No churn on record yet.")
    if regret_rate >= 0.34 and num_cold_holds >= 1:
        return (
            "Impatient + sunk cost",
            f"{n_regret} cut(s) that kept producing, AND {num_cold_holds} cold pick(s) still rostered.",
        )
    if regret_rate >= 0.34:
        return (
            "Impatient cutter",
            f"{n_regret} of {d['numDrops']} cuts kept producing for whoever/wherever they went next.",
        )
    if num_cold_holds >= 2:
        return ("Sunk-cost risk", f"{num_cold_holds} declining pick(s) still on the roster.")
    if d["numDrops"] > 0:
        return ("Clean cutter", f"{d['numDrops']} cut(s), none that clearly backfired so far.")
    return ("Barely churns", f"{d['numAdds']} add(s), no drops yet.")


VERDICT_COLOR = {
    "Impatient + sunk cost": "var(--status-critical)",
    "Impatient cutter": "var(--status-critical)",
    "Sunk-cost risk": "var(--status-warning,#b45309)",
    "Clean cutter": "var(--status-good)",
    "Passive": "var(--text-muted)",
    "Barely churns": "var(--text-muted)",
}


def reactive_pickup_watch(timeline, player_weeks, min_gap_pts=3.0):
    """The mirror image of drop_pattern_summary's regret list: flags
    waiver/trade adds where the player had ALREADY produced meaningfully
    (>= min_gap_pts) as a free agent — or on a rival's cut, before this
    manager's own claim took effect — immediately before being claimed.
    Not a hindsight-bias read: unlike a starting-XI critique (see this
    project's XI methodology corrections), the production being chased
    here happened strictly BEFORE the claim's own gw, so it was fully
    knowable at decision time. The finding isn't "you made a mistake" —
    it's "you paid a known-production premium rather than finding this
    early/cheap," the flip side of the undervalued-metrics 'hidden gems'
    read elsewhere in this system (which rewards catching a player BEFORE
    the production shows up). Returns a list of {name, pos, manager, bid,
    gapPts, droppedBy, claimedGw}, worst (biggest chased gap) first.

    2026-08-28 fix: a claim's stint being FIRST in its timeline (i==0) used
    to skip it entirely, on the (wrong) assumption there's no free-agent
    window to check without a prior stint. That's true for a genuinely
    fresh drafted-or-claimed player, but NOT for a player who was NEVER
    drafted at all -- a pure day-1 free agent has no auction/claim/drop
    event to seed a first stint, so their very first event IS this claim,
    yet they can still have put up real production in every loaded week
    before it (caught on Mathias Jensen: undrafted, 17.5 FPts as a GW1
    free agent, claimed by Emperors United "for GW2" -- a bigger reactive-
    pickup case than Ola Aina's, structurally invisible under the old
    i==0-skips-always rule). Fixed by computing that case's gap from
    season start (points_between's start_gw=None baseline, i.e. 0) through
    this stint's own startGw, using the same exclusive-boundary convention
    as every other gap calculation in this module, instead of skipping."""
    rows = []
    for pid, t in timeline.items():
        stints = t["stints"]
        for i, s in enumerate(stints):
            if s["type"] not in ("waiver_add", "trade_in"):
                continue
            if i == 0:
                gap_pts = points_between(pid, None, s["startGw"], player_weeks)
                dropped_by = None
            else:
                prev = stints[i - 1]
                if prev["ongoing"]:
                    continue
                gap_pts = prev.get("gapPts")
                dropped_by = prev["owner"]
            if gap_pts and gap_pts >= min_gap_pts:
                rows.append(
                    {
                        "name": t["name"],
                        "pos": t["pos"],
                        "posEligible": t.get("posEligible") or [],
                        "manager": s["owner"],
                        "bid": s["bid"],
                        "gapPts": round(gap_pts, 1),
                        "droppedBy": dropped_by,
                        "claimedGw": s["startGw"],
                    }
                )
    rows.sort(key=lambda r: -r["gapPts"])
    return rows


def failed_bid_summary(failed_bids, claim_pairs):
    """Per-manager 'misses' — waiver claims that were submitted but LOST
    the bid war (Fantrax export marks these with a blank Gameweek; already
    excluded from every 'adds'/'moves' count everywhere else in this
    module, since claim_pairs/timeline stints are built only from EXECUTED
    claims). Added 2026-08-28 per the user directly: "the successful
    claims only has to count, the failure claims are useful for other
    metrics which you need to document in misses or elsewhere. This has to
    reflect universally across the system." The counting side of that was
    already true everywhere (numAdds, waiver_pace_table, waiver_summary
    all consume claim_pairs, which only ever contains executed rows) — the
    actual gap was that failed bids were computed every week
    (pair_claims's failedBids) and stored in state, but never rendered
    anywhere in the current 4-live-tab build. This is the fix: surface
    them as their own first-class 'misses' read instead of silently
    discarding a real behavioral signal (who's aggressive-but-losing vs.
    who never even tries).

    For each miss, best-effort identifies who actually won that player and
    at what price by matching on player name against claim_pairs (nearest
    successful claim by date) — turns "you lost a bid" into "you bid $19
    on Ola Aina, Emperors United got him at $21," which is the actionable
    version. Returns {manager: {numMisses, totalBidOnMisses, misses:
    [{name, pos, bid, dt, wonBy, winningBid}], sorted worst (highest lost
    bid) first}}."""
    # player name -> successful claims for that player, sorted by date, for
    # nearest-date winner lookup.
    by_player = {}
    for p in claim_pairs:
        by_player.setdefault(p.get("addPlayer"), []).append(p)
    for name in by_player:
        by_player[name].sort(key=lambda p: p.get("dt") or "")

    def find_winner(player_name, miss_dt):
        candidates = by_player.get(player_name)
        if not candidates:
            return None, None
        if not miss_dt:
            best = candidates[0]
        else:
            best = min(candidates, key=lambda p: abs(_dt_diff_seconds(p.get("dt"), miss_dt)))
        return best.get("manager"), best.get("bid")

    out = {}
    for fb in failed_bids or []:
        mgr = canon_mgr(fb.get("manager"))
        d = out.setdefault(mgr, {"numMisses": 0, "totalBidOnMisses": 0.0, "misses": []})
        won_by, winning_bid = find_winner(fb.get("player"), fb.get("dt"))
        d["numMisses"] += 1
        d["totalBidOnMisses"] += fb.get("bid") or 0.0
        d["misses"].append(
            {
                "name": fb.get("player"),
                "pos": fb.get("pos"),
                "bid": fb.get("bid"),
                "dt": fb.get("dt"),
                "wonBy": won_by if won_by != mgr else None,
                "winningBid": winning_bid if won_by != mgr else None,
            }
        )
    for mgr, d in out.items():
        d["misses"].sort(key=lambda m: -(m["bid"] or 0.0))
        d["totalBidOnMisses"] = round(d["totalBidOnMisses"], 2)
    return out


def _dt_diff_seconds(dt_a, dt_b):
    """Best-effort |a - b| in seconds for two ISO-ish datetime strings (or
    datetime objects); returns a large number if either can't be parsed,
    so an unparseable date sorts last rather than crashing the nearest-
    match lookup in failed_bid_summary()."""

    def to_dt(v):
        if v is None:
            return None
        if isinstance(v, datetime):
            return v
        try:
            return datetime.fromisoformat(str(v))
        except ValueError:
            return None

    a, b = to_dt(dt_a), to_dt(dt_b)
    if a is None or b is None:
        return float("inf")
    return abs((a - b).total_seconds())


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
    pw = state.get("player_weeks") or []
    names = {pid: p.get("name") for pid, p in players.items()}
    poss = {pid: p.get("pos") for pid, p in players.items()}
    elig = {pid: set(p.get("posEligible") or []) for pid, p in players.items()}
    for w in pw:
        for pid, row in (w.get("stats") or {}).items():
            names.setdefault(pid, row.get("name") or row.get("Player") or pid)
            poss.setdefault(pid, row.get("pos") or row.get("Pos"))

    def eligible(pid):
        e = elig.get(pid)
        if e:
            return e
        return set(str(poss.get(pid) or "").split(","))

    def delta(pid, i):
        row = pw[i]["stats"].get(pid)
        if row is None:
            return 0.0
        prev = pw[i - 1]["stats"].get(pid, {}).get("FPts", 0.0) if i > 0 else 0.0
        return row["FPts"] - prev

    def gp_delta(pid, i):
        # games played that week (raw GP is cumulative); None if unreadable
        row = pw[i]["stats"].get(pid)
        if row is None:
            return None
        try:
            cur = float((row.get("raw") or {}).get("GP"))
            prev = 0.0
            if i > 0:
                prow = pw[i - 1]["stats"].get(pid)
                prev = float((prow.get("raw") or {}).get("GP")) if prow else 0.0
            return cur - prev
        except Exception:
            return None

    labels = [f"GW{i + 1}" for i in range(len(pw))]
    out = []
    for i, gw in enumerate(labels):
        rosters = (state.get("team_rosters") or {}).get(gw) or {}
        xis = (state.get("starting_xi") or {}).get(gw) or {}
        for m in (state.get("matchups") or {}).get(gw, []):
            for side, opp_side, fk, ok in (
                ("away", "home", "awayFPts", "homeFPts"),
                ("home", "away", "homeFPts", "awayFPts"),
            ):
                mgr, own, opp = m[side], m[fk], m[ok]
                if own > opp:
                    continue
                starters = set(xis.get(mgr, []))
                roster = rosters.get(mgr, [])
                # --- autosub: like-for-like replacement of 0-game starters ---
                dnp = [pid for pid in roster if pid in starters and gp_delta(pid, i) == 0]
                bench_all = [pid for pid in roster if pid not in starters]
                used, subs = set(), []
                for d in dnp:
                    cands = [
                        b
                        for b in bench_all
                        if b not in used and (gp_delta(b, i) or 0) > 0 and (eligible(b) & eligible(d))
                    ]
                    if cands:
                        b = max(cands, key=lambda b: delta(b, i))
                        used.add(b)
                        subs.append((d, b))
                effective = [pid for pid in roster if pid in starters and pid not in dnp] + [b for _, b in subs]
                snap_pts = sum(delta(pid, i) for pid in effective)
                gap = own - snap_pts
                starts = [(pid, delta(pid, i), poss.get(pid)) for pid in effective]
                best = None
                for pid in bench_all:
                    if pid in used:
                        continue
                    bd, bpos = delta(pid, i), poss.get(pid)
                    same = [s for s in starts if s[2] == bpos]
                    if not same:
                        continue
                    worst = min(same, key=lambda s: s[1])
                    gain = bd - worst[1]
                    if gain > 0 and (best is None or gain > best["gain"]):
                        best = {
                            "gain": gain,
                            "bench": pid,
                            "bench_pts": bd,
                            "started": worst[0],
                            "started_pts": worst[1],
                        }
                if best and own + best["gain"] > opp:
                    new = own + best["gain"]
                    out.append(
                        {
                            "gw": gw,
                            "mgr": mgr,
                            "opp": m[opp_side],
                            "own": own,
                            "opp_score": opp,
                            "old_result": "T" if own == opp else "L",
                            "bench_player": names.get(best["bench"]) or best["bench"],
                            "bench_pts": best["bench_pts"],
                            "started_player": names.get(best["started"]) or best["started"],
                            "started_pts": best["started_pts"],
                            "pos": poss.get(best["bench"]),
                            "new_score": new,
                            "margin": new - opp,
                            "thin": (new - opp) < thin_margin,
                            "autosubs": [(names.get(d) or d, names.get(b) or b) for d, b in subs],
                            "snapshot_gap": gap,
                            "unverified": abs(gap) > verify_tol,
                        }
                    )
                    out[-1]["asserted"] = not (out[-1]["thin"] or out[-1]["unverified"])
    out.sort(key=lambda r: -r["margin"])
    return out
