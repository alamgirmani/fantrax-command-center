"""Frozen GW9 inputs -> outputs compared with checked-in JSON. Any change to a number shows up as a diff."""

from kbp.analytics import efficiency, waivers
from kbp.domain import standings
from kbp.ingest import loaders


def test_efficiency_board_gw9(state, players, lg, golden):
    golden("efficiency_gw9", efficiency.efficiency_board(state, players, lg, loaders.load_auction_spend(lg)))


def test_waiver_budget_remaining_gw9(state, lg, golden):
    golden(
        "waiver_budget_gw9",
        waivers.waiver_budget_remaining(
            state["claim_pairs"], lg, loaders.load_auction_spend(lg), trade_events=state.get("trade_events")
        ),
    )


def test_schedule_luck_gw9(state, lg, golden):
    golden("schedule_luck_gw9", standings.real_schedule_luck(state["matchups"], state["standings_weeks"], lg.managers))


def test_efficiency_dpp_is_not_rounded_to_whole_dollars(state, players, lg):
    board = efficiency.efficiency_board(state, players, lg, loaders.load_auction_spend(lg))
    assert any(0 < t["auction_dpp"] < 1 for t in board["teams"]), "sub-$1 $/pt exists and must survive to the page"


def test_wire_board_gw9(state, golden):
    from kbp.analytics import wire_board

    golden("wire_board_gw9", wire_board.board(state))
