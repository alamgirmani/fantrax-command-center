"""The League Tables board: the ghost-opponent tables so far (luck_tables) and where they finish (season_projection)."""

from collections.abc import Mapping, Sequence

from kbp.analytics import luck_tables, season_projection
from kbp.records import GwLabel, Matchup, Row


def board(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """Everything the League Tables tab shows. None until a week of matchups is loaded; the projection is None
    until the fixture cycle is known."""
    tables = luck_tables.board(matchups_by_gw)
    if tables is None:
        return None
    return {**tables, "projection": season_projection.project(matchups_by_gw)}
