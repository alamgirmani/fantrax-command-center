"""Next Opponent tab: the scouting report on whoever the user's team plays next, from the `next_opponent` board.

The existing boards already describe every manager's habits (the pre-season archetype and its pace verdict in
`bias_map`, budget left in `player_movement`, the auction/waiver ledger in `efficiency`); this page picks out the
opponent's and the user's rows from them by name so nothing is computed twice. The markup is
templates/next_opponent.html.j2."""

from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics.season import Season
from kbp.records import Manager, Row
from kbp.render.jinja_env import ENV


def _row(rows: Sequence[Row] | None, manager: Manager, key: str = "manager") -> Row | None:
    return next((r for r in rows or [] if r.get(key) == manager), None)


def _scout(boards: Mapping[str, Any], manager: Manager) -> Row:
    """What the league-wide boards say about one manager: archetype and pace verdict, budget, auction/waiver ledger."""
    return {
        "scorecard": _row(boards["bias_map"]["scorecard"], manager),
        "budget": _row(boards["player_movement"]["budget"], manager),
        "ledger": _row(boards["efficiency"]["teams"], manager),
        "misses": _row(boards["bias_map"]["bid_loss"], manager),
    }


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    report = boards["next_opponent"]
    scout = {side: _scout(boards, report[side]["manager"]) for side in ("me", "opponent")} if report is not None else {}
    return ENV.get_template("next_opponent.html.j2").render(
        r=report, scout=scout, record=boards.get("forecast_record"), user=season.league.user_team
    )
