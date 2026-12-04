"""One loaded season: the validated state and the player indexes derived from it, computed once and shared.

Boards and tabs ask the same Season for the same inputs, so two pages can never derive "the players" or
"the timeline" differently (the drift the house rules warn about)."""

from functools import cached_property
from pathlib import Path

import pandas as pd

from kbp import league as league_config
from kbp.analytics import edge_edits, form_model, timeline, waivers
from kbp.analytics import players as aplayers
from kbp.domain import players as dplayers
from kbp.ingest import forecast_log, loaders, state_io
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.league import League
from kbp.paths import STATE_PATH
from kbp.records import DraftPick, Manager, PlayerIndex, PlayerWeek, Row, SeasonState, Timeline


class Season:
    def __init__(self, state_path: str | Path = STATE_PATH, league: League | None = None) -> None:
        self.state_path = state_path
        self.league: League = league or league_config.LEAGUE

    @cached_property
    def state(self) -> SeasonState:
        return state_io.load_state_or_empty(self.state_path)

    @cached_property
    def forecast_log(self) -> list[Row]:
        """Every gameweek's logged forecasts (kbp.ingest.forecast_log), oldest first."""
        return forecast_log.load()

    @cached_property
    def lineup_swaps(self) -> list[edge_edits.Swap]:
        """Every lineup swap in the newest lineup-change log, with both players named; empty without a log."""
        names = PlayerNameIndex(dplayers.with_live_players(self.players_orig, self.state["player_weeks"]))
        return edge_edits.pair_swaps(loaders.load_lineup_log(), names.find)

    @cached_property
    def players_orig(self) -> PlayerIndex:
        """Players as drafted (ownership before any waiver or trade)."""
        return state_io.build_players_index()

    @cached_property
    def players(self) -> PlayerIndex:
        """Players as of now: ownership updated for claims and trades, positions from live stats."""
        return dplayers.current_index(self.players_orig, self.state)

    @cached_property
    def expectations(self) -> tuple[pd.DataFrame, dict[str, dict[str, float]], int]:
        """Next-gameweek expected points for every player (the tuned form model), computed once per Season so the
        cache lives exactly as long as the data it was computed from."""
        return form_model.current_expectations(self.state)

    @cached_property
    def latest_week(self) -> PlayerWeek | None:
        weeks = self.state["player_weeks"]
        return weeks[-1] if weeks else None

    # ---- derivations several pages share: one computation, so two pages cannot disagree ----

    @cached_property
    def draft_picks(self) -> list[DraftPick]:
        """Fantrax's record of the auction (who drafted whom, at what bid), including players cut before GW1."""
        return loaders.load_draft_picks(self.league.team_ids)

    @cached_property
    def auction_spend(self) -> dict[Manager, float]:
        """What each manager bid at the live auction (a draft-day fact; the money is gone even if the player is cut)."""
        return loaders.load_auction_spend()

    @cached_property
    def timeline(self) -> Timeline:
        """Every player's ownership history this season, stint by stint, with points per stint."""
        return timeline.build_asset_timeline(self.state, self.players_orig, self.players, self.draft_picks)

    @cached_property
    def drop_summary(self) -> dict[Manager, Row]:
        return timeline.drop_pattern_summary(self.timeline, self.league.departed)

    @cached_property
    def reactive_pickups(self) -> list[Row]:
        return timeline.reactive_pickup_watch(self.timeline, self.state["player_weeks"])

    @cached_property
    def traits(self) -> Row:
        return aplayers.player_traits(self.state["player_weeks"], self.players)

    @cached_property
    def replacement_fpg(self) -> dict[str, float]:
        """Best free agent's FPts per game at each position right now: the bar a cold hold is judged against."""
        return waivers.replacement_fpg_by_position(
            loaders.load_free_agents(), self.latest_week, self.players, self.league
        )

    @cached_property
    def holding_watch(self) -> Row:
        return timeline.holding_too_long_watch(
            self.timeline, self.traits, self.state["player_weeks"], self.replacement_fpg
        )
