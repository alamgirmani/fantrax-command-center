"""Next Opponent tab: the scouting report on whoever the user's team plays next, from the `next_opponent` board.

The existing boards already describe every manager's habits (budget left, failed bids, the chase index and the
bid-market overpay in `behaviour`, the auction/waiver ledger in `efficiency`); this page picks out the opponent's
and the user's rows from them by name so nothing is computed twice. The markup is
templates/next_opponent.html.j2."""

from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics import matchup_backtest
from kbp.analytics.season import Season
from kbp.records import Manager, Row
from kbp.render.jinja_env import ENV


def _row(rows: Sequence[Row] | None, manager: Manager, key: str = "manager") -> Row | None:
    return next((r for r in rows or [] if r.get(key) == manager), None)


def _scout(boards: Mapping[str, Any], manager: Manager) -> Row:
    """What the league-wide boards say about one manager: budget, failed bids, chase index, bid overpay, ledger."""
    b = boards["behaviour"]
    return {
        "budget": _row(b["budget"], manager),
        "ledger": _row(boards["efficiency"]["teams"], manager),
        "misses": _row(b["bid_loss"], manager),
        "chase": _row(b["hot_hand"]["managers"], manager),
        "market": _row(b["market"]["managers"], manager),
    }


def _all_time(board: Row | None, report: Row | None) -> Row | None:
    """The user's head-to-head record against this opponent over every season saved, or None."""
    if not board or not report:
        return None
    me, opp = report["me"]["manager"], report["opponent"]["manager"]
    rec = board["h2h"].get(me, {}).get(opp)
    return {**rec, "seasons": board["seasons"]} if rec and rec["games"] else None


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    report = boards["next_opponent"]
    scout = {side: _scout(boards, report[side]["manager"]) for side in ("me", "opponent")} if report is not None else {}
    return ENV.get_template("next_opponent.html.j2").render(
        r=report,
        lock=boards.get("before_lock"),
        scout=scout,
        record=boards.get("forecast_record"),
        backtest=boards.get("matchup_backtest"),
        alltime=_all_time(boards.get("all_time"), report),
        backtest_first=matchup_backtest.FIRST_FORECAST,
        user=season.league.user_team,
    )
