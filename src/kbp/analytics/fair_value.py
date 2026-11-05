"""kbp.analytics.fair_value -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

import csv
import os
import re

from kbp.domain.rules import points_since_acquisition
from kbp.ingest.csv_parsers import _to_float, norm_name
from kbp.paths import REFERENCE


def cost_points_list(players_index, latest_week, manager_filter=None, player_weeks=None, pool_filter=None):
    """League-wide $/pt leaderboard from drafted/claimed players' live FPts so
    far. manager_filter, if given, restricts to one manager's roster.

    pool_filter ('auction' | 'waiver'), if given, restricts to players whose
    acquisition path matches -- per the user's framing (2026-08-26), the
    auction purse ($1000 spent live on draft day) and the post-auction waiver
    purse (rolled over from whatever was left, then spent gradually on
    claims) are economically SEPARATE pools even though one funds the other,
    so they should be evaluated separately rather than lumped into one $/pt
    number.

    For a waiver- OR trade-acquired player, `fpts` is points scored SINCE
    that specific acquisition (via points_since_acquisition, when
    player_weeks is passed and an acquiredGw is stamped) -- not the season-
    cumulative total, which could overstate a recent pickup's value with
    points scored before this manager owned them. Only a still-original
    auction pick (never dropped/traded away, so no acquiredGw exists) uses
    the season-cumulative total, since there's genuinely no "since" boundary
    for a player owned continuously from before GW1. Extended to trades
    2026-08-28 per the user: "Players purchased at auction can be traded or
    dropped and claimed. There are no restrictions" -- an auction price
    doesn't mean permanent auction-style ownership, so the acquisition-window
    treatment has to follow whatever event actually last moved the player,
    not just waivers."""
    rows = []
    for pid, p in players_index.items():
        if not p.get("owned") or not p.get("bid"):
            continue
        if manager_filter and p.get("owner") != manager_filter:
            continue
        acquisition = p.get("acquisition") or "auction"
        if pool_filter and acquisition != pool_filter:
            continue
        if player_weeks and p.get("acquiredGw"):
            fpts = points_since_acquisition(pid, p["acquiredGw"], player_weeks)
        else:
            live = latest_week["stats"].get(pid) if latest_week else None
            fpts = live["FPts"] if live else 0.0
        dollars_per_pt = (p["bid"] / fpts) if fpts > 0 else None
        rows.append(
            {
                "pid": pid,
                "name": p.get("name"),
                "pos": p.get("pos"),
                "owner": p.get("owner"),
                "posEligible": p.get("posEligible") or [],
                "bid": p.get("bid"),
                "fpts": fpts,
                "dollarsPerPt": dollars_per_pt,
                "acquisition": acquisition,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Auction $ vs waiver $ market efficiency (added 2026-08-29)
# ---------------------------------------------------------------------------
# The user's framing: "Pre auction money and post auction money: although in
# theory they're equal, in practise they're not. The points the money buys in
# auction is likely to be better -- especially late in the auction -- than
# the waivers and FAs, especially early in the season. This is another area
# the system can find which is normally beyond the scope of human eyes."
#
# This is a MARKET-efficiency question (is a dollar bid at auction worth more
# than a dollar bid on waivers, and does that gap move with auction lateness /
# season lateness), which is a different question from the manager-decision-
# quality windowing fixed on 2026-08-26/28 (points_since_acquisition). That
# fix asks "did THIS manager's hold produce points while they owned the
# player" -- it needs week-by-week data, which only exists for the CURRENT
# (2026-27) season so far (one gameweek loaded as of this writing). To get a
# statistically real sample, the two functions below reach back into the
# league's two full prior seasons (2024-25, 2025-26 -- claims_2425.csv /
# claims_2526.csv / players_2425.csv / players_2526.csv), where the
# only per-player number on file is a single END-OF-SEASON FPts snapshot, not
# a week-by-week one. That actually works FINE for a market-pricing question
# (season-total FPts is a fixed number regardless of which gameweek a claim
# happened in, so bucketing by claim timing carries no "credited with points
# before they were owned" bias the way live-roster manager credit would) --
# it would NOT be valid for crediting a specific manager's decision quality,
# which is why this stays separate from manager_engines()/cost_points_list().
HIST_SEASONS = [
    ("2024-25", "claims_2425.csv", "players_2425.csv"),
    ("2025-26", "claims_2526.csv", "players_2526.csv"),
]


AUCTION_PRICE_TIERS = [
    ("late/cheap ($1-10)", 0, 10),
    ("cheap ($11-20)", 11, 20),
    ("mid ($21-60)", 21, 60),
    ("premium ($61+)", 61, float("inf")),
]


WAIVER_GW_BUCKETS = [
    ("early (GW1-9)", 1, 9),
    ("mid (GW10-25)", 10, 25),
    ("late (GW26-38)", 26, 38),
]


def _player_key(name):
    """Aggressive diacritic+punctuation-insensitive name key, for joining
    historical exports that only have player NAMES in common (no shared
    PlayerID column across claims_2425.csv/players_2425.csv-era files)."""
    return re.sub(r"[^a-z]", "", norm_name(name))


def _load_historical_season_fpts(fname):
    """{player_key: season-total FPts} from a players_20XX.csv end-of-season
    export. Returns {} if the file isn't present."""
    path = REFERENCE / fname
    out = {}
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for r in csv.DictReader(f):
            fp = _to_float(r.get("FPts"), None)
            if fp is None:
                continue
            out[_player_key(r.get("Player"))] = fp
    return out


def _dpp(rows):
    """Weighted (total $ / total pts) $-per-point across a list of rows with
    'bid'/'fpts' keys -- NOT a mean of individual ratios, which would let a
    single cheap high-FPts outlier dominate. Lower = more efficient."""
    total_bid = sum(r["bid"] for r in rows)
    total_fpts = sum(r["fpts"] for r in rows)
    return {
        "n": len(rows),
        "totalBid": round(total_bid, 1),
        "totalFpts": round(total_fpts, 1),
        "dollarsPerPt": round(total_bid / total_fpts, 3) if total_fpts > 0 else None,
    }


def historical_waiver_market_efficiency():
    """Real $/pt of every executed waiver CLAIM across the league's two prior
    full seasons, bucketed by season stage (early/mid/late gameweek of the
    claim -- see WAIVER_GW_BUCKETS). Unbiased sample: every claim with a
    positive bid across both full seasons, not a survivorship-filtered
    subset (unlike the auction side below)."""
    rows = []
    for season, claims_file, players_file in HIST_SEASONS:
        season_fpts = _load_historical_season_fpts(players_file)
        path = REFERENCE / claims_file
        if not os.path.exists(path) or not season_fpts:
            continue
        with open(path) as f:
            for r in csv.DictReader(f):
                if r.get("Type") != "Claim":
                    continue
                bid = _to_float(r.get("Bid"), None)
                if not bid or bid <= 0:
                    continue
                fpts = season_fpts.get(_player_key(r.get("Player")))
                if not fpts or fpts <= 0:
                    continue
                gw = _to_float(r.get("Gameweek"), None)
                if gw is None:
                    continue
                gw = int(gw)
                bucket = next((label for label, lo, hi in WAIVER_GW_BUCKETS if lo <= gw <= hi), None)
                if not bucket:
                    continue
                rows.append(
                    {"season": season, "player": r.get("Player"), "bid": bid, "fpts": fpts, "gw": gw, "bucket": bucket}
                )
    overall = _dpp(rows)
    by_bucket = {label: _dpp([r for r in rows if r["bucket"] == label]) for label, _, _ in WAIVER_GW_BUCKETS}
    return {"rows": rows, "overall": overall, "byBucket": by_bucket}


def historical_auction_market_efficiency():
    """Real $/pt of historical (2024-25 + 2025-26) AUCTION picks, bucketed by
    price tier (see AUCTION_PRICE_TIERS). Source: fair_value_with_history.csv
    (bid_2425/bid_2526 -- each 2026-27-rostered player's prior-season auction
    price, if any) joined to draft26_with_history.csv (FPts_2425/FPts_2526 --
    that same player's season-total FPts in that season) on PlayerID.

    Important limitation, unlike the waiver side: this is SURVIVORSHIP-BIASED
    to the 180 players good enough to be drafted again in 2026-27 -- neither
    file has a standalone full historical draft list (every player anyone
    ever bought), only this backward-looking slice attached to this year's
    picks. A $200 bust who got dropped and never rostered again wouldn't
    appear here at all. That bias should, if anything, make EVERY tier here
    look more efficient than the true historical market was (a real premium
    tier's failures are undercounted) -- so a finding that still holds up
    against that bias (e.g. the premium tier still reading as the worst
    value) is a conservative one, not an inflated one."""
    fpts_hist = {}
    path = REFERENCE / "draft26_with_history.csv"
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f):
                fpts_hist[r["PlayerID"]] = {
                    "2024-25": _to_float(r.get("FPts_2425"), None),
                    "2025-26": _to_float(r.get("FPts_2526"), None),
                }
    bid_hist = {}
    path = REFERENCE / "fair_value_with_history.csv"
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f):
                bid_hist[r["PlayerID"]] = {
                    "2024-25": _to_float(r.get("bid_2425"), None),
                    "2025-26": _to_float(r.get("bid_2526"), None),
                }
    rows = []
    for pid, fpts_by_season in fpts_hist.items():
        bids_by_season = bid_hist.get(pid, {})
        for season in ("2024-25", "2025-26"):
            bid = bids_by_season.get(season)
            fpts = fpts_by_season.get(season)
            if not bid or bid <= 0 or not fpts or fpts <= 0:
                continue
            tier = next((label for label, lo, hi in AUCTION_PRICE_TIERS if lo <= bid <= hi), None)
            if not tier:
                continue
            rows.append({"season": season, "pid": pid, "bid": bid, "fpts": fpts, "tier": tier})
    overall = _dpp(rows)
    by_tier = {label: _dpp([r for r in rows if r["tier"] == label]) for label, _, _ in AUCTION_PRICE_TIERS}
    return {"rows": rows, "overall": overall, "byTier": by_tier}


def current_season_auction_vs_waiver(players_index, latest_week, player_weeks):
    """Live 2026-27 cross-check of the same question, using the CORRECT
    points-since-acquisition windowing (unlike the historical functions above,
    which fall back to season-total FPts for lack of weekly history). Small
    sample by construction this early in the season -- most waiver adds are
    claimed 'for' a gameweek that hasn't loaded live stats yet, so they show
    0 gained-so-far, not because the pickup was bad but because their
    acquisition window hasn't opened in the loaded data yet. Present as a
    live, sharpening-over-time cross-check, not as the headline evidence."""
    auction_rows = cost_points_list(players_index, latest_week, player_weeks=player_weeks, pool_filter="auction")
    waiver_rows = cost_points_list(players_index, latest_week, player_weeks=player_weeks, pool_filter="waiver")
    auction_priced = [
        {"bid": r["bid"], "fpts": r["fpts"]} for r in auction_rows if r["fpts"] and r["fpts"] > 0 and r["bid"]
    ]
    waiver_priced = [
        {"bid": r["bid"], "fpts": r["fpts"]} for r in waiver_rows if r["fpts"] and r["fpts"] > 0 and r["bid"]
    ]
    auction_by_tier = {
        label: _dpp([r for r in auction_priced if lo <= r["bid"] <= hi]) for label, lo, hi in AUCTION_PRICE_TIERS
    }
    return {
        "auctionOverall": _dpp(auction_priced),
        "waiverOverall": _dpp(waiver_priced),
        "auctionByTier": auction_by_tier,
        "waiverClaimsTotal": len(waiver_rows),
        "waiverClaimsWithPoints": len(waiver_priced),
    }


def market_efficiency_summary(players_index=None, latest_week=None, player_weeks=None):
    """Everything the Fair Value & Cost Efficiency page's 'auction $ vs waiver
    $' card needs, in one call: historical waiver-by-season-stage,
    historical auction-by-price-tier, and (if live state is passed) the
    current-season cross-check."""
    out = {
        "historicalWaiver": historical_waiver_market_efficiency(),
        "historicalAuction": historical_auction_market_efficiency(),
        "current": None,
    }
    if players_index is not None and latest_week is not None:
        out["current"] = current_season_auction_vs_waiver(players_index, latest_week, player_weeks or [])
    return out
