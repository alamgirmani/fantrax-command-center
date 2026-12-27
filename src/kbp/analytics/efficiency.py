"""What each manager's money has gone on: what the auction cost and has given, and the waiver money that is left."""

from collections.abc import Mapping

from kbp.analytics import waivers
from kbp.domain.rules import owner_points
from kbp.league import League
from kbp.records import Manager, PlayerIndex, Row, SeasonState


def _from_the_auction(m: Manager, players: PlayerIndex, state: SeasonState) -> float:
    """The points of the players a manager still holds from the auction."""
    weeks = state["player_weeks"]
    return sum(
        owner_points(pid, p, weeks[-1], weeks)
        for pid, p in players.items()
        if p.get("owned") and p.get("bid") and p.get("owner") == m and (p.get("acquisition") or "auction") == "auction"
    )


def efficiency_board(
    state: SeasonState, players: PlayerIndex, lg: League, auction_spend: Mapping[Manager, float]
) -> Row | None:
    """{teams: [{manager, auction_spend, auction_pts, waiver_remaining}]}, or None before any gameweek."""
    if not state["player_weeks"]:
        return None
    left = {
        r["manager"]: r["budgetRemaining"]
        for r in waivers.waiver_budget_remaining(
            state["claim_pairs"], lg, auction_spend, trade_events=state.get("trade_events")
        )
    }
    return {
        "teams": [
            {
                "manager": m,
                "auction_spend": auction_spend.get(m, 0.0),
                "auction_pts": _from_the_auction(m, players, state),
                "waiver_remaining": left[m],
            }
            for m in lg.managers
        ]
    }
