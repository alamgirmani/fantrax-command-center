"""The Manager Behaviour board: how each manager actually uses the waiver wire, measured, not labelled.

budget     waiver money left, so you know who can still outbid you
bid_loss   failed bids, and the rival who keeps winning them
hot_hand   the chase index: buying players at a peak (science.hot_hand)
moves      did the add outscore the drop over the next four weeks (science.add_vs_drop)
market     contested claims: money left on the table, and who bids timidly (science.bid_market)
traits     habits across three seasons, and how stable each one is (history_science.traits)"""

from collections import Counter
from collections.abc import Mapping, Sequence

from kbp.analytics import claims, history_science, science, waivers
from kbp.analytics.season import Season
from kbp.records import Manager, Row

LOW_BUDGET = 25  # waiver dollars left at or under which a manager is flagged as nearly out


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


def most_lost_to(misses: Sequence[Row]) -> tuple[str, int, int] | None:
    """(rival, losses to them, contested losses with a winner) when one rival won 2+ of a manager's failed bids."""
    winners = [m["wonBy"] for m in misses if m.get("wonBy")]
    if not winners:
        return None
    rival, count = Counter(winners).most_common(1)[0]
    return (rival, count, len(winners)) if count >= 2 else None


def bid_loss(misses_summary: Mapping[Manager, Row], managers: Sequence[Manager], user: Manager) -> list[Row] | None:
    """None when nothing failed yet; otherwise a row per manager, the costliest losers first."""
    if not misses_summary:
        return None
    rows = []
    for m, d in sorted(misses_summary.items(), key=lambda kv: -kv[1]["totalBidOnMisses"]):
        lost = most_lost_to(d["misses"])
        if lost:
            tell = {"kind": "rival", "rival": lost[0], "count": lost[1], "total": lost[2]}
        else:
            tell = {"kind": "no_repeat" if d["misses"] else "none"}
        rows.append(
            {
                "manager": m,
                "is_user": m == user,
                "misses": d["numMisses"],
                "total_bid": d["totalBidOnMisses"],
                "tell": tell,
            }
        )
    rows += [
        {"manager": m, "is_user": m == user, "misses": 0, "total_bid": 0, "tell": {"kind": "no_record"}}
        for m in managers
        if m not in misses_summary
    ]
    return rows


def board(season: Season) -> Row:
    state, lg = season.state, season.league
    managers = lg.managers
    pw = science.player_weeks(state)
    history = science.claims_with_history(state, pw)
    return {
        "through_gw": state["meta"]["elapsed_gw"],
        "budget": budget_list(
            waivers.waiver_budget_remaining(
                state["claim_pairs"], lg, season.auction_spend, trade_events=state.get("trade_events")
            )
        ),
        "low_budget": LOW_BUDGET,
        "bid_loss": bid_loss(
            claims.failed_bid_summary(state.get("failed_bids"), state["claim_pairs"]), managers, lg.user_team
        ),
        "hot_hand": science.hot_hand(history, managers),
        "moves": science.add_vs_drop(history, managers),
        "market": science.bid_market(state, managers),
        "traits": history_science.traits(state, managers),
        "min_claims": science.MIN_CLAIMS,
    }
