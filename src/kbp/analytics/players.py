"""kbp.analytics.players -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

import numpy as np

from kbp.analytics.waivers import waiver_value_finder
from kbp.domain.rules import POS_ORDER, points_since_acquisition

PLAYER_TRAIT_MIN_WEEKS = 3


def recent_window_avg(pid, player_weeks, n=3):
    """Average non-cumulative weekly FPts over just the most recent `n`
    loaded gameweeks for one player -- distinct from player_traits()'s
    'avg', which is a SEASON-long average. That distinction only matters
    once enough weeks pile up: early in a season the two are numerically
    identical (there aren't enough weeks yet for them to differ), but a
    strong opening stretch can mask a real recent collapse behind a season
    average that still looks fine once more weeks load. Added 2026-09-09
    for holding_too_long_watch(), which needs "how is this player playing
    RIGHT NOW" (comparable to a replacement-level free agent's CURRENT
    output), not "how has this player played all year." Returns None if the
    player has no stats row anywhere in the window (never played those
    weeks, e.g. a mid-season claim)."""
    if not player_weeks:
        return None
    start = max(0, len(player_weeks) - n)
    deltas = []
    for i in range(start, len(player_weeks)):
        row = player_weeks[i]["stats"].get(pid)
        if row is None:
            continue
        prior = player_weeks[i - 1]["stats"] if i > 0 else {}
        prior_fpts = prior.get(pid, {}).get("FPts", 0.0)
        deltas.append(row["FPts"] - prior_fpts)
    return (sum(deltas) / len(deltas)) if deltas else None


def player_traits(player_weeks, players_index, min_weeks=PLAYER_TRAIT_MIN_WEEKS):
    """Classifies each owned player's week-to-week scoring pattern once enough
    gameweeks have accumulated — a single week is one data point, not a
    trait, so this stays not-ready until `min_weeks` are loaded. Returns
    {'ready': bool, 'weeksLoaded': int, 'weeksNeeded': int, 'traits': [...]}
    — traits is empty until ready. Classification is a transparent heuristic
    on each player's non-cumulative weekly-points series (average, coefficient
    of variation, ceiling, and a simple recent-weeks trend), not a black box:
      - 'Workhorse' — high average, low week-to-week variance: startable every
        week without thinking about the matchup.
      - 'Game-changer' — a real spike capacity (ceiling well above average)
        regardless of average level: worth a start when rotation/matchup risk
        is favorable, even if the floor is unreliable.
      - 'Streamer' — low average but occasional big weeks: worth owning or
        starting only for a specific good matchup, not as a set-and-forget.
      - 'Trending up' / 'Trending down' — the most recent weeks are clearly
        above/below this player's own season average (linear slope on the
        weekly series, normalized by average so it's comparable across
        players at different scoring levels).
    A player can carry more than one tag (e.g. Workhorse + Trending down)."""
    if len(player_weeks) < min_weeks:
        return {"ready": False, "weeksLoaded": len(player_weeks), "weeksNeeded": min_weeks, "traits": []}

    # build each player's non-cumulative weekly FPts series from the
    # cumulative snapshots already stored per gameweek.
    series = {}
    for i, wk in enumerate(player_weeks):
        prior = player_weeks[i - 1]["stats"] if i > 0 else {}
        for pid, row in wk["stats"].items():
            prior_fpts = prior.get(pid, {}).get("FPts", 0.0)
            series.setdefault(pid, []).append(row["FPts"] - prior_fpts)

    traits = []
    for pid, pts in series.items():
        p = players_index.get(pid)
        if not p or not p.get("owned") or len(pts) < min_weeks:
            continue
        arr = np.array(pts)
        avg = float(arr.mean())
        std = float(arr.std())
        ceiling = float(arr.max())
        floor = float(arr.min())
        cv = (std / avg) if avg > 0.5 else None
        idx = np.arange(len(arr))
        slope = float(np.polyfit(idx, arr, 1)[0]) if len(arr) >= 3 else 0.0
        trend_pct = (slope / avg * 100) if avg > 0.5 else 0.0

        tags = []
        if avg >= 4.0 and cv is not None and cv <= 0.4:
            tags.append("Workhorse")
        if ceiling >= max(avg * 2.2, avg + 8):
            tags.append("Game-changer")
        if avg < 4.0 and ceiling >= 8 and (cv is None or cv > 0.7):
            tags.append("Streamer")
        if trend_pct >= 25:
            tags.append("Trending up")
        elif trend_pct <= -25:
            tags.append("Trending down")
        if not tags:
            tags.append("Steady, unremarkable")

        traits.append(
            {
                "pid": pid,
                "name": p.get("name", pid),
                "pos": p.get("pos", ""),
                "posEligible": p.get("posEligible") or [],
                "owner": p.get("owner"),
                "avg": round(avg, 2),
                "stdDev": round(std, 2),
                "ceiling": round(ceiling, 2),
                "floor": round(floor, 2),
                "coefVar": round(cv, 2) if cv is not None else None,
                "trendPct": round(trend_pct, 1),
                "tags": tags,
            }
        )

    traits.sort(key=lambda t: -t["avg"])
    return {"ready": True, "weeksLoaded": len(player_weeks), "weeksNeeded": min_weeks, "traits": traits}


# ---------------------------------------------------------------------------
# manager_engines / engine_gems — added 2026-08-27 per the user's Player
# Intelligence redesign request: "It should show which manager is gaining
# points using what type of players and are any of those gems still hidden
# in the waiver/FA I can use. Undervalued yes, dirt cheap creates noise than
# signal." Cost-value ($/pt) and cheapest-players-earning-it were already
# covered elsewhere (Fair Value tab, undervalued_metrics above) — this is
# the missing piece: not "who spent well" but "what TYPE of player is
# actually producing this manager's points," which is a genuinely hidden
# read (nobody else in the league is computing this) rather than a restated
# standings table.
# ---------------------------------------------------------------------------

POS_LABEL_SHORT = {"G": "GK", "D": "DEF", "M": "MID", "F": "FWD"}


def manager_engines(players_index, latest_week, player_weeks=None):
    """Buckets each manager's currently-rostered players by (position,
    acquisition tier) and reports live FPts production per bucket. Tiers for
    auction-acquired players are Premium / Mid / Value, split by
    within-POSITION bid percentile computed LEAGUE-WIDE (>=70th pctile /
    <=30th pctile) so a tier means the same thing across managers rather than
    being relative to each manager's own spend; any waiver or trade pickup
    gets its own 'Waiver/Trade' tier regardless of price, since that pool
    runs under completely different price dynamics than the live auction.

    This answers "who is gaining points using what type of players" directly
    — e.g. a manager whose points are 70% from Value-tier defenders is
    winning a fundamentally different way than one whose points are 70% from
    a single Premium forward, even if their FPts totals look similar.

    For a waiver- OR trade-acquired player, `fpts` is points scored SINCE
    that specific acquisition (via points_since_acquisition, when
    player_weeks is passed and an acquiredGw is stamped) — NOT the season-
    cumulative total. Added 2026-08-28 per the user, who correctly called out
    that crediting a manager with a pickup's full-season FPts is "noise not
    signal": a player claimed for GW2 who scored in GW1 (while a free agent,
    or on someone else's roster) never produced a single point FOR the
    manager who currently holds them, and the old version was counting it
    anyway. Same convention cost_points_list already uses for waiver $/pt,
    now applied here too so "who's gaining points" and "who's getting value"
    never disagree about how many points a pickup actually contributed.
    Extended to cover trades too, same day, per the user's direct follow-up
    correction: "Players purchased at auction can be traded or dropped and
    claimed. There are no restrictions" — an auction price does not mean an
    auction pick stays "owned since day 1" forever; whichever event actually
    moved the player last (waiver claim or trade) is what should gate the
    points window, and apply_ownership_updates() now stamps acquiredGw for
    both. Only a player still on their ORIGINAL auction stint (never
    dropped/traded away — no acquiredGw exists) uses season-cumulative,
    which is correct as-is for that specific case.

    Returns {manager: {'totalFpts': float, 'buckets': [{label, pos, tier, n,
    fpts, bid, dollarsPerPt, share, players:[{name,fpts,bid}, ...]}, ...]
    sorted by fpts desc}}. Empty dict if no live week loaded yet."""
    if not latest_week:
        return {}
    stats = latest_week["stats"]

    bids_by_pos = {}
    for p in players_index.values():
        if p.get("owned") and (p.get("acquisition") or "auction") == "auction" and (p.get("bid") or 0) > 0:
            pos = (p.get("pos") or "")[:1]
            if pos:
                bids_by_pos.setdefault(pos, []).append(p["bid"])
    cutoffs = {pos: (float(np.percentile(b, 70)), float(np.percentile(b, 30))) for pos, b in bids_by_pos.items()}

    def tier_for(p, pos):
        if (p.get("acquisition") or "auction") != "auction":
            return "Waiver/Trade"
        hi, lo = cutoffs.get(pos, (None, None))
        bid = p.get("bid") or 0
        if hi is not None and bid >= hi:
            return "Premium"
        if lo is not None and bid <= lo:
            return "Value"
        return "Mid"

    raw = {}
    for pid, p in players_index.items():
        if not p.get("owned") or not p.get("owner"):
            continue
        pos = (p.get("pos") or "")[:1]
        if pos not in POS_ORDER:
            continue
        mgr = p["owner"]
        if player_weeks and p.get("acquiredGw"):
            fpts = points_since_acquisition(pid, p["acquiredGw"], player_weeks)
        else:
            fpts = stats.get(pid, {}).get("FPts", 0.0)
        bid = p.get("bid") or 0.0
        tier = tier_for(p, pos)
        d = raw.setdefault(mgr, {"totalFpts": 0.0, "buckets": {}})
        d["totalFpts"] += fpts
        b = d["buckets"].setdefault((pos, tier), {"n": 0, "fpts": 0.0, "bid": 0.0, "players": []})
        b["n"] += 1
        b["fpts"] += fpts
        b["bid"] += bid
        b["players"].append({"name": p.get("name"), "fpts": round(fpts, 1), "bid": bid})

    out = {}
    for mgr, d in raw.items():
        buckets = []
        for (pos, tier), b in d["buckets"].items():
            b["players"].sort(key=lambda x: -x["fpts"])
            buckets.append(
                {
                    "label": f"{POS_LABEL_SHORT[pos]} · {tier}",
                    "pos": pos,
                    "tier": tier,
                    "n": b["n"],
                    "fpts": round(b["fpts"], 1),
                    "bid": round(b["bid"], 1),
                    "dollarsPerPt": round(b["bid"] / b["fpts"], 2) if b["fpts"] > 0 else None,
                    "share": round(100 * b["fpts"] / d["totalFpts"], 1) if d["totalFpts"] > 0 else 0.0,
                    "players": b["players"][:5],
                }
            )
        buckets.sort(key=lambda x: -x["fpts"])
        out[mgr] = {"totalFpts": round(d["totalFpts"], 1), "buckets": buckets}
    return out


def engine_gems(engines, free_agent_rows, latest_week, players_index, per_mgr_n=3):
    """For each manager, finds their best-producing NON-Premium bucket (their
    real 'value engine' — Mid/Value/Waiver tier production, excluding an
    expensive star's points since there's nothing hidden about a $250 player
    already working) and checks whether that position's free-agent/waiver
    pool still has players putting up a similar or better live rate — i.e.
    "the type of player already working for you, still sitting in FA."
    Skips managers with no live data yet, or whose entire live output is
    Premium-tier (nothing non-premium to extend). Returns
    {manager: {'engineBucket': bucket, 'gems': [fa rows]}}."""
    if not latest_week:
        return {}
    fa_by_pos = waiver_value_finder(
        free_agent_rows, latest_week, players_index=players_index, by_position=True, per_pos_n=max(per_mgr_n * 3, 10)
    )
    out = {}
    for mgr, d in engines.items():
        non_premium = [b for b in d["buckets"] if b["tier"] != "Premium" and b["fpts"] > 0]
        if not non_premium:
            continue
        top = non_premium[0]
        candidates = fa_by_pos.get(top["pos"], [])
        beating = [r for r in candidates if r["signal"] == "beating projection"][:per_mgr_n]
        if not beating:
            beating = candidates[:per_mgr_n]
        if not beating:
            continue
        out[mgr] = {"engineBucket": top, "gems": beating}
    return out


ENGINE_MISMATCH_BIG_SPENDER_HINTS = ["Explosive Bidder", "Chases Big Names", "Prestige Bias", "Ruthless"]


# NOTE: keep this list to whole, distinctive words/phrases only — a naive
# substring check bit us once already ('Star' silently matched inside
# Building Contrect's "Fast Start", producing a false archetype-mismatch
# flag with no big-spender claim actually in the label; caught 2026-09-03
# by inspecting real output before shipping, not by inspection of the code
# alone). Verify any new hint against every real label in
# manager_profiles_v2.json before adding it, the same way this one was
# caught.
ENGINE_MISMATCH_WAIVER_HINTS = ["Waiver Wizard", "Quietly Efficient", "Value Hunter", "Risk-Averse"]


def engine_archetype_mismatch(manager, engines_row, archetype_label):
    """Cross-checks manager_engines()'s actual live value-tier composition
    (Premium/Mid/Value/Waiver-Trade share of a manager's live points) against
    what the manager's preseason archetype LABEL (manager_profiles_v2.json)
    implies about how they'd be expected to be built. A manager whose label
    talks about chasing big names / explosive bidding but whose real live
    points are mostly coming from cheap waiver finds is a genuine finding —
    either the label doesn't hold up this season, or the manager is playing
    against type. The mirror case (a "waiver wizard"/value-hunter label
    whose points are actually Premium-tier-driven) is checked too.

    Deliberately a SIMPLE keyword heuristic against a small (10-manager,
    hand-written) label set, not a fitted model — don't overfit a rule to 10
    labels. A label with neither hint is honestly reported as untested on
    this axis, not stretched into a false positive. Returns None if there's
    no live engine data yet for this manager."""
    if not engines_row or not engines_row.get("buckets"):
        return None
    buckets = engines_row["buckets"]
    premium_share = round(sum(b["share"] for b in buckets if b["tier"] == "Premium"), 1)
    non_premium = [b for b in buckets if b["tier"] != "Premium" and b["fpts"] > 0]
    top_non_premium = max(non_premium, key=lambda b: b["share"]) if non_premium else None
    label = archetype_label or ""
    implies_big = any(h.lower() in label.lower() for h in ENGINE_MISMATCH_BIG_SPENDER_HINTS)
    implies_value = any(h.lower() in label.lower() for h in ENGINE_MISMATCH_WAIVER_HINTS)

    if implies_big and premium_share < 30 and top_non_premium and top_non_premium["share"] >= 35:
        return {
            "flag": "mismatch",
            "premiumShare": premium_share,
            "note": (
                f"Archetype leans on big-money/marquee buys, but only {premium_share:.0f}% of this "
                f"season's live points are Premium-tier so far — the real engine right now is "
                f"{top_non_premium['label']} ({top_non_premium['share']:.0f}%). Small early sample; "
                f"worth re-checking as the season fills in."
            ),
        }
    if implies_value and premium_share >= 45:
        return {
            "flag": "mismatch",
            "premiumShare": premium_share,
            "note": (
                f"Archetype leans value/waiver, but {premium_share:.0f}% of live points are coming "
                f"from Premium-tier picks so far — playing against type this season, or the label "
                f"needs revisiting. Small early sample."
            ),
        }
    if not implies_big and not implies_value:
        return {
            "flag": "untested on this axis",
            "premiumShare": premium_share,
            "note": (
                f"This archetype label doesn't make a clear spend-tier claim to test — Premium-tier "
                f"share of live points is {premium_share:.0f}% for reference."
            ),
        }
    return {
        "flag": "no contradiction yet",
        "premiumShare": premium_share,
        "note": (
            f"Premium-tier share of live points: {premium_share:.0f}%. Nothing here yet contradicts "
            f"the preseason label — not the same as confirming it, just no mismatch detected so far."
        ),
    }
