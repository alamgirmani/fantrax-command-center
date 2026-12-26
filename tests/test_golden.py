"""Frozen GW9 inputs -> outputs compared with checked-in JSON. Any change to a number shows up as a diff."""

from kbp.analytics import efficiency, waivers
from kbp.ingest import loaders


def test_the_gw9_boards_match_their_goldens(state, players, lg, golden):
    # efficiency board gw9
    golden("efficiency_gw9", efficiency.efficiency_board(state, players, lg, loaders.load_auction_spend(lg)))

    # waiver budget remaining gw9
    golden(
        "waiver_budget_gw9",
        waivers.waiver_budget_remaining(
            state["claim_pairs"], lg, loaders.load_auction_spend(lg), trade_events=state.get("trade_events")
        ),
    )

    # wire board gw9
    from kbp.analytics import wire_board

    golden("wire_board_gw9", wire_board.board(state, lg))
