"""League Tables tab: the ghost-opponent tables after every gameweek, each manager's place over time, and the
simulation that compares the mean and median ghosts. All numbers come from the `luck_tables` board in
kbp.analytics.luck_tables; the markup is templates/league_tables.html.j2. Nothing here computes: what is said to each
manager of their own place is picked from the boards."""

from collections.abc import Mapping
from typing import Any

from kbp.analytics import table_backtest
from kbp.analytics.season import Season
from kbp.render.jinja_env import ENV


def _standings(lt: Mapping[str, Any], at: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    """{manager: their `place` in the real table, their place `by_scores` (all-play, which no fixture list touches), the
    league points `luck` gave or took this season, and whether nobody had `most` of it}. No luck without the board of
    all seasons."""
    ledger = {r["manager"]: r["by_season"].get(at["current"]) for r in at["ledger"]} if at else {}
    known = [v for v in ledger.values() if v is not None]
    return {
        r["manager"]: {
            "place": r["h2h"]["rank"],
            "by_scores": r["allplay"]["rank"],
            "luck": luck,
            "most": luck is not None and luck in (min(known), max(known)),
        }
        for r in lt["by_week"][-1]["rows"]
        for luck in [ledger.get(r["manager"])]
    }


def _past_misses(lt: Mapping[str, Any], history: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """[{season, miss}]: by how much the projection missed the final points of finished seasons from this gameweek."""
    now = lt["by_week"][-1]["gw"]
    seasons = history["seasons"] if history else []
    return [{"season": s["season"], "miss": s["missed"][now]} for s in seasons if now in s["missed"]]


def build_page(_season: Season, boards: Mapping[str, Any]) -> str:
    lt = boards["luck_tables"]
    return ENV.get_template("league_tables.html.j2").render(
        lt={**lt, "backtest_first": table_backtest.FIRST_ORIGIN} if lt else lt,
        sk=boards.get("skill_history"),
        at=boards.get("all_time"),
        table_history=boards.get("table_history"),
        past_misses=_past_misses(lt, boards.get("table_history")) if lt else [],
        standings=_standings(lt, boards.get("all_time")) if lt else {},
    )
