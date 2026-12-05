"""Manager Behaviour tab: how each manager uses the wire, measured (the `behaviour` board,
kbp.analytics.behaviour_board); the markup is templates/behaviour.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    return ENV.get_template("behaviour.html.j2").render(b=boards["behaviour"], user=season.league.user_team)
