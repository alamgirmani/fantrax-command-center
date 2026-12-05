"""Auction tab: the three drafts priced against the points they bought, each manager's loyalty (the `auction`
board, kbp.analytics.history_science), and the draft-day simulator embedded as its own document. The markup is
templates/auction.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.paths import ROOT
from kbp.render.jinja_env import ENV

SIMULATOR = ROOT / "auction-legacy" / "reports" / "live_auction_app.html"


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    simulator = SIMULATOR.read_text(encoding="utf-8") if SIMULATOR.exists() else None
    return ENV.get_template("auction.html.j2").render(
        a=boards["auction"], simulator=simulator, user=season.league.user_team
    )
