"""Draft Room tab: the draft-day simulator, a page of its own in a frame (templates/simulator.html.j2 and simulator.js),
and how its colours, prices and careers are worked out (templates/draft_room.html.j2). Nothing here computes: the
boards' numbers are copied in."""

from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics import auction_grades, auction_ladder, auction_report
from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV
from kbp.render.shared_css import extract_shared_css

PICKS = (10, 60, 120)  # the later picks the guide gives prices for


def _told(seasons: list[Mapping[str, Any]]) -> str:
    """A player's seasons in a few words: points a week with the weeks he missed filled, and the price when he was bought."""
    return ", ".join(
        f"{s['season']} {s['filled']:.1f}" + (f" for ${s['bid']:.0f}" if s["bid"] is not None else "") for s in seasons
    )


def coach_for(prices: Mapping[str, Any], sim: Mapping[str, Any] | None) -> dict[str, Any]:
    """What the coach works from: every player's prices, ladder, grade and warnings, and what moves each rival."""
    told, grades = prices["coach"], prices["grades"]
    graded = {
        pid: {
            **p,
            **{k: g[k] for k in ("grade", "avoid", "check", "bands", "career")},
            "seasons": _told(g["seasons"]),
            "paid": [s["bid"] for s in g["seasons"] if s["bid"] is not None],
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
        "picks": PICKS,
        "proven": list(auction_grades.PROVEN),
        "rivals": sim["rivals"] if sim else None,
    }


def pool(projected: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Everybody who can be named: every player on the league's list, with a record or without."""
    return [{"id": pid, "player": p["name"], "team": p["team"], "pos": p["pos"]} for pid, p in projected.items()]


def simulator(
    coach: Mapping[str, Any],
    players: Sequence[Mapping[str, Any]],
    managers: Sequence[str],
    user: str,
    reports: Mapping[str, Any] | None = None,
) -> str:
    """The simulator's page, the user's column first in the room, with the `reports` on past auctions by season."""
    return ENV.get_template("simulator.html.j2").render(
        css=extract_shared_css(),
        coach=coach,
        pool=players,
        managers=[user, *(m for m in managers if m != user)],
        user=user,
        reports=reports or {},
        lines=auction_report.LINES,
    )


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    projection, prices = boards.get("projection"), boards.get("auction_prices")
    page = None
    if projection and prices and prices["grades"]:
        coach = {**coach_for(prices, boards.get("auction_sim")), "kept": boards.get("auction_kept")}
        page = simulator(
            coach,
            pool(projection["players"]),
            season.league.managers,
            season.league.user_team,
            boards.get("auction_reports"),
        )
    return ENV.get_template("draft_room.html.j2").render(
        p=projection, ap=prices, levels=auction_ladder.LEVELS, rules=auction_ladder.rules(), simulator=page
    )
