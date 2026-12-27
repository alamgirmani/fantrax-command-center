"""Players tab: where every player's season is heading, what he lives off, who to add this week, and what the money
has bought.

Four boards (`player_forecast`, `wire_board`, `player_form`, `efficiency`) rendered by
templates/fairvalue_efficiency.html.j2 and the card templates it includes. The module and tab id keep the name of the
draft-day fair-value page this tab replaced. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    lg = season.league
    return ENV.get_template("fairvalue_efficiency.html.j2").render(
        boards=boards, user=lg.user_team, other_scoring=lg.other_scoring
    )
