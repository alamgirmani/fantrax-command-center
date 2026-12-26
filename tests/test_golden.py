"""Frozen GW9 inputs -> outputs compared with checked-in JSON. Any change to a number shows up as a diff."""

from pathlib import Path

from kbp import build
from kbp.analytics import efficiency, waivers
from kbp.boards import BOARDS
from kbp.domain import standings
from kbp.ingest import loaders
from tests.conftest import GOLDEN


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


def test_schedule_luck_is_pinned_and_counts_only_the_others(state, lg, golden):
    luck = standings.real_schedule_luck(state["matchups"], state["standings_weeks"], lg.managers)
    golden("schedule_luck_gw9", luck)

    # by hand: of three others b beat one, tied one and lost to one, which is half a win; she really won
    def game(away, away_pts, away_did, home, home_pts, home_did):
        sides = {"away": away, "awayFPts": away_pts, "awayResult": away_did}
        return {**sides, "home": home, "homeFPts": home_pts, "homeResult": home_did}

    week = {"GW1": [game("a", 90.0, "W", "c", 70.0, "L"), game("b", 80.0, "W", "d", 80.0, "L")]}
    told = {r["manager"]: r for r in standings.real_schedule_luck(week, [], ["a", "b", "c", "d"])}
    assert [told[m]["expWins"] for m in "abcd"] == [1.0, 0.5, 0.0, 0.5]
    assert [told[m]["luckWins"] for m in "abcd"] == [0.0, 0.5, 0.0, -0.5]


def test_every_approved_file_is_compared_with_something():
    """A file nothing reads looks like a check and is none."""
    tests = "".join(p.read_text(encoding="utf-8") for p in Path(__file__).parent.glob("test_*.py"))
    names = {f.stem for f in GOLDEN.iterdir()}
    apart = {f"board_{name}" for name in BOARDS} | {f"page_{module}" for module, *_ in build.TABS}
    assert (
        sorted(n for n in names - apart if f'"{n}"' not in tests and f'"{n.removeprefix("page_")}"' not in tests) == []
    )
