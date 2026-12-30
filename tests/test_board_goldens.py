"""Every registered board pinned to a checked-in file. Most are computed on the frozen GW9 inputs; those the inputs
cannot fill (they need finished gameweeks' locked squads or past seasons' scores) are computed on the small made-up
leagues their own tests use. A new board fails here until it has a golden file, and one that comes out empty until it
has inputs."""

import json
import math

import pytest

from kbp.analytics import all_time, auction_sim, draft_positions, matchup_backtest, scorecard, table_backtest, ties
from kbp.boards import BOARDS, to_json
from kbp.ingest import loaders
from tests import (
    test_all_time,
    test_auction_sim,
    test_draft_positions,
    test_scorecard,
    test_season_projection,
    test_ties,
)
from tests.conftest import GOLDEN, near, thin

# pinned whole, by the tests of the board itself
PINNED_APART = {
    "behaviour",
    "edge_form",
    "edge_lab",
    "efficiency",
    "luck_tables",
    "manager_report",
    "next_opponent",
    "player_science",
    "wire_board",
}


def _matchup_backtest(state, lg):
    locked = loaders.load_wire_snapshot()  # the frozen inputs' own lock stands in for each week's
    return matchup_backtest.board(state, lg, {7: locked, 9: locked})


def _auction_sim(state, lg):
    given = test_auction_sim
    priced = given._priced()
    return auction_sim.board(priced, priced.before, given.CLUBBED, given.CLAIMS, given.AVERAGES, "2027-28", 1000)


def _draft_positions(_state, _lg):
    given = test_draft_positions
    return draft_positions.board([given.FIRST], given.PAID, given._weeks(6), 3, "2026-27")


def _logged(state):
    """The newest gameweek of the frozen inputs as if it had been saved before it was played."""
    week = f"GW{state['meta']['elapsed_gw']}"
    games = [{"a": m["home"], "b": m["away"], "players": 0.6, "history": 0.5} for m in state["matchups"][week]]
    finals = [test_scorecard._side(m[s], 90.0) for m in state["matchups"][week] for s in ("home", "away")]
    return test_scorecard._week(week, games=games, finals=finals)


BUILT = {
    "scorecard": lambda state, _lg: scorecard.board(
        state, [{**test_scorecard._old("GW8"), "games": []}, _logged(state)]
    ),
    "draft_positions": _draft_positions,
    "ties": lambda _state, _lg: {
        "known": test_ties.KNOWN._asdict(),
        "record": ties.record(ties._tested(test_ties._made())),
    },
    "table_history": lambda _state, _lg: table_backtest.history({"2025-26": test_season_projection._league(12)}),
    "matchup_backtest": _matchup_backtest,
    "auction_sim": _auction_sim,
    "all_time": lambda state, lg: all_time.board(
        "2026-27", test_all_time.NOW, test_all_time.PAST, test_all_time.RENAMES
    ),
}


DRAWN = (
    "low",
    "high",
    "likely_low",
    "likely_high",
    "top",
    "worse",
)  # each player's numbers that come from the seasons played out at random

HELD = (
    "inside",
    "half",
    "top_inside",
    "top_half",
)  # how often its ranges held; the last two rest on too few players to pin


def _without_draws(board):
    """The player forecast without what it draws at random, and the average of each drawn number. The same seed draws
    other seasons on another kind of computer, so those are held to the simulation's own error instead."""
    players = board["players"]
    tested = {k: v for k, v in board["tested"].items() if k not in HELD}
    drawn = {k: math.fsum(p[k] for p in players) / len(players) for k in DRAWN}
    fixed = [{k: v for k, v in p.items() if k not in DRAWN} for p in players]
    return {**board, "players": fixed, "tested": tested}, {**drawn, **{k: board["tested"][k] for k in HELD[:2]}}


def test_the_seasons_drawn_at_random_match_their_golden(board_data, golden):
    drawn = _without_draws(board_data["player_forecast"])[1]

    def close(a, b):
        return a.keys() == b.keys() and all(math.isclose(v, b[k], rel_tol=0.02) for k, v in a.items())

    golden("board_player_forecast_drawn", drawn, same=close)


@pytest.mark.parametrize("name", sorted(set(BOARDS) - PINNED_APART))
def test_the_board_matches_its_golden(name, board_data, state, lg, golden):
    board = json.loads(to_json(BUILT[name](state, lg))) if name in BUILT else board_data[name]
    assert board, f"{name} is empty on the frozen inputs: give it inputs in BUILT"
    if name == "player_forecast":
        board = _without_draws(board)[0]
    golden(f"board_{name}", thin(board), same=near)


def test_the_boards_pinned_apart_have_their_files():
    assert set(BOARDS) >= PINNED_APART
    assert [n for n in sorted(PINNED_APART) if not (GOLDEN / f"{n}_gw9.json").exists()] == []
