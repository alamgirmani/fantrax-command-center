"""League Tables tab: the ghost-opponent tables after every gameweek, each manager's place over time, and the
simulation that compares the mean and median ghosts, with the same tables for past seasons. All numbers come from the `luck_tables` board in
kbp.analytics.luck_tables; the markup is templates/league_tables.html.j2. Nothing here computes."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics import table_backtest
from kbp.analytics.season import Season
from kbp.paths import RAW_SEASON
from kbp.render.jinja_env import ENV


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    lt = boards["luck_tables"]
    return ENV.get_template("league_tables.html.j2").render(
        lt={**lt, "backtest_first": table_backtest.FIRST_ORIGIN} if lt else lt,
        past=(boards.get("past_tables") or {}).get("seasons", []),
        this_season=RAW_SEASON.name,
        sk=boards.get("skill_history"),
        at=boards.get("all_time"),
        user=season.league.user_team,
    )
