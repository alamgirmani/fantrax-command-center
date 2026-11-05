"""kbp.analytics.waivers -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

import csv

from kbp.domain.rules import POS_ORDER
from kbp.ingest.csv_parsers import _parse_pos_eligible, _to_float, canon_mgr
from kbp.league import DEPARTED_PLAYERS, INJURED_PLAYERS, MGR_ORDER, SEASON_BUDGET, SEASON_GWS
from kbp.paths import RAW_SEASON


def pace_chip(ratio):
    if ratio is None:
        return {"tag": "none", "label": "no baseline"}
    if ratio >= 1.5:
        return {"tag": "hot", "label": "running hot"}
    if ratio <= 0.5:
        return {"tag": "cold", "label": "quiet so far"}
    return {"tag": "normal", "label": "on pace"}


def free_agent_sniper_summary(claim_pairs):
    """Per-manager read on the 'pool' field added 2026-09-06 (see
    classify_claim_pool) -- who's patiently waiting for the Friday-clear
    free-agent window vs. who's paying every time. A manager who's heavy on
    free_pickup claims is either well-timed (grabbing value the moment it's
    free, no bid needed) or just slow to react during the Mon-Fri paid
    window and getting lucky it survived to Friday -- this function only
    reports the raw split; distinguishing skill from luck needs looking at
    WHAT got picked up for free (addFPts), which the per-manager 'picks'
    list carries for exactly that read.

    Returns list of {manager, freeCount, paidCount, freeSharePct, paidSpend,
    picks: [{player, gw, fPts}]} sorted by freeCount descending. picks are
    every free_pickup claim for that manager, sorted by addFPts (their
    season output since) descending -- the best free snipes surface first."""
    by_mgr = {}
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
    out = []
    for mgr in MGR_ORDER:
        d = by_mgr.get(mgr)
        if not d:
            continue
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


def waiver_pace_table(claim_pairs, trade_events, standings_weeks, mgr_txn):
    """Per-manager live waiver/trade activity vs. historical 2-season baseline,
    prorated by gameweeks actually elapsed. Faithful port of renderBehaviorTable()."""
    claims_by_mgr, trades_by_mgr = {}, {}
    for p in claim_pairs:
        claims_by_mgr[p["manager"]] = claims_by_mgr.get(p["manager"], 0) + 1
    for e in trade_events:
        for t in e["teams"]:
            trades_by_mgr[t] = trades_by_mgr.get(t, 0) + 1
    elapsed_gw = len(standings_weeks)
    rows = []
    for m in MGR_ORDER:
        txn = mgr_txn.get(m, {})
        hist_waiver_avg = (txn.get("waiverMoves") / 2) if txn.get("waiverMoves") is not None else None
        hist_trade_avg = (txn.get("trades") / 2) if txn.get("trades") is not None else None
        live_waiver = claims_by_mgr.get(m, 0)
        live_trades = trades_by_mgr.get(m, 0)
        expected = (
            hist_waiver_avg * (elapsed_gw / SEASON_GWS if elapsed_gw else 1) if hist_waiver_avg is not None else None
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


def auction_spend_by_manager(rosters_csv_path=RAW_SEASON / "current_rosters_v2.csv"):
    """Fixed, historical total each manager bid at the live 2026-27 auction --
    a draft-day fact that never changes during the season, even if a pick is
    later dropped (that $ is gone either way, same logic the waiver side uses
    for 'all-time spend'). This is spend against the fixed $1,000 AUCTION_BUDGET
    ceiling; the post-auction waiver pool is a SEPARATE $500 base
    (WAIVER_BASE_BUDGET) plus whatever of the $1,000 wasn't spent here
    (WAIVER_BASE_BUDGET + (AUCTION_BUDGET - this)) -- confirmed by the user
    2026-08-27 after the old "1000 minus auction spend, no extra" guess was
    producing negative waiver balances for several managers."""
    spend = {}
    with open(rosters_csv_path) as f:
        for r in csv.DictReader(f):
            mgr = canon_mgr(r.get("CurrentTeam"))
            if not mgr:
                continue
            spend[mgr] = spend.get(mgr, 0.0) + _to_float(r.get("Bid"), 0.0)
    return spend


def waiver_budget_remaining(claim_pairs, rosters_csv_path=RAW_SEASON / "current_rosters_v2.csv", trade_events=None):
    """Live 'how much money does this manager still have' read -- added
    2026-09-09. Since SEASON_BUDGET == AUCTION_BUDGET + WAIVER_BASE_BUDGET,
    the arithmetic collapses to one subtraction:

        budgetRemaining = SEASON_BUDGET - auctionSpend - waiverSpend +/- tradeBudgetNet

    auctionSpend comes from auction_spend_by_manager() (fixed at draft day).
    waiverSpend sums EVERY claim_pairs 'bid' for that manager (free pickups
    contribute 0 naturally, since their bid is 0/None).

    `trade_events` (added 2026-09-17, the day this league's first-ever
    in-season trade included a budget-only asset): season budget can also
    move hands via a trade, not just be spent. Nets each manager's
    {'type': 'budget', 'amount', 'from', 'to'} trade assets and folds the
    total into budgetRemaining. Optional and defaults to None (treated as
    no trades) for backward compatibility.

    Returns a list of {manager, auctionSpend, waiverSpend, tradeBudgetNet,
    totalSpend, budgetRemaining}, sorted ascending by budgetRemaining
    (tightest budget first -- who's closest to being priced out of the
    rest of the season)."""
    auction_spend = auction_spend_by_manager(rosters_csv_path)
    waiver_spend = {}
    for p in claim_pairs:
        mgr = p.get("manager")
        if not mgr:
            continue
        waiver_spend[mgr] = waiver_spend.get(mgr, 0.0) + (p.get("bid") or 0.0)
    trade_budget_net = {}
    for e in trade_events or []:
        for a in e.get("assets", []):
            if a.get("type") != "budget":
                continue
            amt = a.get("amount") or 0.0
            if a.get("from"):
                trade_budget_net[a["from"]] = trade_budget_net.get(a["from"], 0.0) - amt
            if a.get("to"):
                trade_budget_net[a["to"]] = trade_budget_net.get(a["to"], 0.0) + amt
    out = []
    for mgr in MGR_ORDER:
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
                "budgetRemaining": round(SEASON_BUDGET - total_spend + t_net, 2),
            }
        )
    out.sort(key=lambda r: r["budgetRemaining"])
    return out


def waiver_value_finder(free_agent_rows, latest_week, top_n=15, players_index=None, by_position=False, per_pos_n=10):
    """Undrafted free agents outperforming their own preseason projection (or with
    no preseason read at all) — the 'get ahead of the league' panel. free_agent_rows
    come from free_agent_pool_2627.csv, a DRAFT-DAY snapshot that never changes —
    so pass the (ownership-patched) players_index to exclude anyone who's since
    been claimed off waivers this season; without it a claimed player would keep
    showing up here as if still available.

    by_position=True (added 2026-08-26 per the user) returns a dict of
    {pos: [rows]} with the top per_pos_n free agents at EACH of G/D/M/F,
    instead of one flat top_n list overall -- a flat list was getting
    swamped by attacking mids/forwards and starving keeper/defender coverage.

    'team' (added 2026-09-06): `free_agent_pool_2627.csv`'s own Team column
    is a one-time 2025-26 snapshot -- stale for real transfers since (54 of
    759 rows mismatch live team) and, for anyone who played at two clubs
    during THAT prior season, carries Fantrax's own '<old>/<older>' slash
    notation which reads as "multiple clubs" and is just confusing in a
    2026-27 context. `live` (this week's stats row) already carries a single,
    current, weekly-refreshed team per player -- prefer it whenever this
    free agent has one, same fix/reasoning as `refresh_positions_from_live_stats`."""
    out = []
    for r in free_agent_rows:
        pid = r.get("PlayerID") or r.get("ID", "").strip("*")
        if players_index is not None and players_index.get(pid, {}).get("owned"):
            continue
        if r.get("Player") in DEPARTED_PLAYERS:
            continue  # left the Premier League -- Fantrax doesn't purge, we do
        if r.get("Player") in INJURED_PLAYERS:
            continue  # long-term injury -- not a fair waiver-pickup suggestion either
        live = latest_week["stats"].get(pid) if latest_week else None
        if not live or live["GP"] < 1 or live["FPts"] <= 0:
            continue
        proj_fpg = _to_float(r.get("proj_FPG")) if r.get("proj_FPG") not in (None, "") else None
        actual_fpg = live["FPG"] or (live["FPts"] / live["GP"])
        signal = (
            "no preseason projection"
            if not proj_fpg
            else ("beating projection" if actual_fpg > proj_fpg else "below projection")
        )
        delta_pct = ((actual_fpg - proj_fpg) / proj_fpg * 100) if proj_fpg else None
        pos = (r.get("PrimaryPos") or r.get("Position") or "").split(",")[0].strip()
        # posEligible (added 2026-09-09): prefer the live stats row's own
        # eligibility list (freshest, same priority refresh_positions_from_
        # live_stats already uses for pos/team) over the draft-day free-agent
        # snapshot's Position column.
        pos_eligible = live.get("posEligible") or _parse_pos_eligible(r.get("Position"))
        team = live.get("team") or r.get("Team")
        out.append(
            {
                "name": r.get("Player"),
                "team": team,
                "pos": pos,
                "posEligible": pos_eligible,
                "actualFPG": round(actual_fpg, 2),
                "projFPG": proj_fpg,
                "deltaPct": round(delta_pct, 1) if delta_pct is not None else None,
                "signal": signal,
                "gamesPlayed": live["GP"],
            }
        )
    out.sort(key=lambda r: r["actualFPG"], reverse=True)
    if not by_position:
        return out[:top_n]
    by_pos = {}
    for pos in POS_ORDER:
        by_pos[pos] = [r for r in out if r["pos"] == pos][:per_pos_n]
    return by_pos


def replacement_fpg_by_position(free_agent_rows, latest_week, players_index):
    """Best-available-free-agent FPts/GW at each position, right now — the
    'replacement level' holding_too_long_watch() (and anything else that
    wants it) measures a currently-rostered player against, instead of just
    that player's own trend direction. Single shared source so every
    consumer (Player Movement, Bias Map) reads the identical number — added
    2026-09-09 after the Bias Map's own drop-personality card was found
    computing cold-holds off a stale, ungated version of this same signal
    while Player Movement had already been fixed (see holding_too_long_watch
    docstring). Returns {} if no player_weeks are loaded yet."""
    if not latest_week:
        return {}
    by_pos = waiver_value_finder(
        free_agent_rows, latest_week, players_index=players_index, by_position=True, per_pos_n=1
    )
    return {pos: rows[0]["actualFPG"] for pos, rows in by_pos.items() if rows}
