"""Player Intelligence tab: where each manager's points come from, and who plays every week.

The numbers come from the `player_intelligence` board (kbp.analytics.intelligence_board); the markup is
templates/player_intelligence.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    return ENV.get_template("player_intelligence.html.j2").render(
        board=boards["player_intelligence"], user=season.league.user_team
    )
