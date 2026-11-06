"""Waiver and free-agent behaviour: who snipes free pickups, how fast each manager transacts against history, how
much budget is left, and which undrafted free agents are beating their projection."""

import csv
from collections.abc import Mapping, Sequence
from pathlib import Path

from kbp.domain.rules import POS_ORDER
from kbp.ingest.csv_parsers import _parse_pos_eligible, canon_mgr, to_float
from kbp.league import League
from kbp.paths import RAW_SEASON
from kbp.records import ClaimPair, Manager, PlayerIndex, PlayerWeek, Row, StandingsWeek, TradeEvent


def pace_chip(ratio: float | None) -> Row:
    if ratio is None:
        return {"tag": "none", "label": "no baseline"}
    if ratio >= 1.5:
        return {"tag": "hot", "label": "running hot"}
    if ratio <= 0.5:
        return {"tag": "cold", "label": "quiet so far"}
    return {"tag": "normal", "label": "on pace"}


def free_agent_sniper_summary(claim_pairs: Sequence[ClaimPair], managers: Sequence[Manager]) -> list[Row]:
    """Per manager, how many claims were free post-Friday pickups against paid bids. Heavy free-pickup use is
    either good timing (value grabbed the moment it is free) or slowness that got lucky; this reports the raw
    split, and the `picks` list (every free pickup by addFPts, best first) is what separates skill from luck.

    Returns [{manager, freeCount, paidCount, freeSharePct, paidSpend, picks: [{player, gw, fPts}]}] by freeCount
    descending."""
    by_mgr: dict[Manager, Row] = {}
    for p in claim_pairs:
        mgr = p["manager"]
        d = by_mgr.setdefault(mgr, {"free": 0, "paid": 0, "paidSpend": 0.0, "picks": []})
        if p.get("pool") == "free_pickup":
            d["free"] += 1
            d["picks"].append(
                {
                    "player": p["addPlayer"],
                    "gw": p["gw"],
                    "fPts": p.get("addFPts"),
                }
            )
        else:
            d["paid"] += 1
            d["paidSpend"] += p.get("bid") or 0.0
    out: list[Row] = []
    for mgr in managers:
        if mgr not in by_mgr:
            continue
        d = by_mgr[mgr]
        total = d["free"] + d["paid"]
        d["picks"].sort(key=lambda r: r["fPts"] if r["fPts"] is not None else -1, reverse=True)
        out.append(
            {
                "manager": mgr,
                "freeCount": d["free"],
                "paidCount": d["paid"],
                "freeSharePct": round(100.0 * d["free"] / total, 1) if total else 0.0,
                "paidSpend": d["paidSpend"],
                "picks": d["picks"],
            }
        )
    out.sort(key=lambda r: (-r["freeCount"], -r["freeSharePct"]))
    return out


def waiver_pace_table(
    claim_pairs: Sequence[ClaimPair],
    trade_events: Sequence[TradeEvent],
    standings_weeks: Sequence[StandingsWeek],
    mgr_txn: Mapping[str, Mapping[str, float | None]],
    lg: League,
) -> list[Row]:
    """Per manager, live waiver and trade counts against the two-season historical average, prorated by the
    gameweeks elapsed."""
    claims_by_mgr: dict[Manager, int] = {}
    trades_by_mgr: dict[Manager, int] = {}
    for p in claim_pairs:
        claims_by_mgr[p["manager"]] = claims_by_mgr.get(p["manager"], 0) + 1
    for e in trade_events:
        for t in e["teams"]:
            trades_by_mgr[t] = trades_by_mgr.get(t, 0) + 1
    elapsed_gw = len(standings_weeks)
    rows = []
    for m in lg.managers:
        txn = mgr_txn.get(m, {})
        moves, trades = txn.get("waiverMoves"), txn.get("trades")
        hist_waiver_avg = moves / 2 if moves is not None else None
        hist_trade_avg = trades / 2 if trades is not None else None
        live_waiver = claims_by_mgr.get(m, 0)
        live_trades = trades_by_mgr.get(m, 0)
        expected = (
            hist_waiver_avg * (elapsed_gw / lg.season_gws if elapsed_gw else 1) if hist_waiver_avg is not None else None
        )
        ratio = (live_waiver / expected) if expected else None
        rows.append(
            {
                "manager": m,
                "liveWaiver": live_waiver,
                "histWaiverAvg": hist_waiver_avg,
                "expected": expected,
                "pace": pace_chip(ratio),
                "liveTrades": live_trades,
                "histTradeAvg": hist_trade_avg,
            }
        )
    return rows


def auction_spend_by_manager(rosters_csv_path: Path = RAW_SEASON / "current_rosters_v2.csv") -> dict[Manager, float]:
    """Total each manager bid at the live auction: a draft-day fact that does not change when a pick is later
    dropped (the money is gone either way). The waiver pool is separate: WAIVER_BASE plus whatever of the
    auction purse went unspent."""
    spend: dict[Manager, float] = {}
    with open(rosters_csv_path) as f:
        for r in csv.DictReader(f):
            mgr = canon_mgr(r.get("CurrentTeam"))
            if not mgr:
                continue
            spend[mgr] = spend.get(mgr, 0.0) + to_float(r.get("Bid"), 0.0)
    return spend


def waiver_budget_remaining(
    claim_pairs: Sequence[ClaimPair],
    lg: League,
    rosters_csv_path: Path = RAW_SEASON / "current_rosters_v2.csv",
    trade_events: Sequence[TradeEvent] | None = None,
) -> list[Row]:
    """What each manager has left: budgetRemaining = season budget - auction spend - waiver spend +/- budget
    moved by trades. Waiver spend sums every claim's bid (a free pickup contributes 0). A trade can move season
    budget between managers, so each {'type': 'budget'} asset is netted in.

    Returns [{manager, auctionSpend, waiverSpend, tradeBudgetNet, totalSpend, budgetRemaining}], tightest budget
    first: who is closest to being priced out."""
    auction_spend = auction_spend_by_manager(rosters_csv_path)
    waiver_spend: dict[Manager, float] = {}
    for p in claim_pairs:
        mgr = p.get("manager")
        if not mgr:
            continue
        waiver_spend[mgr] = waiver_spend.get(mgr, 0.0) + (p.get("bid") or 0.0)
    trade_budget_net: dict[Manager, float] = {}
    for e in trade_events or []:
        for a in e.get("assets", []):
            if a.get("type") != "budget":
                continue
            amt = a.get("amount") or 0.0
            if a.get("from"):
                trade_budget_net[a["from"]] = trade_budget_net.get(a["from"], 0.0) - amt
            if a.get("to"):
                trade_budget_net[a["to"]] = trade_budget_net.get(a["to"], 0.0) + amt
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


def _waiver_candidates(
    free_agent_rows: Sequence[Mapping[str, str]],
    latest_week: PlayerWeek | None,
    lg: League,
    players_index: PlayerIndex | None,
) -> list[Row]:
    """Undrafted free agents who have played, best actual FPG first, each against his own preseason projection.

    The free-agent file is a draft-day snapshot, so pass the ownership-patched `players_index` to drop anyone
    since claimed. Players who left the league or are long-term injured (config overrides) are excluded. Team,
    position eligibility and club come from the live stats row when there is one: the file's club is a
    2025-26 snapshot (some rows carry two clubs, "MCI/NOT")."""
    out: list[Row] = []
    for r in free_agent_rows:
        pid = r.get("PlayerID") or r.get("ID", "").strip("*")
        held = players_index.get(pid) if players_index is not None else None
        if held and held["owned"]:
            continue
        if r.get("Player") in lg.departed or r.get("Player") in lg.injured:
            continue
        live = latest_week["stats"].get(pid) if latest_week else None
        if not live or live["GP"] < 1 or live["FPts"] <= 0:
            continue
        proj_fpg = to_float(r.get("proj_FPG")) if r.get("proj_FPG") not in (None, "") else None
        actual_fpg = live["FPG"] or (live["FPts"] / live["GP"])
        signal = (
            "no preseason projection"
            if not proj_fpg
            else ("beating projection" if actual_fpg > proj_fpg else "below projection")
        )
        delta_pct = ((actual_fpg - proj_fpg) / proj_fpg * 100) if proj_fpg else None
        out.append(
            {
                "name": r.get("Player"),
                "team": live.get("team") or r.get("Team"),
                "pos": (r.get("PrimaryPos") or r.get("Position") or "").split(",")[0].strip(),
                "posEligible": live.get("posEligible") or _parse_pos_eligible(r.get("Position")),
                "actualFPG": round(actual_fpg, 2),
                "projFPG": proj_fpg,
                "deltaPct": round(delta_pct, 1) if delta_pct is not None else None,
                "signal": signal,
                "gamesPlayed": live["GP"],
            }
        )
    out.sort(key=lambda r: r["actualFPG"], reverse=True)
    return out


def waiver_value_finder(
    free_agent_rows: Sequence[Mapping[str, str]],
    latest_week: PlayerWeek | None,
    lg: League,
    top_n: int = 15,
    players_index: PlayerIndex | None = None,
) -> list[Row]:
    """The top `top_n` free agents outperforming their preseason projection (or with none): the "get ahead of
    the league" panel."""
    return _waiver_candidates(free_agent_rows, latest_week, lg, players_index)[:top_n]


def waiver_value_by_position(
    free_agent_rows: Sequence[Mapping[str, str]],
    latest_week: PlayerWeek | None,
    lg: League,
    players_index: PlayerIndex | None = None,
    per_pos_n: int = 10,
) -> dict[str, list[Row]]:
    """The top `per_pos_n` free agents at each of G/D/M/F. A flat list is swamped by attacking midfielders and
    forwards and starves keeper and defender coverage."""
    out = _waiver_candidates(free_agent_rows, latest_week, lg, players_index)
    return {pos: [r for r in out if r["pos"] == pos][:per_pos_n] for pos in POS_ORDER}


def replacement_fpg_by_position(
    free_agent_rows: Sequence[Mapping[str, str]], latest_week: PlayerWeek | None, players_index: PlayerIndex, lg: League
) -> dict[str, float]:
    """The best available free agent's FPG at each position right now: the replacement level a rostered player
    is measured against (holding_too_long_watch), from one source so every consumer reads the same number.
    {} until a gameweek is loaded."""
    if not latest_week:
        return {}
    by_pos = waiver_value_by_position(free_agent_rows, latest_week, lg, players_index=players_index, per_pos_n=1)
    return {pos: rows[0]["actualFPG"] for pos, rows in by_pos.items() if rows}
