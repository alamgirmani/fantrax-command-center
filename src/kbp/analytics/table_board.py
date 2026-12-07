"""The League Tables board: the ghost-opponent tables so far (luck_tables), where they finish (season_projection) and
how that projection has done on the weeks already played (table_backtest); and the same tables for past seasons."""

from collections.abc import Mapping, Sequence

from kbp.analytics import luck_tables, season_projection, table_backtest
from kbp.records import GwLabel, Matchup, Row


def board(matchups_by_gw: Mapping[GwLabel, Sequence[Matchup]]) -> Row | None:
    """Everything the League Tables tab shows. None until a week of matchups is loaded; the projection is None
    until the fixture cycle is known."""
    tables = luck_tables.board(matchups_by_gw)
    if tables is None:
        return None
    return {
        **tables,
        "projection": season_projection.project(matchups_by_gw),
        "backtest": table_backtest.board(matchups_by_gw),
    }


def past(seasons: Mapping[str, Mapping[GwLabel, Sequence[Matchup]]]) -> Row | None:
    """{"seasons": [...]}: the ghost-opponent tables after every gameweek of each past season, newest first, teams named as they were
    that season, with who finished top of each table. A finished season has nothing left to project, so only the
    tables are kept. None when no past season is saved."""
    out = []
    for season in sorted(seasons, reverse=True):
        tables = luck_tables.board(seasons[season])
        if tables is not None:
            final = tables["by_week"][-1]["rows"]
            top = {t: next(r["manager"] for r in final if r[t]["rank"] == 1) for t in (*luck_tables.TABLES, "allplay")}
            out.append({"season": season, **tables, "winners": top})
    return {"seasons": out} if out else None
