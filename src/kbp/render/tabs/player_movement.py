"""Player Movement tab: auction to now, who held, who cut, who was right.

The numbers come from the `player_movement` board (kbp.analytics.movement_board, written to
build/data/player_movement.json); the markup is templates/player_movement.html.j2. Nothing here computes.

Stint boundaries are exclusive, matching how Fantrax processes claims (Friday clear, before that gameweek's
games): a drop "for GWx" took effect before GWx, so the outgoing manager is not credited with GWx and the
free-agent window between two stints is tracked separately as gap points.
"""

from collections.abc import Mapping
from typing import Any

from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    return ENV.get_template("player_movement.html.j2").render(
        board=boards["player_movement"], user=season.league.user_team
    )
