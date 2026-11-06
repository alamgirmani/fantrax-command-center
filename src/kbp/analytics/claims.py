"""Waiver claims as the league sees them: pair each add with the drop it paid for, classify the pool it came
from, and summarise the bids that failed."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from kbp.domain.rules import SeasonFptsFn, classify_claim_pool
from kbp.ingest.csv_parsers import PlayerNameIndex, canon_mgr
from kbp.records import ClaimPair, FailedBid, Row


def pair_claims(
    rows: Sequence[Row], players_index: Mapping[str, Mapping[str, Any]], season_fpts_fn: SeasonFptsFn
) -> Row:
    """Pair each executed claim with the drop it paid for, manager by manager in date order.

    `players_index` supplies names, fair values and verdicts; `season_fpts_fn` a player's latest cumulative FPts.
    A claim with no gameweek lost the bid and goes to `failedBids`. Returns {'pairs' (newest first), 'unmatched'
    (a claim or a drop with no partner), 'failedBids'}."""
    names = PlayerNameIndex(players_index)

    executed = [r for r in rows if r["gw"] != ""]
    # A claim with no gameweek is one that lost the bid. Dates become strings here, the form the state stores.
    failed_bids = [{**r, "dt": str(r["dt"]) if r["dt"] else ""} for r in rows if r["gw"] == "" and r["type"] == "Claim"]
    by_mgr: dict[str, list[Row]] = {}
    for r in executed:
        by_mgr.setdefault(r["manager"], []).append(r)

    pairs: list[Row] = []
    unmatched: list[Row] = []
    for mgr, g in by_mgr.items():
        g = sorted(g, key=lambda r: (r["dt"] or datetime.min, r["__i"]))
        claims = [r for r in g if r["type"] == "Claim"]
        drops = [r for r in g if r["type"] == "Drop"]
        n = min(len(claims), len(drops))
        for i in range(n):
            c, d = claims[i], drops[i]
            add_pid, drop_pid = (
                names.find(c["player"], c.get("playerTeam")),
                names.find(d["player"], d.get("playerTeam")),
            )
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


def failed_bid_summary(failed_bids: Sequence[FailedBid] | None, claim_pairs: Sequence[ClaimPair]) -> Row:
    """Per manager, the claims that lost the bid war (the export leaves their gameweek blank). They are not
    counted as adds or moves anywhere, since claim_pairs holds executed claims only; here they are a behavioural
    signal of their own: who is aggressive but losing, and who never tries.

    Each miss names, best effort, who won the player and at what price (the nearest successful claim on that
    player name by date): "you bid $19 on Ola Aina, Emperors United got him at $21". Returns {manager:
    {numMisses, totalBidOnMisses, misses: [{name, pos, bid, dt, wonBy, winningBid}]}}, highest lost bid first."""
    # player name -> successful claims for that player, sorted by date, for
    # nearest-date winner lookup.
    by_player: dict[str | None, list[ClaimPair]] = {}
    for p in claim_pairs:
        by_player.setdefault(p.get("addPlayer"), []).append(p)
    for name in by_player:
        by_player[name].sort(key=lambda p: p.get("dt") or "")

    def find_winner(player_name: str | None, miss_dt: str | None) -> tuple[str | None, float | None]:
        candidates = by_player.get(player_name)
        if not candidates:
            return None, None
        if not miss_dt:
            best = candidates[0]
        else:
            best = min(candidates, key=lambda p: abs(_dt_diff_seconds(p.get("dt"), miss_dt)))
        return best.get("manager"), best.get("bid")

    out: dict[str, Row] = {}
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


def _dt_diff_seconds(dt_a: str | None, dt_b: str | None) -> float:
    """|a - b| in seconds for two ISO-ish datetimes (strings or datetimes); infinity when either cannot be
    parsed, so an unparseable date sorts last in the nearest-match lookup instead of crashing it."""

    def to_dt(v: Any) -> datetime | None:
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
