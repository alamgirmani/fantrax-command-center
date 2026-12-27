"""Auction tab: next season's prices, what the money bought in past drafts (the `auction_prices` board) and the next
auction simulated (`auction_sim`), where the points are against where the money goes (`auction_split`), and what past
prices went by (`auction_why`). The markup is templates/auction.html.j2; kbp.render.auction_charts lays out the charts.
Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics import auction_phase
from kbp.analytics.season import Season
from kbp.render.auction_charts import falls, ladder, value_map
from kbp.render.jinja_env import ENV


def _charts(prices: Mapping[str, Any] | None) -> dict[str, Any]:
    """The shapes of the price card's charts, for the parts of the board that are there."""
    if not prices:
        return {}
    curves = prices["curves"]
    drawn = {"falls": falls(curves), "map": value_map(curves)} if curves else {}
    return {**drawn, "ladder": ladder(prices["ladders"])}


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    prices = boards.get("auction_prices")
    return ENV.get_template("auction.html.j2").render(
        ap=prices,
        sim=boards.get("auction_sim"),
        split=boards.get("auction_split"),
        why=boards.get("auction_why"),
        phases=auction_phase.PHASES,
        phase_says=auction_phase.says(),
        **_charts(prices),
        user=season.league.user_team,
    )
