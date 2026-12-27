"""The player-science board: what a slot, a position and a missed week are worth, for the Edge Lab."""

from kbp.analytics import science
from kbp.analytics.season import Season
from kbp.records import Row


def players(season: Season) -> Row:
    state, lg = season.state, season.league
    pw = science.player_weeks(state)
    rosters = {m: science.current_roster(state, m) for m in lg.managers}
    return {
        "through_gw": state["meta"]["elapsed_gw"],
        "slot_edge": science.slot_edge(state, pw, lg.managers, rosters),
        "rotation": science.rotation(pw, rosters),
        "positions": science.positions(pw),
        "rules": {
            "dual_apps": science.DUAL_APPS,
            "rotation_apps": science.ROTATION_APPS,
            "regular": science.REGULAR_APPS,
        },
    }
