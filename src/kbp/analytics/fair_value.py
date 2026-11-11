"""What the money bought: dollars per fantasy point for rostered players, and how auction dollars compare with
waiver dollars (this season live, and across the two prior seasons)."""

from collections.abc import Mapping, Sequence

from kbp.domain.rules import owner_points
from kbp.ingest import loaders
from kbp.ingest.csv_parsers import to_float
from kbp.records import Manager, Player, PlayerIndex, PlayerWeek, Row


def _cost_point_row(pid: str, p: Player, bid: float, acquisition: str, fpts: float) -> Row:
    return {
        "pid": pid,
        "name": p.get("name"),
        "pos": p.get("pos"),
        "owner": p.get("owner"),
        "posEligible": p.get("posEligible") or [],
        "bid": bid,
        "fpts": fpts,
        "dollarsPerPt": (bid / fpts) if fpts > 0 else None,
        "acquisition": acquisition,
    }


def cost_points_list(
    players_index: PlayerIndex,
    latest_week: PlayerWeek | None,
    manager_filter: Manager | None = None,
    player_weeks: Sequence[PlayerWeek] | None = None,
    pool_filter: str | None = None,
) -> list[Row]:
    """$/pt for every rostered player with a bid. `manager_filter` restricts to one roster; `pool_filter`
    ('auction' | 'waiver') to one acquisition path. The auction purse and the waiver purse are separate pools
    even though unspent auction money rolls into waivers, so they are priced separately.

    For a player acquired by waiver or trade, `fpts` is points scored since that acquisition (when player_weeks is
    given and an acquiredGw is stamped), never the season total, which would credit points scored before this
    manager owned him. A player held continuously from before GW1 has no "since" boundary and uses the season
    total. An auction price does not mean permanent ownership: whichever event last moved the player sets the
    window."""
    rows = []
    for pid, p in players_index.items():
        if not p.get("owned") or not (bid := p.get("bid")):
            continue
        acquisition = p.get("acquisition") or "auction"
        if (manager_filter and p.get("owner") != manager_filter) or (pool_filter and acquisition != pool_filter):
            continue
        rows.append(_cost_point_row(pid, p, bid, acquisition, owner_points(pid, p, latest_week, player_weeks)))
    return rows


# Auction $ vs waiver $: is a dollar bid at auction worth more than one bid on waivers, and does the gap move with
# how late in the auction or the season the money is spent? That is a market question, separate from manager
# decision quality (points_since_acquisition), and it needs a real sample, so the historical functions reach back
# to the two prior seasons, where the only per-player number on file is an end-of-season FPts total. That is fine
# for pricing (a season total does not depend on when a claim happened) and wrong for crediting a manager's hold,
# which is why this stays apart from manager_engines and cost_points_list.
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


def _dpp(rows: Sequence[Row]) -> Row:
    """Total $ over total points for rows with 'bid' and 'fpts' (not a mean of ratios, which one cheap high
    scorer would dominate). Lower is more efficient."""
    total_bid = sum(r["bid"] for r in rows)
    total_fpts = sum(r["fpts"] for r in rows)
    return {
        "n": len(rows),
        "totalBid": round(total_bid, 1),
        "totalFpts": round(total_fpts, 1),
        "dollarsPerPt": round(total_bid / total_fpts, 3) if total_fpts > 0 else None,
    }


def _waiver_bucket(gw: int) -> str | None:
    return next((label for label, lo, hi in WAIVER_GW_BUCKETS if lo <= gw <= hi), None)


def _historical_claim(season: str, r: Mapping[str, str], season_fpts: Mapping[str, float]) -> Row | None:
    """One past paid claim as a $/pt sample, or None when it has no bid, no points, no gameweek or no bucket."""
    bid = to_float(r.get("Bid"), None)
    fpts = season_fpts.get(loaders.player_key(r.get("Player")))
    gw = to_float(r.get("Gameweek"), None)
    if r.get("Type") != "Claim" or not bid or bid <= 0 or not fpts or fpts <= 0 or gw is None:
        return None
    if (bucket := _waiver_bucket(int(gw))) is None:
        return None
    return {"season": season, "player": r.get("Player"), "bid": bid, "fpts": fpts, "gw": int(gw), "bucket": bucket}


def historical_waiver_market_efficiency() -> Row:
    """$/pt of every paid waiver claim across the two prior full seasons, bucketed by when in the season the
    claim was made (WAIVER_GW_BUCKETS). Every claim with a positive bid counts, so this sample is not filtered by
    survival."""
    rows: list[Row] = []
    for season, claims_file, players_file in HIST_SEASONS:
        season_fpts = loaders.load_historical_season_fpts(players_file)
        if not season_fpts:
            continue
        sample = (_historical_claim(season, r, season_fpts) for r in loaders.load_historical_claims(claims_file))
        rows += [row for row in sample if row is not None]
    overall = _dpp(rows)
    by_bucket = {label: _dpp([r for r in rows if r["bucket"] == label]) for label, _, _ in WAIVER_GW_BUCKETS}
    return {"rows": rows, "overall": overall, "byBucket": by_bucket}


def _auction_sample(pid: str, season: str, bid: float | None, fpts: float | None) -> Row | None:
    """One past auction pick as a $/pt sample, or None when it has no price, no points or falls in no tier."""
    if not bid or bid <= 0 or not fpts or fpts <= 0:
        return None
    tier = next((label for label, lo, hi in AUCTION_PRICE_TIERS if lo <= bid <= hi), None)
    return {"season": season, "pid": pid, "bid": bid, "fpts": fpts, "tier": tier} if tier else None


def historical_auction_market_efficiency() -> Row:
    """$/pt of the 2024-25 and 2025-26 auction picks, bucketed by price tier (AUCTION_PRICE_TIERS). Source:
    fair_value_with_history.csv (each 2026-27 player's prior-season auction price) joined on PlayerID to
    draft26_with_history.csv (his season-total FPts then).

    Survivorship-biased: only the 180 players good enough to be drafted again in 2026-27 appear, so a $200 bust
    who was never rostered again is missing. That should make every tier look better than the true market, so a
    finding that survives it (the premium tier still the worst value) is conservative."""
    fpts_hist, bid_hist = loaders.load_auction_history()
    samples = (
        _auction_sample(pid, season, bid_hist.get(pid, {}).get(season), fpts_by_season.get(season))
        for pid, fpts_by_season in fpts_hist.items()
        for season in ("2024-25", "2025-26")
    )
    rows = [row for row in samples if row is not None]
    overall = _dpp(rows)
    by_tier = {label: _dpp([r for r in rows if r["tier"] == label]) for label, _, _ in AUCTION_PRICE_TIERS}
    return {"rows": rows, "overall": overall, "byTier": by_tier}


def _priced(rows: Sequence[Row]) -> list[Row]:
    """The rows that have both a price and points scored, as the {bid, fpts} pairs $/pt is computed from."""
    return [{"bid": r["bid"], "fpts": r["fpts"]} for r in rows if r["fpts"] and r["fpts"] > 0 and r["bid"]]


def current_season_auction_vs_waiver(
    players_index: PlayerIndex, latest_week: PlayerWeek | None, player_weeks: Sequence[PlayerWeek]
) -> Row:
    """The same question on this season's data, with the correct points-since-acquisition windowing. The sample
    is small this early: most waiver adds are claimed "for" a gameweek whose stats are not loaded, so they show 0
    points so far, not because the pickup was bad. A sharpening cross-check, not headline evidence."""
    auction_rows = cost_points_list(players_index, latest_week, player_weeks=player_weeks, pool_filter="auction")
    waiver_rows = cost_points_list(players_index, latest_week, player_weeks=player_weeks, pool_filter="waiver")
    auction_priced, waiver_priced = _priced(auction_rows), _priced(waiver_rows)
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


def market_efficiency_summary(
    players_index: PlayerIndex | None = None,
    latest_week: PlayerWeek | None = None,
    player_weeks: Sequence[PlayerWeek] | None = None,
) -> Row:
    """Everything the auction-vs-waiver card needs: historical waiver by season stage, historical auction by price
    tier, and (when live state is given) the current-season cross-check."""
    out: Row = {
        "historicalWaiver": historical_waiver_market_efficiency(),
        "historicalAuction": historical_auction_market_efficiency(),
        "current": None,
    }
    if players_index is not None and latest_week is not None:
        out["current"] = current_season_auction_vs_waiver(players_index, latest_week, player_weeks or [])
    return out
