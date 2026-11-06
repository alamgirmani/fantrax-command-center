"""Edge Lab tab (it replaced the SWOT page on 2026-11-03; the module and tab id keep the old name).

Every card is a measured test that recomputes from state on each build. The numbers come from two boards,
`edge_lab` (the quick tests, schedule luck, headline tiles) and `edge_form` (the slow out-of-sample form tests),
both in kbp.analytics.edge_lab; the markup is templates/swot_behavior.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics import edge_lab
from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    return ENV.get_template("swot_behavior.html.j2").render(
        edge=boards["edge_lab"],
        form=boards["edge_form"],
        negative_result_note=edge_lab.NEGATIVE_RESULT_NOTE,
        user=season.league.user_team,
    )
