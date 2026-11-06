"""Auction dollars against waiver dollars this season, as plain data (the two-season history lives on the
historical page; this is the live cross-check)."""

from kbp.analytics import fair_value
from kbp.analytics.season import Season
from kbp.records import Row

MIN_CLAIMS = 3  # waiver claims with a gameweek of results needed before the cross-check means anything
CHEAP_TIER = "late/cheap ($1-10)"


def _pool(d: Row) -> Row:
    return {"n": d.get("n", 0), "dollars_per_pt": d.get("dollarsPerPt")}


def board(season: Season) -> Row | None:
    state = season.state
    latest = season.latest_week
    summary = fair_value.market_efficiency_summary(season.players if latest else None, latest, state["player_weeks"])
    current = summary["current"]
    if not current or current["waiverClaimsWithPoints"] < MIN_CLAIMS:
        return {"ready": False}
    return {
        "ready": True,
        "auction_cheap": _pool(current["auctionByTier"].get(CHEAP_TIER, {})),
        "auction_all": _pool(current["auctionOverall"]),
        "waiver_all": _pool(current["waiverOverall"]),
        "claims_with_points": current["waiverClaimsWithPoints"],
        "claims_total": current["waiverClaimsTotal"],
    }
