"""Data boards: every number a page shows, computed once as plain JSON-serialisable data.

A board is a pure function of a Season. The build writes each to build/data/<name>.json and the tabs render
from those files, so tests check the numbers without parsing HTML and no page recomputes another's analysis."""

from collections.abc import Callable
from dataclasses import dataclass

from kbp.analytics import efficiency, movement_board, wire_board
from kbp.analytics.season import Season


@dataclass(frozen=True)
class Board:
    name: str
    module: str  # kbp module whose import closure is an input of this board
    compute: Callable[[Season], dict | None]
    data: tuple = ()  # extra data globs (relative to the data root) this board reads


BOARDS = {
    b.name: b
    for b in [
        Board("efficiency", "kbp.analytics.efficiency", lambda s: efficiency.efficiency_board(s.state, s.players)),
        Board(
            "wire_board", "kbp.analytics.wire_board", lambda s: wire_board.board(s.state), ("data/raw/2026-27/api/*",)
        ),
        Board("player_movement", "kbp.analytics.movement_board", movement_board.board),
    ]
}
