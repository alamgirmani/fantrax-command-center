"""Draft Room tab: the draft-day simulator, and the player guide (the `auction_prices` board's grades).
The simulator is its own document: its player pool is re-projected from the live board, and a
coach (templates/auction_coach.html.j2) replaces its pricing with the auction boards' findings. The markup is
templates/draft_room.html.j2. Nothing here computes: the boards' numbers are copied in."""

import json
from collections.abc import Mapping
from typing import Any

from kbp.analytics import auction_grades, auction_ladder
from kbp.analytics.season import Season
from kbp.paths import ROOT
from kbp.render.jinja_env import ENV

SIMULATOR = ROOT / "auction-legacy" / "reports" / "live_auction_app.html"
DATA_START = "const DATA = "
PICKS = (10, 60, 120)  # the later picks the guide gives prices for
COACH_BEFORE = '<div class="grid2" id="sec-strategy">'
ANCHOR_RATIO = (0.6, 1.8)  # the simulator's own clamp on projected-to-past points when it scales a past price


def _anchor(history: list[Mapping[str, Any]], points: float) -> float | None:
    """The simulator's reference price: the player's latest auction price, scaled by how his projection compares with
    the points that price bought (70/30 over his last two priced seasons). Mirrors its CSV import."""
    priced = [h for h in history if h.get("fpts") and h["fpts"] > 10]
    if not priced:
        return None
    recent = priced[-1]
    base = 0.7 * recent["fpts"] + 0.3 * priced[-2]["fpts"] if len(priced) > 1 else recent["fpts"]
    ratio = min(max(points / base if base > 0 else 1.0, ANCHOR_RATIO[0]), ANCHOR_RATIO[1])
    return round(recent["bid"] * ratio, 1)


def _new_player(pid: str, p: Mapping[str, Any]) -> dict[str, Any]:
    """A player the pre-season pool did not have (a signing, a promoted club's player), in the simulator's shape."""
    return {
        "id": pid,
        "player": p["name"],
        "team": p["team"],
        "pos": p["pos"],
        "v2_points": None,
        "is_drafted_2627": False,
        "drafted_by_2627": None,
        "drafted_bid_2627": None,
        "history": [],
        "traits": [],
        "n_managers_targeted_history": 0,
    }


def reproject(players: list[dict[str, Any]], projected: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The simulator's player pool with every projection replaced by the live one: players no longer in the league
    leave, players new to it join, and each reference price follows the new projection. A player projected at zero
    (no games in any season the projection reads) is left out: there is nothing to bid on."""
    known = {p["id"]: p for p in players}
    out = []
    for pid, proj in projected.items():
        if proj["points"] <= 0:
            continue
        p = dict(known.get(pid) or _new_player(pid, proj))
        p["team"], p["proj_points"] = proj["team"], proj["points"]
        p["anchor_price"] = _anchor(p.get("history") or [], proj["points"])
        out.append(p)
    return sorted(out, key=lambda p: -p["proj_points"])


def with_projection(html: str, projected: Mapping[str, Mapping[str, Any]]) -> str:
    """The simulator page with its embedded pool re-projected. The page is left as it is if it has no pool."""
    start = html.find(DATA_START)
    if start < 0:
        return html
    start += len(DATA_START)
    data, end = json.JSONDecoder().raw_decode(html, start)
    data["players"] = reproject(data.get("players") or [], projected)
    text = json.dumps(data).replace("</", "<\\/")  # nothing in the data may close the page's script element
    return html[:start] + text + html[end:]


def with_coach(html: str, coach: Mapping[str, Any]) -> str:
    """The simulator page with the live coach above its strategy panels. Left as it is without the places for it."""
    if COACH_BEFORE not in html or "</body>" not in html:
        return html
    page = ENV.get_template("auction_coach.html.j2").module
    html = html.replace(COACH_BEFORE, str(page.panel(coach["levels"])) + COACH_BEFORE, 1)  # type: ignore[attr-defined]
    head, _, tail = html.rpartition("</body>")
    return f"{head}{page.script(coach)}</body>{tail}"  # type: ignore[attr-defined]


def _told(seasons: list[Mapping[str, Any]]) -> str:
    """A player's seasons in a few words: points a week with the weeks he missed filled, and the price when he was bought."""
    return ", ".join(
        f"{s['season']} {s['filled']:.1f}" + (f" for ${s['bid']:.0f}" if s["bid"] is not None else "") for s in seasons
    )


def coach_for(prices: Mapping[str, Any], sim: Mapping[str, Any] | None) -> dict[str, Any]:
    """What the coach works from: every player's prices, ladder, grade and warnings, and what moves each rival."""
    told, grades = prices["coach"], prices["grades"]
    graded = {
        pid: {**p, **{k: g[k] for k in ("grade", "avoid", "check", "bands", "career")}, "seasons": _told(g["seasons"])}
        for pid, p in told["players"].items()
        if (g := grades["players"].get(pid))
    }
    return {
        **told,
        "players": graded,
        "levels": auction_ladder.LEVELS,
        "order": list(auction_ladder.LEVELS),
        "picks": PICKS,
        "proven": list(auction_grades.PROVEN),
        "rivals": sim["rivals"] if sim else None,
    }


def replay_for(replay: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The last real auction for the simulator to play again: its own coach, players and sales, or None without one."""
    if not replay or not replay["grades"]["players"]:
        return None
    return {**{k: replay[k] for k in ("season", "weeks", "pool", "sales", "came")}, "coach": coach_for(replay, replay)}


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    projection, prices = boards.get("projection"), boards.get("auction_prices")
    simulator = SIMULATOR.read_text(encoding="utf-8") if SIMULATOR.exists() else None
    if simulator is not None and projection:
        simulator = with_projection(simulator, projection["players"])
    if simulator is not None and prices and prices["grades"]:
        simulator = with_coach(
            simulator,
            {**coach_for(prices, boards.get("auction_sim")), "replay": replay_for(boards.get("auction_replay"))},
        )
    return ENV.get_template("draft_room.html.j2").render(
        p=projection,
        ap=prices,
        levels=auction_ladder.LEVELS,
        rules=auction_ladder.rules(),
        simulator=simulator,
        user=season.league.user_team,
    )
