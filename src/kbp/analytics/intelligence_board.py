"""Player Intelligence as plain data: where each manager's live points come from (by acquisition tier) and
the weekly-series traits (workhorse, game-changer, streamer, trending) of every owned player."""

from collections.abc import Sequence

from kbp.analytics import players as aplayers
from kbp.analytics.season import Season
from kbp.records import Row

GROUP_SIZE = 6  # players listed per trait group
TABLE_SIZE = 40  # rows in the full trait table
SHOWN_PLAYERS = 3  # player names shown per engine bucket

# group key -> (trait tag, sort key, descending)
TRAIT_GROUPS = {
    "workhorse": ("Workhorse", "avg", True),
    "game_changer": ("Game-changer", "ceiling", True),
    "streamer": ("Streamer", "ceiling", True),
    "trending_up": ("Trending up", "trendPct", True),
    "trending_down": ("Trending down", "trendPct", False),  # the steepest falls first
}


def engines(season: Season) -> list[Row] | None:
    """None until a gameweek is loaded; otherwise one row per manager, most live points first."""
    week = season.latest_week
    if not week:
        return None
    raw = aplayers.manager_engines(season.players, week, player_weeks=season.state["player_weeks"])
    rows = []
    for mgr, d in sorted(raw.items(), key=lambda kv: -kv[1]["totalFpts"]):
        non_premium = [b for b in d["buckets"] if b["tier"] != "Premium" and b["fpts"] > 0]
        rows.append(
            {
                "manager": mgr,
                "is_user": mgr == season.league.user_team,
                "total_fpts": d["totalFpts"],
                "premium_share": sum(b["share"] for b in d["buckets"] if b["tier"] == "Premium"),
                "engine": _bucket(non_premium[0]) if non_premium else None,
                "buckets": [_bucket(b) for b in d["buckets"]],
            }
        )
    return rows


def _bucket(b: Row) -> Row:
    return {
        "label": b["label"],
        "n": b["n"],
        "fpts": b["fpts"],
        "share": b["share"],
        "dollars_per_pt": b["dollarsPerPt"],
        "top_players": [p["name"] for p in b["players"][:SHOWN_PLAYERS]],
    }


def _trait_row(t: Row) -> Row:
    return {
        "name": t["name"],
        "pos": t["pos"],
        "pos_eligible": t.get("posEligible") or [],
        "owner": t["owner"],
        "avg": t["avg"],
        "ceiling": t["ceiling"],
        "floor": t["floor"],
        "coef_var": t["coefVar"],
        "trend_pct": t["trendPct"],
        "tags": t["tags"],
    }


def trait_groups(traits: Sequence[Row], size: int = GROUP_SIZE) -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = {}
    for key, (tag, metric, descending) in TRAIT_GROUPS.items():
        rows = sorted((t for t in traits if tag in t["tags"]), key=lambda t: -t[metric] if descending else t[metric])
        out[key] = [_trait_row(t) for t in rows[:size]]
    return out


def traits_view(result: Row) -> Row:
    if not result["ready"]:
        return {"ready": False, "weeks_loaded": result["weeksLoaded"], "weeks_needed": result["weeksNeeded"]}
    return {
        "ready": True,
        "weeks_loaded": result["weeksLoaded"],
        "groups": trait_groups(result["traits"]),
        "table": [_trait_row(t) for t in result["traits"][:TABLE_SIZE]],
        "table_size": TABLE_SIZE,
    }


def board(season: Season) -> Row:
    return {
        "weeks_loaded": len(season.state["meta"]["weeks_loaded"]),
        "engines": engines(season),
        "traits": traits_view(season.traits),
    }
