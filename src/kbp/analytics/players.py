"""Player-level reads of the loaded gameweeks: scoring traits, recent form, and where each manager's points come
from."""

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from kbp.domain.rules import POS_ORDER, owner_points, week_points, week_span, weekly_rate
from kbp.records import Manager, Pid, PlayerIndex, PlayerWeek, Row

PLAYER_TRAIT_MIN_WEEKS = 3


def recent_window_avg(pid: Pid, player_weeks: Sequence[PlayerWeek] | None, n: int = 3) -> float | None:
    """Average weekly FPts over the latest `n` gameweeks, for "how is he playing right now" (comparable to a
    replacement-level free agent's current output). Distinct from player_traits' season-long average, which can
    hide a recent collapse behind a strong opening. A snapshot after skipped gameweeks counts once per gameweek
    it covers, at its mean. None if he has no stats row anywhere in the window."""
    if not player_weeks:
        return None
    recent: list[float] = []
    covered = 0
    for i in range(len(player_weeks) - 1, -1, -1):
        if covered >= n:
            break
        weight = min(week_span(player_weeks, i), n - covered)
        covered += weight
        if (rate := weekly_rate(player_weeks, i, pid)) is not None:
            recent += [rate] * weight
    return (sum(recent) / len(recent)) if recent else None


def player_traits(
    player_weeks: Sequence[PlayerWeek], players_index: PlayerIndex, min_weeks: int = PLAYER_TRAIT_MIN_WEEKS
) -> Row:
    """Classify each owned player's week-to-week scoring pattern, once `min_weeks` gameweeks are loaded (one
    week is a data point, not a trait). Returns {'ready', 'weeksLoaded', 'weeksNeeded', 'traits'}; traits is
    empty until ready. The tags are a transparent heuristic on the weekly points series, and a player can carry
    several:
      - 'Workhorse': high average, low variance; startable every week.
      - 'Game-changer': ceiling well above average, whatever the average.
      - 'Streamer': low average, occasional big weeks; start for a matchup only.
      - 'Trending up' / 'Trending down': slope of the weekly series, normalised by average, clearly positive or
        negative."""
    if len(player_weeks) < min_weeks:
        return {"ready": False, "weeksLoaded": len(player_weeks), "weeksNeeded": min_weeks, "traits": []}

    traits = []
    for pid, pts in _weekly_series(player_weeks).items():
        p = players_index.get(pid)
        if not p or not p.get("owned") or len(pts) < min_weeks:
            continue
        traits.append(_trait_row(pid, p, np.array(pts)))
    traits.sort(key=lambda t: -t["avg"])
    return {"ready": True, "weeksLoaded": len(player_weeks), "weeksNeeded": min_weeks, "traits": traits}


def _weekly_series(player_weeks: Sequence[PlayerWeek]) -> dict[Pid, list[float]]:
    """{pid: [points per loaded week]}, de-cumulated from the season-cumulative snapshots."""
    series: dict[Pid, list[float]] = {}
    for i, wk in enumerate(player_weeks):
        for pid in wk["stats"]:
            pts = week_points(player_weeks, i, pid)
            if pts is not None:
                series.setdefault(pid, []).append(pts)
    return series


def _trait_tags(avg: float, cv: float | None, ceiling: float, trend_pct: float) -> list[str]:
    tags = []
    if avg >= 4.0 and cv is not None and cv <= 0.4:
        tags.append("Workhorse")
    if ceiling >= max(avg * 2.2, avg + 8):
        tags.append("Game-changer")
    if avg < 4.0 and ceiling >= 8 and (cv is None or cv > 0.7):
        tags.append("Streamer")
    tags += _trend_tags(trend_pct)
    return tags or ["Steady, unremarkable"]


def _trend_tags(trend_pct: float) -> list[str]:
    if trend_pct >= 25:
        return ["Trending up"]
    return ["Trending down"] if trend_pct <= -25 else []


def _trait_row(pid: Pid, p: Mapping[str, Any], arr: np.ndarray) -> Row:
    avg, std = float(arr.mean()), float(arr.std())
    ceiling, floor = float(arr.max()), float(arr.min())
    cv = (std / avg) if avg > 0.5 else None
    slope = float(np.polyfit(np.arange(len(arr)), arr, 1)[0]) if len(arr) >= 3 else 0.0
    trend_pct = (slope / avg * 100) if avg > 0.5 else 0.0
    return {
        "pid": pid,
        "name": p.get("name", pid),
        "pos": p.get("pos", ""),
        "posEligible": p.get("posEligible") or [],
        "owner": p.get("owner"),
        "avg": round(avg, 2),
        "stdDev": round(std, 2),
        "ceiling": round(ceiling, 2),
        "floor": round(floor, 2),
        "coefVar": round(cv, 2) if cv is not None else None,
        "trendPct": round(trend_pct, 1),
        "tags": _trait_tags(avg, cv, ceiling, trend_pct),
    }


POS_LABEL_SHORT = {"G": "GK", "D": "DEF", "M": "MID", "F": "FWD"}


def manager_engines(
    players_index: PlayerIndex, latest_week: PlayerWeek | None, player_weeks: Sequence[PlayerWeek] | None = None
) -> dict[Manager, Row]:
    """Bucket each manager's rostered players by (position, acquisition tier) and report live FPts per bucket:
    "what type of player is producing this manager's points". Auction picks are Premium, Mid or Value by
    within-position bid percentile (>= 70th, <= 30th), computed league-wide so a tier means the same thing for
    every manager; any waiver or trade pickup is 'Waiver/Trade' whatever its price, since that pool runs on
    different price dynamics. A manager whose points are 70% Value-tier defenders is winning differently from
    one living on a single Premium forward, even at equal totals.

    Points count from the acquisition, not the season total (see owner_points).

    Returns {manager: {'totalFpts', 'buckets': [{label, pos, tier, n, fpts, bid, dollarsPerPt, share,
    players: [{name, fpts, bid}]}] by fpts descending}}; {} until a week is loaded."""
    if not latest_week:
        return {}
    cutoffs = _tier_cutoffs(players_index)

    raw: dict[Manager, Row] = {}
    for pid, p in players_index.items():
        pos = (p.get("pos") or "")[:1]
        owner = p.get("owner")
        if not p.get("owned") or not owner or pos not in POS_ORDER:
            continue
        fpts = owner_points(pid, p, latest_week, player_weeks)
        bid = p.get("bid") or 0.0
        d = raw.setdefault(owner, {"totalFpts": 0.0, "buckets": {}})
        d["totalFpts"] += fpts
        b = d["buckets"].setdefault(
            (pos, _engine_tier(p, pos, cutoffs)), {"n": 0, "fpts": 0.0, "bid": 0.0, "players": []}
        )
        b["n"] += 1
        b["fpts"] += fpts
        b["bid"] += bid
        b["players"].append({"name": p.get("name"), "fpts": round(fpts, 1), "bid": bid})

    return {mgr: _engine_row(d) for mgr, d in raw.items()}


def _tier_cutoffs(players_index: PlayerIndex) -> dict[str, tuple[float, float]]:
    """{pos: (p70 bid, p30 bid)} over auction-acquired players, league-wide, so a tier means the same
    thing across managers."""
    bids_by_pos: dict[str, list[float]] = {}
    for p in players_index.values():
        bid = p.get("bid") or 0
        if p.get("owned") and (p.get("acquisition") or "auction") == "auction" and bid > 0:
            pos = (p.get("pos") or "")[:1]
            if pos:
                bids_by_pos.setdefault(pos, []).append(bid)
    return {pos: (float(np.percentile(b, 70)), float(np.percentile(b, 30))) for pos, b in bids_by_pos.items()}


def _engine_tier(p: Mapping[str, Any], pos: str, cutoffs: Mapping[str, tuple[float, float]]) -> str:
    if (p.get("acquisition") or "auction") != "auction":
        return "Waiver/Trade"
    hi, lo = cutoffs.get(pos, (None, None))
    bid = p.get("bid") or 0
    if hi is not None and bid >= hi:
        return "Premium"
    if lo is not None and bid <= lo:
        return "Value"
    return "Mid"


def _engine_row(d: Row) -> Row:
    buckets = []
    for (pos, tier), b in d["buckets"].items():
        b["players"].sort(key=lambda x: -x["fpts"])
        buckets.append(
            {
                "label": f"{POS_LABEL_SHORT[pos]} · {tier}",
                "pos": pos,
                "tier": tier,
                "n": b["n"],
                "fpts": round(b["fpts"], 1),
                "bid": round(b["bid"], 1),
                "dollarsPerPt": round(b["bid"] / b["fpts"], 2) if b["fpts"] > 0 else None,
                "share": round(100 * b["fpts"] / d["totalFpts"], 1) if d["totalFpts"] > 0 else 0.0,
                "players": b["players"][:5],
            }
        )
    buckets.sort(key=lambda x: -x["fpts"])
    return {"totalFpts": round(d["totalFpts"], 1), "buckets": buckets}


ENGINE_MISMATCH_BIG_SPENDER_HINTS = ["Explosive Bidder", "Chases Big Names", "Prestige Bias", "Ruthless"]


# Whole, distinctive words only: a substring check once matched 'Star' inside "Fast Start" and flagged a mismatch
# with no big-spender claim in the label. Check any new hint against every label in manager_profiles_v2.json.
ENGINE_MISMATCH_WAIVER_HINTS = ["Waiver Wizard", "Quietly Efficient", "Value Hunter", "Risk-Averse"]


def _mentions(label: str, hints: Sequence[str]) -> bool:
    return any(h.lower() in label.lower() for h in hints)


def _engine_verdict(flag: str, premium_share: float, note: str) -> Row:
    return {"flag": flag, "premiumShare": premium_share, "note": note}


def _big_spender_mismatch(premium_share: float, buckets: Sequence[Row]) -> str | None:
    """The note when a big-money label's points mostly come from cheaper tiers, else None."""
    non_premium = [b for b in buckets if b["tier"] != "Premium" and b["fpts"] > 0]
    top = max(non_premium, key=lambda b: b["share"]) if non_premium else None
    if premium_share < 30 and top and top["share"] >= 35:
        return (
            f"Archetype leans on big-money/marquee buys, but only {premium_share:.0f}% of this "
            f"season's live points are Premium-tier so far — the real engine right now is "
            f"{top['label']} ({top['share']:.0f}%). Small early sample; "
            f"worth re-checking as the season fills in."
        )
    return None


def _value_label_mismatch(premium_share: float) -> str | None:
    """The note when a value/waiver label's points mostly come from Premium picks, else None."""
    if premium_share >= 45:
        return (
            f"Archetype leans value/waiver, but {premium_share:.0f}% of live points are coming "
            f"from Premium-tier picks so far — playing against type this season, or the label "
            f"needs revisiting. Small early sample."
        )
    return None


def _engine_without_mismatch(share: float, makes_a_claim: bool) -> Row:
    """The verdict for a label whose claim (if it makes one) the live mix does not contradict."""
    if not makes_a_claim:
        return _engine_verdict(
            "untested on this axis",
            share,
            f"This archetype label doesn't make a clear spend-tier claim to test — Premium-tier "
            f"share of live points is {share:.0f}% for reference.",
        )
    return _engine_verdict(
        "no contradiction yet",
        share,
        f"Premium-tier share of live points: {share:.0f}%. Nothing here yet contradicts "
        f"the preseason label — not the same as confirming it, just no mismatch detected so far.",
    )


def _label_mismatch(label: str, share: float, buckets: Sequence[Row]) -> str | None:
    """The note when the live mix contradicts what the archetype label claims about spending, else None."""
    if _mentions(label, ENGINE_MISMATCH_BIG_SPENDER_HINTS) and (note := _big_spender_mismatch(share, buckets)):
        return note
    return _value_label_mismatch(share) if _mentions(label, ENGINE_MISMATCH_WAIVER_HINTS) else None


def engine_archetype_mismatch(manager: Manager, engines_row: Row | None, archetype_label: str | None) -> Row | None:
    """Does a manager's live value-tier mix match what his preseason archetype label implies? A label about
    chasing big names whose points mostly come from cheap waiver finds (or a "waiver wizard" label driven by
    Premium picks) is a finding: the label does not hold this season, or he is playing against type.

    A deliberately simple keyword test on ten hand-written labels, not a fitted model. A label with neither
    hint is reported as untested on this axis. Returns None when there is no live engine data for him."""
    if not engines_row or not engines_row.get("buckets"):
        return None
    buckets = engines_row["buckets"]
    share = round(sum(b["share"] for b in buckets if b["tier"] == "Premium"), 1)
    label = archetype_label or ""
    if mismatch := _label_mismatch(label, share, buckets):
        return _engine_verdict("mismatch", share, mismatch)
    makes_a_claim = _mentions(label, ENGINE_MISMATCH_BIG_SPENDER_HINTS) or _mentions(
        label, ENGINE_MISMATCH_WAIVER_HINTS
    )
    return _engine_without_mismatch(share, makes_a_claim)
