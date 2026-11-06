"""Wire & Spend tab: who to add this week, and what the money has bought.

Three boards (`wire_board`, `efficiency`, `market_efficiency`) rendered by templates/fairvalue_efficiency.html.j2
and the card templates it includes. The module and tab id keep the name of the draft-day fair-value page this
tab replaced. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    return ENV.get_template("fairvalue_efficiency.html.j2").render(boards=boards, user=season.league.user_team)
