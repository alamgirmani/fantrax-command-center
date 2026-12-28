"""Draft Room tab: the draft-day simulator, a page of its own in a frame (templates/simulator.html.j2 and simulator.js),
and how its colours and prices are worked out (templates/draft_room.html.j2). Nothing here computes: the
boards' numbers are copied in."""

from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics import auction_grades, auction_ladder, auction_report, auction_type
from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV
from kbp.render.shared_css import extract_shared_css

LOW_CASH = 0.5  # a manager is low on cash with less than this of the money the room has for each open place
LATE = 120  # the pick the guide gives prices for beside the turns of the auction (auction_stages)
GRADES = {  # the colour of each grade and what it says
    "steady": ("right", f"{auction_grades.STEADY:.0f} points a week or more in every full season"),
    "fair": ("doubt", f"{auction_grades.FAIR} points a week or more on average"),
    "below": ("warning", f"under {auction_grades.FAIR} points a week on average"),
    "unproven": ("note", f"fewer than {auction_grades.SEASONS} full seasons in the league"),
}


def _told(mine: Sequence[Mapping[str, Any]], seasons: Sequence[str]) -> list[tuple[str, float | None]]:
    """A player's `seasons`, the latest first, back to his first: points a week with the weeks he missed filled, None
    for a season he was not in the league."""
    gave = {s["season"]: s["filled"] for s in mine}
    return [(s, gave.get(s)) for s in seasons if gave and s >= min(gave)]


def _steady(forecast: Mapping[str, Any] | None) -> set[str]:
    return {r["pid"] for r in forecast["players"] if "steady" in r["labels"]} if forecast else set()


def coach_for(
    prices: Mapping[str, Any], sim: Mapping[str, Any] | None, forecast: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """What the coach works from: every player's prices, ladder, grade and warnings, what moves each rival, and who is
    called steady on the Players tab (`forecast`)."""
    steady = _steady(forecast)
    told, grades = prices["coach"], prices["grades"]
    seasons = sorted({s["season"] for g in grades["players"].values() for s in g["seasons"]}, reverse=True)
    graded = {
        pid: {
            **p,
            **{k: g[k] for k in ("grade", "avoid", "weak", "check", "out", "bands", "career")},
            "steady": pid in steady,
            "seasons": _told(g["seasons"], seasons),
        }
        for pid, p in told["players"].items()
        if (g := grades["players"].get(pid))
    }
    return {
        **told,
        "season": prices["season"],
        "players": graded,
        "levels": auction_ladder.LEVELS,
        "order": list(auction_ladder.LEVELS),
        "late": LATE,
        "low_cash": LOW_CASH,
        "held": prices["held"],
        "types": auction_type.TYPES,
        "type_says": auction_type.says(),
        "grades": GRADES,
        "rivals": sim["rivals"] if sim else None,
    }


def pool(projected: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Everybody who can be named: every player on the league's list, with a record or without."""
    return [{"id": pid, "player": p["name"], "team": p["team"], "pos": p["pos"]} for pid, p in projected.items()]


def simulator(
    coach: Mapping[str, Any],
    players: Sequence[Mapping[str, Any]],
    managers: Sequence[str],
    reports: Mapping[str, Any] | None = None,
) -> str:
    """The simulator's page, with the `reports` on past auctions by season. On its own it is the first manager's; in the
    command center it follows whichever team is chosen there."""
    return ENV.get_template("simulator.html.j2").render(
        css=extract_shared_css(),
        coach=coach,
        pool=players,
        managers=list(managers),
        user=managers[0],
        reports=reports or {},
        lines=auction_report.LINES,
    )


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    projection, prices = boards.get("projection"), boards.get("auction_prices")
    page = None
    if projection and prices and prices["grades"]:
        coach = {
            **coach_for(prices, boards.get("auction_sim"), boards.get("player_forecast")),
            "kept": boards.get("auction_kept"),
            "drafted": boards.get("draft_positions"),
        }
        page = simulator(
            coach,
            pool(projection["players"]),
            season.league.managers,
            boards.get("auction_reports"),
        )
    return ENV.get_template("draft_room.html.j2").render(
        p=projection,
        ap=prices,
        levels=auction_ladder.LEVELS,
        types=auction_type.TYPES,
        rules=auction_ladder.rules(),
        simulator=page,
        drafted=boards.get("draft_positions"),
    )
