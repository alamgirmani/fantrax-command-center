"""Player Movement as plain data: the drop-pattern scorecard, free-agent snipers, season budget, the regret
list, reactive pickups and the holding-too-long watch. No HTML here; the page template formats these."""

from collections.abc import Mapping, Sequence

from kbp.analytics import timeline, waivers
from kbp.analytics.season import Season
from kbp.domain import rules
from kbp.records import Manager, Row, Timeline, TimelineEntry

LIST_LIMIT = 20  # rows kept in the regret list and the reactive-pickups list
LOW_BUDGET = 100  # budget remaining at or below this is priced out of contested claims

_NO_DROPS: Row = {
    "numDrops": 0,
    "totalHeldPts": 0.0,
    "totalPostDropPts": 0.0,
    "avgPostDropPts": None,
    "regretDrops": [],
    "numAdds": 0,
    "totalAddedPts": 0.0,
}


def cold_holds_by_manager(watch: Row) -> dict[Manager, int]:
    """How many rostered players each manager is holding that clear every bar of the holding-too-long watch."""
    counts: dict[Manager, int] = {}
    for r in watch["rows"]:
        counts[r["owner"]] = counts.get(r["owner"], 0) + 1
    return counts


def scorecard(
    summary: Mapping[Manager, Row], cold_holds: Mapping[Manager, int], managers: Sequence[Manager]
) -> list[Row]:
    """One row per manager, biggest regret first (points their dropped players scored after leaving)."""
    rows = []
    for mgr in managers:
        d = summary.get(mgr, _NO_DROPS)
        cold = cold_holds.get(mgr, 0)
        verdict, note = timeline.manager_verdict(d, cold)
        rows.append(
            {
                "manager": mgr,
                "adds": d["numAdds"],
                "added_pts": d["totalAddedPts"],
                "drops": d["numDrops"],
                "held_pts": d["totalHeldPts"],
                "regret_pts": d["totalPostDropPts"],
                "cold_holds": cold,
                "verdict": verdict,
                "verdict_note": note,
            }
        )
    return sorted(rows, key=lambda r: -r["regret_pts"])


def _regret_entry(t: TimelineEntry, i: int) -> Row | None:
    """The i-th stint of a timeline entry as a "dropped player" row, or None if it is still running or he scored
    nothing after leaving."""
    stints = t["stints"]
    s = stints[i]
    if s["owner"] is None or s["ongoing"]:
        return None
    gap_pts = s.get("gapPts") or 0.0
    next_pts = (stints[i + 1]["pts"] if i + 1 < len(stints) else None) or 0.0
    if gap_pts + next_pts <= 0:
        return None
    return {
        "name": t["name"],
        "pos": t["pos"],
        "pos_eligible": t.get("posEligible") or [],
        "dropped_by": s["owner"],
        "dropped_at": rules.dropped_at_label(s["endGw"]) or "?",
        "held_pts": s["pts"] or 0.0,
        "gap_pts": gap_pts,
        "claimed_by": s.get("gapClaimedBy"),
        "next_pts": next_pts,
        "post_pts": gap_pts + next_pts,
        "status": t["currentStatus"],
    }


def regret_list(timeline: Timeline, limit: int = LIST_LIMIT) -> list[Row]:
    """Dropped players ranked by what they scored after leaving: the free-agent gap plus the next stint."""
    entries = [
        entry for t in timeline.values() for i in range(len(t["stints"])) if (entry := _regret_entry(t, i)) is not None
    ]
    return sorted(entries, key=lambda r: -r["post_pts"])[:limit]


def reactive_list(rows: Sequence[Row], limit: int = LIST_LIMIT) -> list[Row]:
    return [
        {
            "name": r["name"],
            "pos": r["pos"],
            "pos_eligible": r.get("posEligible") or [],
            "manager": r["manager"],
            "bid": r["bid"],
            "gap_pts": r["gapPts"],
            "dropped_by": r["droppedBy"],
            "claimed_gw": r["claimedGw"],
        }
        for r in rows[:limit]
    ]


def sniper_list(rows: Sequence[Row]) -> list[Row]:
    """Managers with any claim, and their best free grabs (a $0 bid is the free-agent window after Friday's clear)."""
    return [
        {
            "manager": r["manager"],
            "free": r["freeCount"],
            "paid": r["paidCount"],
            "free_share_pct": r["freeSharePct"],
            "paid_spend": r["paidSpend"],
            "best_picks": [{"player": p["player"], "pts": p["fPts"]} for p in r["picks"][:3]],
        }
        for r in rows
        if r["freeCount"] or r["paidCount"]
    ]


def budget_list(rows: Sequence[Row]) -> list[Row]:
    return [
        {
            "manager": r["manager"],
            "auction_spend": r["auctionSpend"],
            "waiver_spend": r["waiverSpend"],
            "trade_net": r["tradeBudgetNet"],
            "remaining": r["budgetRemaining"],
            "low": r["budgetRemaining"] <= LOW_BUDGET,
        }
        for r in rows
    ]


def watch_view(watch: Row) -> Row:
    return {
        "ready": watch["ready"],
        "weeks_loaded": watch.get("weeksLoaded"),
        "weeks_needed": watch.get("weeksNeeded"),
        "rows": [
            {
                "name": r["name"],
                "pos": r["pos"],
                "pos_eligible": r.get("posEligible") or [],
                "owner": r["owner"],
                "start_gw": r["startGw"],
                "cost": r["cost"],
                "recent_fpg": r["recentAvg"],
                "replacement_fpg": r["replacementFpg"],
                "trend_pct": r["trendPct"],
                "severity": r["severity"],
            }
            for r in watch["rows"]
        ],
    }


def stint_points(tl: Timeline) -> dict[waivers.StintKey, float | None]:
    """{(player, owner, start gameweek): points scored in that stint} for every waiver-added stint."""
    return {
        (pid, s["owner"], s["startGw"]): s.get("pts")
        for pid, entry in tl.items()
        for s in entry["stints"]
        if s["type"] == "waiver_add" and s["owner"]
    }


def board(season: Season) -> Row:
    state = season.state
    sniper = waivers.free_agent_sniper_summary(
        state["claim_pairs"], season.league.managers, stint_points(season.timeline)
    )
    return {
        "scorecard": scorecard(
            season.drop_summary, cold_holds_by_manager(season.holding_watch), season.league.managers
        ),
        "any_free_grabs": any(r["freeCount"] for r in sniper),
        "snipers": sniper_list(sniper),
        "budget": budget_list(
            waivers.waiver_budget_remaining(
                state["claim_pairs"], season.league, season.auction_spend, trade_events=state.get("trade_events")
            )
        ),
        "regret": regret_list(season.timeline),
        "reactive": reactive_list(season.reactive_pickups),
        "watch": watch_view(season.holding_watch),
        "rules": {
            "season_budget": season.league.season_budget,
            "low_budget": LOW_BUDGET,
            "list_limit": LIST_LIMIT,
            "min_cost": timeline.SUNK_COST_MIN_BID,
        },
    }
