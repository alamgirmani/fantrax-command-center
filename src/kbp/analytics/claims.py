"""Waiver claims as the league sees them: pair each add with the drop it paid for, classify the pool it came
from, and summarise the bids that failed."""

from datetime import datetime

from kbp.domain.rules import classify_claim_pool
from kbp.ingest.csv_parsers import PlayerNameIndex, canon_mgr


def pair_claims(rows, players_index, season_fpts_fn):
    """players_index: {pid: {...}} (fairValue/verdict/name lookup).
    season_fpts_fn: pid -> float|None, latest-week FPts for that player."""
    names = PlayerNameIndex(players_index)

    def find_pid(name, team=None):
        return names.find(name, team)

    executed = [r for r in rows if r["gw"] != ""]
    # A claim with no gameweek is one that lost the bid. Dates become strings here, the form the state stores.
    failed_bids = [{**r, "dt": str(r["dt"]) if r["dt"] else ""} for r in rows if r["gw"] == "" and r["type"] == "Claim"]
    by_mgr = {}
    for r in executed:
        by_mgr.setdefault(r["manager"], []).append(r)

    pairs, unmatched = [], []
    for mgr, g in by_mgr.items():
        g = sorted(g, key=lambda r: (r["dt"] or datetime.min, r["__i"]))
        claims = [r for r in g if r["type"] == "Claim"]
        drops = [r for r in g if r["type"] == "Drop"]
        n = min(len(claims), len(drops))
        for i in range(n):
            c, d = claims[i], drops[i]
            add_pid, drop_pid = find_pid(c["player"], c.get("playerTeam")), find_pid(d["player"], d.get("playerTeam"))
            add_p = players_index.get(add_pid) if add_pid else None
            drop_p = players_index.get(drop_pid) if drop_pid else None
            pairs.append(
                {
                    "manager": mgr,
                    "dt": c["dt"].isoformat() if c["dt"] else None,
                    "gw": c["gw"],
                    "bid": c["bid"],
                    "pool": classify_claim_pool(c["bid"]),
                    "addPlayer": c["player"],
                    "addTeam": c["playerTeam"],
                    "addPos": c["pos"],
                    "addPid": add_pid,
                    "dropPlayer": d["player"],
                    "dropTeam": d["playerTeam"],
                    "dropPos": d["pos"],
                    "dropPid": drop_pid,
                    "addFairValue": add_p.get("fairValue") if add_p else None,
                    "addVerdict": add_p.get("verdict") if add_p else None,
                    "dropFairValue": drop_p.get("fairValue") if drop_p else None,
                    "addFPts": season_fpts_fn(add_pid) if add_pid else None,
                    "dropFPts": season_fpts_fn(drop_pid) if drop_pid else None,
                }
            )
        unmatched.extend(
            {"manager": mgr, "type": "Claim-only", "player": c["player"], "bid": c["bid"]} for c in claims[n:]
        )
        unmatched.extend({"manager": mgr, "type": "Drop-only", "player": d["player"]} for d in drops[n:])

    pairs.sort(key=lambda p: p["dt"] or "", reverse=True)
    return {"pairs": pairs, "unmatched": unmatched, "failedBids": failed_bids}


def failed_bid_summary(failed_bids, claim_pairs):
    """Per-manager 'misses' — waiver claims that were submitted but LOST
    the bid war (Fantrax export marks these with a blank Gameweek; already
    excluded from every 'adds'/'moves' count everywhere else in this
    module, since claim_pairs/timeline stints are built only from EXECUTED
    claims). Added 2026-08-28 per the user directly: "the successful
    claims only has to count, the failure claims are useful for other
    metrics which you need to document in misses or elsewhere. This has to
    reflect universally across the system." The counting side of that was
    already true everywhere (numAdds, waiver_pace_table, waiver_summary
    all consume claim_pairs, which only ever contains executed rows) — the
    actual gap was that failed bids were computed every week
    (pair_claims's failedBids) and stored in state, but never rendered
    anywhere in the current 4-live-tab build. This is the fix: surface
    them as their own first-class 'misses' read instead of silently
    discarding a real behavioral signal (who's aggressive-but-losing vs.
    who never even tries).

    For each miss, best-effort identifies who actually won that player and
    at what price by matching on player name against claim_pairs (nearest
    successful claim by date) — turns "you lost a bid" into "you bid $19
    on Ola Aina, Emperors United got him at $21," which is the actionable
    version. Returns {manager: {numMisses, totalBidOnMisses, misses:
    [{name, pos, bid, dt, wonBy, winningBid}], sorted worst (highest lost
    bid) first}}."""
    # player name -> successful claims for that player, sorted by date, for
    # nearest-date winner lookup.
    by_player = {}
    for p in claim_pairs:
        by_player.setdefault(p.get("addPlayer"), []).append(p)
    for name in by_player:
        by_player[name].sort(key=lambda p: p.get("dt") or "")

    def find_winner(player_name, miss_dt):
        candidates = by_player.get(player_name)
        if not candidates:
            return None, None
        if not miss_dt:
            best = candidates[0]
        else:
            best = min(candidates, key=lambda p: abs(_dt_diff_seconds(p.get("dt"), miss_dt)))
        return best.get("manager"), best.get("bid")

    out = {}
    for fb in failed_bids or []:
        mgr = canon_mgr(fb.get("manager"))
        d = out.setdefault(mgr, {"numMisses": 0, "totalBidOnMisses": 0.0, "misses": []})
        won_by, winning_bid = find_winner(fb.get("player"), fb.get("dt"))
        d["numMisses"] += 1
        d["totalBidOnMisses"] += fb.get("bid") or 0.0
        d["misses"].append(
            {
                "name": fb.get("player"),
                "pos": fb.get("pos"),
                "bid": fb.get("bid"),
                "dt": fb.get("dt"),
                "wonBy": won_by if won_by != mgr else None,
                "winningBid": winning_bid if won_by != mgr else None,
            }
        )
    for d in out.values():
        d["misses"].sort(key=lambda m: -(m["bid"] or 0.0))
        d["totalBidOnMisses"] = round(d["totalBidOnMisses"], 2)
    return out


def _dt_diff_seconds(dt_a, dt_b):
    """Best-effort |a - b| in seconds for two ISO-ish datetime strings (or
    datetime objects); returns a large number if either can't be parsed,
    so an unparseable date sorts last rather than crashing the nearest-
    match lookup in failed_bid_summary()."""

    def to_dt(v):
        if v is None:
            return None
        if isinstance(v, datetime):
            return v
        try:
            return datetime.fromisoformat(str(v))
        except ValueError:
            return None

    a, b = to_dt(dt_a), to_dt(dt_b)
    if a is None or b is None:
        return float("inf")
    return abs((a - b).total_seconds())
