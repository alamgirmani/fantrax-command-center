"""One loaded season: the validated state and the player indexes derived from it, computed once and shared.

Boards and tabs ask the same Season for the same inputs, so two pages can never derive "the players" or
"the timeline" differently (the drift the house rules warn about)."""

import os
from functools import cached_property

from kbp.domain import players as dplayers
from kbp.ingest import state_io
from kbp.paths import STATE_PATH


class Season:
    def __init__(self, state_path=STATE_PATH):
        self.state_path = state_path

    @cached_property
    def state(self):
        if os.path.exists(self.state_path):
            return state_io.load_state(json_path=self.state_path)
        return state_io.build_empty_state()

    @cached_property
    def players_orig(self):
        """Players as drafted (ownership before any waiver or trade)."""
        return state_io.build_players_index()

    @cached_property
    def players(self):
        """Players as of now: ownership updated for claims and trades, positions from live stats."""
        pl = state_io.build_players_index()
        dplayers.apply_ownership_updates(pl, self.state["claim_pairs"], self.state.get("trade_events"))
        dplayers.refresh_positions_from_live_stats(pl, self.state.get("player_weeks"))
        return pl

    @cached_property
    def latest_week(self):
        weeks = self.state["player_weeks"]
        return weeks[-1] if weeks else None
