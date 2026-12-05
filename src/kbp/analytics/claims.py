"""Waiver claims as the league sees them: pair each add with the drop it paid for, classify the pool it came
from, and summarise the bids that failed."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from kbp.domain.rules import SeasonFptsFn, classify_claim_pool
from kbp.ingest.csv_parsers import PlayerNameIndex, canon_mgr
from kbp.league import League
from kbp.records import ClaimPair, FailedBid, Manager, Pid, Row


def _run_gameweeks(rows: Sequence[Row]) -> dict[str, str]:
    """{waiver run (its raw date): gameweek}, from the executed rows; a run whose rows disagree is left out."""
    seen: dict[str, set[str]] = {}
    for r in rows:
        if r["gw"] != "":
            seen.setdefault(r.get("dateRaw", ""), set()).add(r["gw"])
    return {run: next(iter(gws)) for run, gws in seen.items() if len(gws) == 1}


def _failed_bids(rows: Sequence[Row]) -> list[Row]:
    """A claim with no gameweek is one that lost the bid: Fantrax leaves the Gameweek column blank for it. Its
    gameweek is the one the executed claims of the same waiver run (same date and time) went to; it stays blank
    when nothing in that run executed. Dates become strings here, the form the state stores, and the parse-order
    tiebreaker (`__i`) stays behind: it is a sorting helper, not part of the record."""
    runs = _run_gameweeks(rows)
    return [
        {
            **{k: v for k, v in r.items() if k != "__i"},
            "dt": str(r["dt"]) if r["dt"] else "",
            "gw": runs.get(r.get("dateRaw", ""), ""),
        }
        for r in rows
        if r["gw"] == "" and r["type"] == "Claim"
    ]


def _pair(
    mgr: Manager,
    claim: Row,
    drop: Row,
    names: PlayerNameIndex,
    players_index: Mapping[Pid, Mapping[str, Any]],
    season_fpts_fn: SeasonFptsFn,
) -> Row:
    """One executed claim joined with the drop that paid for it, with both players' ids, values and points."""
    add_pid = names.find(claim["player"], claim.get("playerTeam"))
    drop_pid = names.find(drop["player"], drop.get("playerTeam"))
    add_p = players_index.get(add_pid) if add_pid else None
    drop_p = players_index.get(drop_pid) if drop_pid else None
    return {
        "manager": mgr,
        "dt": claim["dt"].isoformat() if claim["dt"] else None,
        "gw": claim["gw"],
        "bid": claim["bid"],
        "pool": classify_claim_pool(claim["bid"]),
        "addPlayer": claim["player"],
        "addTeam": claim["playerTeam"],
        "addPos": claim["pos"],
        "addPid": add_pid,
        "dropPlayer": drop["player"],
        "dropTeam": drop["playerTeam"],
        "dropPos": drop["pos"],
        "dropPid": drop_pid,
        "addFairValue": add_p.get("fairValue") if add_p else None,
        "addVerdict": add_p.get("verdict") if add_p else None,
        "dropFairValue": drop_p.get("fairValue") if drop_p else None,
        "addFPts": season_fpts_fn(add_pid) if add_pid else None,
        "dropFPts": season_fpts_fn(drop_pid) if drop_pid else None,
    }


def _pair_manager(
    mgr: Manager,
    rows: Sequence[Row],
    names: PlayerNameIndex,
    players_index: Mapping[Pid, Mapping[str, Any]],
    season_fpts_fn: SeasonFptsFn,
) -> tuple[list[Row], list[Row]]:
    """One manager's claims and drops, oldest first, paired in order. Returns (pairs, the claims and drops left
    over when the counts differ)."""
    rows = sorted(rows, key=lambda r: (r["dt"] or datetime.min, r["__i"]))
    claims = [r for r in rows if r["type"] == "Claim"]
    drops = [r for r in rows if r["type"] == "Drop"]
    n = min(len(claims), len(drops))
    pairs = [_pair(mgr, claims[i], drops[i], names, players_index, season_fpts_fn) for i in range(n)]
    unmatched = [{"manager": mgr, "type": "Claim-only", "player": c["player"], "bid": c["bid"]} for c in claims[n:]]
    unmatched += [{"manager": mgr, "type": "Drop-only", "player": d["player"]} for d in drops[n:]]
    return pairs, unmatched


def pair_claims(
    rows: Sequence[Row], players_index: Mapping[Pid, Mapping[str, Any]], season_fpts_fn: SeasonFptsFn
) -> Row:
    """Pair each executed claim with the drop it paid for, manager by manager in date order.

    `players_index` supplies names, fair values and verdicts; `season_fpts_fn` a player's latest cumulative FPts.
    A claim with no gameweek lost the bid and goes to `failedBids`. Returns {'pairs' (newest first), 'unmatched'
    (a claim or a drop with no partner), 'failedBids'}."""
    names = PlayerNameIndex(players_index)
    by_mgr: dict[Manager, list[Row]] = {}
    for r in rows:
        if r["gw"] != "":
            by_mgr.setdefault(r["manager"], []).append(r)

    pairs: list[Row] = []
    unmatched: list[Row] = []
    for mgr, group in by_mgr.items():
        mgr_pairs, mgr_unmatched = _pair_manager(mgr, group, names, players_index, season_fpts_fn)
        pairs += mgr_pairs
        unmatched += mgr_unmatched
    pairs.sort(key=lambda p: p["dt"] or "", reverse=True)
    return {"pairs": pairs, "unmatched": unmatched, "failedBids": _failed_bids(rows)}


def _successful_claims_by_player(claim_pairs: Sequence[ClaimPair]) -> dict[str | None, list[ClaimPair]]:
    """player name -> the successful claims for him, sorted by date, for the nearest-date winner lookup."""
    by_player: dict[str | None, list[ClaimPair]] = {}
    for p in claim_pairs:
        by_player.setdefault(p.get("addPlayer"), []).append(p)
    for claims_for in by_player.values():
        claims_for.sort(key=lambda p: p.get("dt") or "")
    return by_player


def _find_winner(
    by_player: Mapping[str | None, Sequence[ClaimPair]], player_name: str | None, miss_dt: str | None
) -> tuple[str | None, float | None]:
    """(manager, price) of the successful claim on this player nearest in time to the lost bid."""
    candidates = by_player.get(player_name)
    if not candidates:
        return None, None
    nearest = (lambda p: abs(_dt_diff_seconds(p.get("dt"), miss_dt))) if miss_dt else (lambda p: 0.0)
    best = min(candidates, key=nearest)  # no date to go by: min of equal keys is the first, the earliest
    return best.get("manager"), best.get("bid")


def _miss_row(fb: FailedBid, mgr: Manager, by_player: Mapping[str | None, Sequence[ClaimPair]]) -> Row:
    won_by, winning_bid = _find_winner(by_player, fb.get("player"), fb.get("dt"))
    others = won_by != mgr
    return {
        "name": fb.get("player"),
        "pos": fb.get("pos"),
        "bid": fb.get("bid"),
        "dt": fb.get("dt"),
        "wonBy": won_by if others else None,
        "winningBid": winning_bid if others else None,
    }


def failed_bid_summary(
    failed_bids: Sequence[FailedBid] | None, claim_pairs: Sequence[ClaimPair], lg: League
) -> dict[Manager, Row]:
    """Per manager, the claims that lost the bid war (the export leaves their gameweek blank). They are not
    counted as adds or moves anywhere, since claim_pairs holds executed claims only; here they are a behavioural
    signal of their own: who is aggressive but losing, and who never tries.

    Each miss names, best effort, who won the player and at what price (the nearest successful claim on that
    player name by date): "you bid $19 on Ola Aina, Emperors United got him at $21". Returns {manager:
    {numMisses, totalBidOnMisses, misses: [{name, pos, bid, dt, wonBy, winningBid}]}}, highest lost bid first."""
    by_player = _successful_claims_by_player(claim_pairs)
    out: dict[Manager, Row] = {}
    for fb in failed_bids or []:
        mgr = canon_mgr(fb.get("manager"), lg)
        d = out.setdefault(mgr, {"numMisses": 0, "totalBidOnMisses": 0.0, "misses": []})
        d["numMisses"] += 1
        d["totalBidOnMisses"] += fb.get("bid") or 0.0
        d["misses"].append(_miss_row(fb, mgr, by_player))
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
