"""One loaded season: the validated state and the player indexes derived from it, computed once and shared.

Boards and tabs ask the same Season for the same inputs, so two pages can never derive "the players"
differently (the drift the house rules warn about)."""

from functools import cached_property
from pathlib import Path

from kbp import league as league_config
from kbp.analytics import edge_edits, form_model
from kbp.domain import players as dplayers
from kbp.ingest import forecast_log, loaders, state_io
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.ingest.fantrax_api import manager_of
from kbp.league import League
from kbp.paths import STATE_PATH
from kbp.records import Manager, PlayerIndex, PlayerWeek, Row, SeasonState


def owners(snapshot: Row | None, lg: League) -> dict[str, Manager] | None:
    """{player id: manager} from a roster pull (loaders.load_wire_snapshot), or None without one. The weekly export is
    days old by the time waivers clear; the daily pull is not."""
    if not snapshot:
        return None
    return {i["id"]: manager_of(k, team, lg) for k, team in snapshot["rosters"].items() for i in team["rosterItems"]}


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
        return edge_edits.pair_swaps(loaders.load_lineup_log(self.league), names.find)

    @cached_property
    def players_orig(self) -> PlayerIndex:
        """Players as drafted (ownership before any waiver or trade)."""
        return state_io.build_players_index(self.league)

    @cached_property
    def players(self) -> PlayerIndex:
        """Players as of now: ownership updated for claims and trades, positions from live stats."""
        return dplayers.current_index(self.players_orig, self.state)

    @cached_property
    def expectations(self) -> form_model.Expectations | None:
        """Next-gameweek expected points for every player (kbp.analytics.form_model), computed once per Season so
        the cache lives exactly as long as the data it was computed from. None before there are weeks to learn from."""
        return form_model.current_expectations(self.state)

    @cached_property
    def held(self) -> dict[str, Manager] | None:
        """{player id: manager} from the newest roster pull, or None without one."""
        return owners(loaders.load_wire_snapshot(), self.league)

    @cached_property
    def latest_week(self) -> PlayerWeek | None:
        weeks = self.state["player_weeks"]
        return weeks[-1] if weeks else None

    # ---- derivations several pages share: one computation, so two pages cannot disagree ----

    @cached_property
    def auction_spend(self) -> dict[Manager, float]:
        """What each manager bid at the live auction (a draft-day fact; the money is gone even if the player is cut)."""
        return loaders.load_auction_spend(self.league)
