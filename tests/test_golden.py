"""Frozen GW9 inputs -> outputs compared with checked-in JSON. Any change to a number shows up as a diff."""

from pathlib import Path

from kbp import build
from kbp.analytics import efficiency, waivers
from kbp.boards import BOARDS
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


def test_every_approved_file_is_compared_with_something():
    """A file nothing reads looks like a check and is none."""
    tests = "".join(p.read_text(encoding="utf-8") for p in Path(__file__).parent.glob("test_*.py"))
    names = {f.stem for f in GOLDEN.iterdir()}
    apart = {f"board_{name}" for name in BOARDS} | {f"page_{module}" for module, *_ in build.TABS}
    assert (
        sorted(n for n in names - apart if f'"{n}"' not in tests and f'"{n.removeprefix("page_")}"' not in tests) == []
    )
