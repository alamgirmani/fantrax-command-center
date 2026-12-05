"""The player-science boards: what a slot, a position and a missed week are worth (for the Edge Lab), and how the
auction prices players against the points they score (for the Auction tab)."""

from kbp.analytics import history_science, science
from kbp.analytics.season import Season
from kbp.records import Row


def players(season: Season) -> Row:
    state, lg = season.state, season.league
    pw = science.player_weeks(state)
    roster = science.current_roster(state, lg.user_team)
    return {
        "through_gw": state["meta"]["elapsed_gw"],
        "slot_edge": science.slot_edge(state, pw, lg.managers, roster),
        "rotation": science.rotation(pw, roster),
        "positions": science.positions(pw),
        "rules": {
            "dual_apps": science.DUAL_APPS,
            "rotation_apps": science.ROTATION_APPS,
            "regular": science.REGULAR_APPS,
        },
    }


def auction(season: Season) -> Row | None:
    return history_science.auction(season.state, season.league.managers)
