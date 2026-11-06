"""Bias Map tab: every manager's preseason archetype tested against what they actually do.

The decisions come from the `bias_map` board (kbp.analytics.bias_board); the markup and the wording of each
finding are in templates/bias_map.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    return ENV.get_template("bias_map.html.j2").render(board=boards["bias_map"], user=season.league.user_team)
