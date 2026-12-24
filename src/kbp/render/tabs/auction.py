"""Auction tab: the three drafts priced against the points they bought, each manager's loyalty (the `auction`
board, kbp.analytics.history_science), next season's projection (the `projection` board, kbp.analytics.projection)
and the draft-day simulator embedded as its own document, its player pool re-projected from the live board and a live
coach added (templates/auction_coach.html.j2), which follows the plan of kbp.analytics.auction_late. The markup is templates/auction.html.j2. Nothing here computes a projection: the board's numbers are copied in."""

import json
from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.paths import ROOT
from kbp.render.auction_charts import falls, ladder, value_map
from kbp.render.jinja_env import ENV

SIMULATOR = ROOT / "auction-legacy" / "reports" / "live_auction_app.html"
DATA_START = "const DATA = "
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
    html = html.replace(COACH_BEFORE, str(page.panel()) + COACH_BEFORE, 1)  # type: ignore[attr-defined]
    head, _, tail = html.rpartition("</body>")
    return f"{head}{page.script(coach)}</body>{tail}"  # type: ignore[attr-defined]


def _charts(prices: Mapping[str, Any] | None) -> dict[str, Any]:
    """The shapes of the price card's charts, for the parts of the board that are there."""
    if not prices:
        return {}
    curves = prices["curves"]
    drawn = {"falls": falls(curves), "map": value_map(curves)} if curves else {}
    return {**drawn, "ladder": ladder(prices["ladders"])}


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    projection = boards.get("projection")
    simulator = SIMULATOR.read_text(encoding="utf-8") if SIMULATOR.exists() else None
    if simulator is not None and projection:
        simulator = with_projection(simulator, projection["players"])
    prices = boards.get("auction_prices")
    if simulator is not None and prices:
        simulator = with_coach(simulator, prices["late"]["coach"])
    return ENV.get_template("auction.html.j2").render(
        a=boards["auction"],
        p=projection,
        ap=prices,
        sim=boards.get("auction_sim"),
        **_charts(prices),
        simulator=simulator,
        user=season.league.user_team,
    )
