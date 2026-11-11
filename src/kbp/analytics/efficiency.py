"""Auction and waiver efficiency, as plain data. Returns JSON-serialisable dicts: no HTML, no
formatting. The page template decides how a number is shown, so the numbers are testable
without parsing markup."""

from collections.abc import Mapping

from kbp.analytics import fair_value, waivers
from kbp.league import League
from kbp.records import Manager, PlayerIndex, Row, SeasonState

TOP_N = 15  # rows in each cost-points list
BIG_BID = 50  # a bid at or above this counts as a big bid in the "least to show" list


def _team_row(
    m: Manager,
    state: SeasonState,
    players: PlayerIndex,
    lg: League,
    auction_spend_fixed: Mapping[Manager, float],
    budget_by_mgr: Mapping[Manager, Row],
) -> Row:
    """One manager's auction and waiver efficiency line."""
    latest_week = state["player_weeks"][-1]
    player_weeks = state["player_weeks"]

    def priced(pool: str | None) -> list[Row]:
        return fair_value.cost_points_list(
            players, latest_week, manager_filter=m, player_weeks=player_weeks, pool_filter=pool
        )

    auction_rows = priced("auction")
    waiver_rows = priced("waiver")
    auction_spend = auction_spend_fixed.get(m, 0.0)
    auction_pts = sum(r["fpts"] for r in auction_rows)
    # $1,500 season purse = $1,000 auction + $500 waiver base; unspent auction money rolls into waivers.
    waiver_pool_total = round(lg.waiver_base_budget + (lg.auction_budget - auction_spend), 2)
    # All-time waiver spend: the money is gone whether or not the pickup is still rostered.
    waiver_spend_alltime = sum(p.get("bid") or 0 for p in state["claim_pairs"] if p["manager"] == m)
    trade_net = (budget_by_mgr.get(m) or {}).get("tradeBudgetNet", 0.0)
    waiver_spend = sum(r["bid"] for r in waiver_rows)
    waiver_pts = sum(r["fpts"] for r in waiver_rows)
    return {
        "manager": m,
        "auction_spend": auction_spend,
        "auction_pts": auction_pts,
        "auction_dpp": (auction_spend / auction_pts) if auction_pts > 0 else None,
        "waiver_moves": len(waiver_rows),
        "waiver_spend": waiver_spend,
        "waiver_pts": waiver_pts,
        "waiver_dpp": (waiver_spend / waiver_pts) if waiver_pts > 0 else None,
        "waiver_pool_total": waiver_pool_total,
        "waiver_remaining": round(waiver_pool_total - waiver_spend_alltime + trade_net, 2),
    }


def _pick_row(r: Row) -> Row:
    pool = {"waiver": "Waiver", "trade": "Trade"}.get(r["acquisition"], "Auction")
    return {
        "name": r["name"],
        "owner": r["owner"] or "",
        "pool": pool,
        "bid": r["bid"],
        "fpts": r["fpts"],
        "dollars_per_pt": r["dollarsPerPt"],
    }


def _steals_and_concerns(state: SeasonState, players: PlayerIndex) -> tuple[list[Row], list[Row]]:
    """The best-value players (fewest dollars per point, among those who scored) and the biggest bids that have
    returned the fewest points."""
    all_priced = fair_value.cost_points_list(players, state["player_weeks"][-1], player_weeks=state["player_weeks"])
    steals = sorted([r for r in all_priced if r["fpts"] > 0], key=lambda r: r["dollarsPerPt"])[:TOP_N]
    concerns = sorted([r for r in all_priced if r["bid"] >= BIG_BID], key=lambda r: r["fpts"])[:TOP_N]
    return [_pick_row(r) for r in steals], [_pick_row(r) for r in concerns]


def efficiency_board(
    state: SeasonState, players: PlayerIndex, lg: League, auction_spend: Mapping[Manager, float]
) -> Row | None:
    """{'teams': [...], 'steals': [...], 'concerns': [...], 'any_overspent': bool}, or None before any gameweek."""
    if not state["player_weeks"]:
        return None
    # Trade-budget net per manager: reuse waiver_budget_remaining's netting rather than re-deriving it.
    budget_by_mgr = {
        r["manager"]: r
        for r in waivers.waiver_budget_remaining(
            state["claim_pairs"], lg, auction_spend, trade_events=state.get("trade_events")
        )
    }
    teams = [_team_row(m, state, players, lg, auction_spend, budget_by_mgr) for m in lg.managers]
    teams.sort(key=lambda r: r["auction_dpp"] if r["auction_dpp"] is not None else float("inf"))
    steals, concerns = _steals_and_concerns(state, players)
    return {
        "teams": teams,
        "steals": steals,
        "concerns": concerns,
        "any_overspent": any(t["waiver_remaining"] < 0 for t in teams),
        "rules": {"top_n": TOP_N, "big_bid": BIG_BID, "waiver_base_budget": lg.waiver_base_budget},
    }
