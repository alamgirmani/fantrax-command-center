"""Who held which player, and when: the ownership timeline built from the draft, claims and trades, and the
manager-behaviour reads taken from it (drop patterns, reactive pickups, holding a faded player too long)."""

from collections.abc import Collection, Iterator, Mapping, Sequence
from itertools import chain
from typing import Any

from kbp.analytics.players import recent_window_avg
from kbp.domain import players as dplayers
from kbp.domain.rules import points_between
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.records import (
    DraftPick,
    GwLabel,
    Manager,
    Pid,
    PlayerIndex,
    PlayerWeek,
    Row,
    SeasonState,
    Stint,
    Timeline,
    TimelineEntry,
)

# A "holding too long" flag needs two gates between "trending down" and "flagged":
#   1. COST: the stint's bid must clear SUNK_COST_MIN_BID. A $1-3 flier trending down has nothing real sunk.
#   2. OUTPUT LEVEL, not direction: the player's recent (last three gameweeks) average must be below the best
#      free agent at his position right now, i.e. a free upgrade is sitting there and was not taken.
# Trending down alone flagged 63 of ~180 rostered players at GW3, including some of the best in the pool. Severity
# is cost * gap, so a big-money bust that is badly underwater outranks a cheap claim that is slightly underwater.
SUNK_COST_MIN_BID = 5.0


def _holding_row(
    pid: Pid,
    t: TimelineEntry,
    trend: Mapping[str, Any],
    player_weeks: Sequence[PlayerWeek],
    replacement_fpg_by_pos: Mapping[str, float],
) -> Row | None:
    """One trending-down, currently held player as a "holding too long" finding, or None when no real money is
    sunk in him or he still outproduces the best free agent at his position."""
    last = t["stints"][-1]
    cost = last.get("bid") or 0.0
    if cost < SUNK_COST_MIN_BID:
        return None  # nothing real sunk -- routine churn, not a bias to flag
    repl = replacement_fpg_by_pos.get((t["pos"] or "").split(",")[0].strip())
    recent_avg = recent_window_avg(pid, player_weeks, n=3)
    if recent_avg is None or repl is None or recent_avg >= repl:
        return None  # still outproducing the best thing available on waivers -- not a mistake yet
    gap = repl - recent_avg
    return {
        "name": t["name"],
        "pos": t["pos"],
        "posEligible": t.get("posEligible") or [],
        "owner": last["owner"],
        "startGw": last["startGw"],
        "cost": cost,
        "recentAvg": round(recent_avg, 2),
        "replacementFpg": round(repl, 2),
        "gap": round(gap, 2),
        "trendPct": trend["trendPct"],
        "seasonAvg": trend["avg"],
        "severity": round(cost * gap, 1),
    }


def holding_too_long_watch(
    timeline: Timeline,
    traits_result: Mapping[str, Any],
    player_weeks: Sequence[PlayerWeek],
    replacement_fpg_by_pos: Mapping[str, float],
) -> Row:
    """Rostered players, trending down, with real money sunk, whose recent output is below the best free agent
    at their position. Returns {'ready': False, ...} until player_traits is ready, else {'ready': True,
    'rows': [...]} worst first."""
    if not traits_result.get("ready"):
        return {
            "ready": False,
            "weeksLoaded": traits_result.get("weeksLoaded", 0),
            "weeksNeeded": traits_result.get("weeksNeeded", 3),
            "rows": [],
        }
    trending_down = {t["pid"]: t for t in traits_result["traits"] if "Trending down" in t["tags"]}
    candidates = (
        (pid, t, trending_down[pid])
        for pid, t in timeline.items()
        if t["stints"] and t["stints"][-1]["ongoing"] and pid in trending_down
    )
    rows = [
        row
        for pid, t, trend in candidates
        if (row := _holding_row(pid, t, trend, player_weeks, replacement_fpg_by_pos)) is not None
    ]
    rows.sort(key=lambda r: -r["severity"])
    return {"ready": True, "rows": rows}


def build_asset_timeline(
    state: SeasonState,
    players_orig: PlayerIndex,
    players_current: PlayerIndex,
    draft_picks: Sequence[DraftPick] | None = None,
) -> Timeline:
    """Each player's ownership history this season, from the auction through every claim, drop and trade.

    `players_orig` must be the unpatched draft-day index: apply_ownership_updates overwrites owner and bid as a
    player moves, so the original drafter is unrecoverable from the patched one. `players_current` is the
    patched index, used only for final status. `draft_picks` (Fantrax's own record) is authoritative for the
    auction when given.

    Returns {pid: entry}; see records.TimelineEntry. Only players with at least one transaction appear: a
    free agent never drafted, claimed or traded has no story. `postDropPts` is the points since his latest
    departure while he is a free agent (None while rostered)."""
    player_weeks = state.get("player_weeks") or []
    live = dplayers.live_identities(player_weeks)
    events = _ownership_events(state, {**live, **players_orig}, draft_picks)
    timeline: Timeline = {}
    for pid, evs in events.items():
        evs.sort(key=lambda e: e[0])
        stints = _stints_from_events(evs)
        for s in stints:
            s["pts"] = points_between(pid, s["startGw"], s["endGw"], player_weeks)
        _attach_free_agent_gaps(pid, stints, player_weeks)
        p_cur = players_current.get(pid) or live.get(pid, {})  # waiver-only players are not in the index
        timeline[pid] = _timeline_entry(pid, stints, players_orig.get(pid, {}), p_cur, player_weeks)
    return timeline


type Event = tuple[str, str, Manager | None, GwLabel | None, float | None]  # (dt, kind, manager, gw, bid)


def _auction_events(
    known: Mapping[Pid, Mapping[str, Any]], draft_picks: Sequence[DraftPick] | None
) -> Iterator[tuple[Pid, Event]]:
    """The auction. Fantrax's draft record is authoritative: the draft-day player index is built from rosters
    taken after the first cuts, so a player drafted and released before GW1 shows there as undrafted."""
    picks: Sequence[Mapping[str, Any]] = draft_picks or [
        {"manager": p.get("owner"), "bid": p.get("bid"), "playerId": pid} for pid, p in known.items() if p.get("owned")
    ]
    for pick in picks:
        yield pick["playerId"], ("", "auction", pick["manager"], None, pick["bid"])


def _claim_events(state: SeasonState) -> Iterator[tuple[Pid, Event]]:
    for pair in state.get("claim_pairs") or []:
        dt = pair.get("dt") or ""
        if add_pid := pair.get("addPid"):
            yield add_pid, (dt, "waiver_add", pair["manager"], pair.get("gw"), pair.get("bid"))
        if drop_pid := pair.get("dropPid"):
            yield drop_pid, (dt, "drop", None, pair.get("gw"), None)


def _trade_events(state: SeasonState, names: PlayerNameIndex) -> Iterator[tuple[Pid, Event]]:
    for evt in state.get("trade_events") or []:
        for asset in evt.get("assets", []):
            if asset.get("type") != "player":
                continue
            if pid := names.find(asset.get("player"), asset.get("team")):
                yield pid, (evt.get("dt") or "", "trade_in", asset.get("to"), evt.get("gw"), None)


def _ownership_events(
    state: SeasonState, known: Mapping[Pid, Mapping[str, Any]], draft_picks: Sequence[DraftPick] | None
) -> dict[Pid, list[Event]]:
    """{pid: [(dt, kind, manager_or_None, gw, bid)]}: the auction, every waiver add/drop and every trade."""
    events: dict[Pid, list[Event]] = {}
    for pid, event in chain(
        _auction_events(known, draft_picks), _claim_events(state), _trade_events(state, PlayerNameIndex(known))
    ):
        events.setdefault(pid, []).append(event)
    return events


def _stint(
    owner: Manager | None, kind: str, start_gw: GwLabel | None, end_gw: GwLabel | None, bid: float | None, ongoing: bool
) -> Stint:
    return {"owner": owner, "type": kind, "startGw": start_gw, "endGw": end_gw, "bid": bid, "ongoing": ongoing}


def _stints_from_events(evs: Sequence[Event]) -> list[Stint]:
    """Chronological events -> ownership stints. A manager re-claiming a player they already own (a real
    pattern in the raw export, e.g. a roster-slot correction) is a no-op, not a drop-and-reacquire: it would
    misreport a clean hold as churn and double-count points across the artificial boundary."""
    stints: list[Stint] = []
    cur: tuple[Manager | None, str, GwLabel | None, float | None] | None = None  # the open stint
    for _dt, kind, mgr, gw, bid in evs:
        if kind in ("auction", "waiver_add", "trade_in"):
            if cur and mgr == cur[0]:
                continue
            if cur:  # a genuine ownership change without an explicit drop event first
                stints.append(_stint(*cur[:3], gw, cur[3], False))
            cur = (mgr, kind, gw, bid)
        elif kind == "drop" and cur:
            stints.append(_stint(*cur[:3], gw, cur[3], False))
            cur = None
    if cur:
        stints.append(_stint(*cur[:3], None, cur[3], True))
    return stints


def _attach_free_agent_gaps(pid: Pid, stints: list[Stint], player_weeks: Sequence[PlayerWeek]) -> None:
    """For every completed stint, the points pid scored between that stint ending and the next one starting
    (or through the latest loaded week if nobody claimed him since). That production belongs to neither
    manager: it is the "already broke out as a free agent, hence the bidding war" window. Stored on the stint
    as gapPts/gapClaimedBy so drop_pattern_summary and the page need no second structure to keep in sync."""
    for i, s in enumerate(stints):
        if s["ongoing"]:
            continue
        nxt = stints[i + 1] if i + 1 < len(stints) else None
        s["gapPts"] = points_between(pid, s["endGw"], nxt["startGw"] if nxt else None, player_weeks)
        s["gapClaimedBy"] = nxt["owner"] if nxt else None


def _total_pts(pid: Pid, player_weeks: Sequence[PlayerWeek]) -> float | None:
    """The player's season total at the latest loaded week (0 if he has no line there), or None with no weeks."""
    if not player_weeks:
        return None
    latest = player_weeks[-1]["stats"].get(pid)
    return latest["FPts"] if latest else 0.0


def _prefer(key: str, first: Mapping[str, Any], second: Mapping[str, Any], default: Any = None) -> Any:
    """`key` from `first`, else from `second`, else `default` (a falsy value counts as absent)."""
    return first.get(key) or second.get(key) or default


def _timeline_entry(
    pid: Pid,
    stints: list[Stint],
    p_orig: Mapping[str, Any],
    p_cur: Mapping[str, Any],
    player_weeks: Sequence[PlayerWeek],
) -> TimelineEntry:
    owner_now = stints[-1]["owner"] if stints and stints[-1]["ongoing"] else None
    # Currently unowned means the last stint is the completed one whose gapPts already is "points since
    # leaving" (nobody claimed him since, so it ran through the latest loaded week).
    post_drop_pts = stints[-1].get("gapPts") if stints and not owner_now else None
    return {
        # pos/team prefer the PATCHED/current index, kept live-refreshed by refresh_positions_from_live_stats;
        # reading the unpatched draft-day snapshot first made that refresh dead code (a midfielder tagged 'D').
        "name": _prefer("name", p_orig, p_cur),
        "pos": _prefer("pos", p_cur, p_orig),
        "posEligible": _prefer("posEligible", p_cur, p_orig, []),
        "team": _prefer("team", p_cur, p_orig),
        "currentOwner": owner_now,
        "currentStatus": f"Rostered by {owner_now}" if owner_now else "Free agent",
        "stints": stints,
        "totalPts": _total_pts(pid, player_weeks),
        "postDropPts": post_drop_pts,
    }


def _new_drop_tally() -> Row:
    return {
        "numDrops": 0,
        "totalHeldPts": 0.0,
        "totalPostDropPts": 0.0,
        "regretDrops": [],
        "numAdds": 0,
        "totalAddedPts": 0.0,
    }


def _tally_ended_stint(d: Row, t: TimelineEntry, i: int, departed: Collection[str]) -> None:
    """Count a stint that ended in a drop: what he scored while held, and what he scored afterwards (as a free
    agent, then for the next owner). A player who left the league is no regret."""
    stints, s = t["stints"], t["stints"][i]
    d["numDrops"] += 1
    held_pts = s["pts"] or 0.0
    d["totalHeldPts"] += held_pts
    gap_pts = s.get("gapPts") or 0.0
    next_pts = (stints[i + 1]["pts"] if i + 1 < len(stints) else None) or 0.0
    post_pts = gap_pts + next_pts
    d["totalPostDropPts"] += post_pts
    if post_pts > 0 and t["name"] not in departed:
        d["regretDrops"].append(
            {
                "name": t["name"],
                "pos": t["pos"],
                "heldPts": round(held_pts, 1),
                "gapPts": round(gap_pts, 1),
                "nextOwnerPts": round(next_pts, 1),
                "postPts": round(post_pts, 1),
                "gw": s["endGw"],
                "claimedBy": s.get("gapClaimedBy"),
            }
        )


def drop_pattern_summary(timeline: Timeline, departed: Collection[str]) -> dict[Manager, Row]:
    """Per manager, how often he cut a player and what those players did afterwards.

    Regret = the free-agent-window production after the drop (gapPts) plus whatever the next owner then scored
    with him. Both halves count: a player who breaks out while still unclaimed is a real signal the drop was
    premature, as much as one who breaks out on a rival's roster. A manager's own departed players (left the
    league) are not regret.

    Returns {manager: {numDrops, totalHeldPts, totalPostDropPts, avgPostDropPts, regretDrops: [{name, pos,
    heldPts, gapPts, nextOwnerPts, postPts, gw, claimedBy}] worst first, numAdds, totalAddedPts}}."""
    out: dict[Manager, Row] = {}
    for t in timeline.values():
        for i, s in enumerate(t["stints"]):
            if s["owner"] is None:
                continue
            d = out.setdefault(s["owner"], _new_drop_tally())
            if s["type"] in ("waiver_add", "trade_in"):
                d["numAdds"] += 1
                d["totalAddedPts"] += s["pts"] or 0.0
            if not s["ongoing"]:
                _tally_ended_stint(d, t, i, departed)
    for d in out.values():
        d["regretDrops"].sort(key=lambda r: -r["postPts"])
        d["avgPostDropPts"] = round(d["totalPostDropPts"] / d["numDrops"], 2) if d["numDrops"] else None
    return out


def manager_verdict(d: Row, num_cold_holds: int) -> tuple[str, str]:
    """One label and note for a manager's drop pattern, from drop_pattern_summary's per-manager dict and his
    current count of cold holds (holding_too_long_watch). VERDICT_COLOR's keys must match the labels returned
    here exactly, which is why the two live together."""
    n_regret = len(d["regretDrops"])
    regret_rate = (n_regret / d["numDrops"]) if d["numDrops"] else 0.0
    if d["numDrops"] == 0 and num_cold_holds == 0:
        return ("Passive", "No churn on record yet.")
    if regret_rate >= 0.34 and num_cold_holds >= 1:
        return (
            "Impatient + sunk cost",
            f"{n_regret} cut(s) that kept producing, AND {num_cold_holds} cold pick(s) still rostered.",
        )
    if regret_rate >= 0.34:
        return (
            "Impatient cutter",
            f"{n_regret} of {d['numDrops']} cuts kept producing for whoever/wherever they went next.",
        )
    if num_cold_holds >= 2:
        return ("Sunk-cost risk", f"{num_cold_holds} declining pick(s) still on the roster.")
    if d["numDrops"] > 0:
        return ("Clean cutter", f"{d['numDrops']} cut(s), none that clearly backfired so far.")
    return ("Barely churns", f"{d['numAdds']} add(s), no drops yet.")


VERDICT_COLOR = {
    "Impatient + sunk cost": "var(--status-critical)",
    "Impatient cutter": "var(--status-critical)",
    "Sunk-cost risk": "var(--status-warning,#b45309)",
    "Clean cutter": "var(--status-good)",
    "Passive": "var(--text-muted)",
    "Barely churns": "var(--text-muted)",
}


def reactive_pickup_watch(
    timeline: Timeline, player_weeks: Sequence[PlayerWeek], min_gap_pts: float = 3.0
) -> list[Row]:
    """The mirror of the regret list: waiver or trade adds where the player had already produced at least
    `min_gap_pts` as a free agent (or on a rival's cut) before this manager's claim took effect.

    Not hindsight: the production being chased happened strictly before the claim's gameweek, so it was knowable
    at decision time. The finding is "you paid a known-production premium", the flip side of catching a player
    early. A player never drafted has no earlier stint, so his first event is this claim; the gap then runs from
    season start to the claim's gameweek (Mathias Jensen: 17.5 FPts as a GW1 free agent, claimed for GW2).

    Returns [{name, pos, posEligible, manager, bid, gapPts, droppedBy, claimedGw}], biggest chased gap first."""
    rows: list[Row] = []
    for pid, t in timeline.items():
        stints = t["stints"]
        for i, s in enumerate(stints):
            if s["type"] not in ("waiver_add", "trade_in"):
                continue
            if i == 0:
                gap_pts = points_between(pid, None, s["startGw"], player_weeks)
                dropped_by = None
            else:
                prev = stints[i - 1]
                if prev["ongoing"]:
                    continue
                gap_pts = prev.get("gapPts")
                dropped_by = prev["owner"]
            if gap_pts and gap_pts >= min_gap_pts:
                rows.append(
                    {
                        "name": t["name"],
                        "pos": t["pos"],
                        "posEligible": t.get("posEligible") or [],
                        "manager": s["owner"],
                        "bid": s["bid"],
                        "gapPts": round(gap_pts, 1),
                        "droppedBy": dropped_by,
                        "claimedGw": s["startGw"],
                    }
                )
    rows.sort(key=lambda r: -r["gapPts"])
    return rows
