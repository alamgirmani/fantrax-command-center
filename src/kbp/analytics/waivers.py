"""Waiver and free-agent behaviour: who snipes free pickups, how fast each manager transacts against history, how
much budget is left, and which undrafted free agents are beating their projection."""

from collections.abc import Mapping, Sequence

from kbp.league import League
from kbp.records import (
    ClaimPair,
    Manager,
    Row,
    TradeEvent,
)


def _waiver_spend(claim_pairs: Sequence[ClaimPair]) -> dict[Manager, float]:
    spend: dict[Manager, float] = {}
    for p in claim_pairs:
        if mgr := p.get("manager"):
            spend[mgr] = spend.get(mgr, 0.0) + (p.get("bid") or 0.0)
    return spend


def _trade_budget_net(trade_events: Sequence[TradeEvent] | None) -> dict[Manager, float]:
    """Budget each manager gained (+) or gave away (-) through trades."""
    net: dict[Manager, float] = {}
    for e in trade_events or []:
        for a in e.get("assets", []):
            if a.get("type") != "budget":
                continue
            amt = a.get("amount") or 0.0
            if a.get("from"):
                net[a["from"]] = net.get(a["from"], 0.0) - amt
            if a.get("to"):
                net[a["to"]] = net.get(a["to"], 0.0) + amt
    return net


def waiver_budget_remaining(
    claim_pairs: Sequence[ClaimPair],
    lg: League,
    auction_spend: Mapping[Manager, float],
    trade_events: Sequence[TradeEvent] | None = None,
) -> list[Row]:
    """What each manager has left: budgetRemaining = season budget - auction spend - waiver spend +/- budget
    moved by trades. Waiver spend sums every claim's bid (a free pickup contributes 0). A trade can move season
    budget between managers, so each {'type': 'budget'} asset is netted in.

    Returns [{manager, auctionSpend, waiverSpend, tradeBudgetNet, totalSpend, budgetRemaining}], tightest budget
    first: who is closest to being priced out."""
    waiver_spend, trade_budget_net = _waiver_spend(claim_pairs), _trade_budget_net(trade_events)
    out: list[Row] = []
    for mgr in lg.managers:
        a_spend = round(auction_spend.get(mgr, 0.0), 2)
        w_spend = round(waiver_spend.get(mgr, 0.0), 2)
        t_net = round(trade_budget_net.get(mgr, 0.0), 2)
        total_spend = round(a_spend + w_spend, 2)
        out.append(
            {
                "manager": mgr,
                "auctionSpend": a_spend,
                "waiverSpend": w_spend,
                "tradeBudgetNet": t_net,
                "totalSpend": total_spend,
                "budgetRemaining": round(lg.season_budget - total_spend + t_net, 2),
            }
        )
    out.sort(key=lambda r: r["budgetRemaining"])
    return out
