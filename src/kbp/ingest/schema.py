"""Shape of the season state. Checked on every load and save, so a corrupt or
misshapen state fails loudly at the boundary instead of three tabs later."""

import re
from collections.abc import Mapping
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from kbp.records import SeasonState

SCHEMA_VERSION = 2
GW_LABEL = re.compile(r"^GW\d+$")


class _Loose(BaseModel):
    model_config = ConfigDict(extra="allow")


class Meta(_Loose):
    season: str
    last_updated: str | None = None
    elapsed_gw: int = Field(ge=0)
    weeks_loaded: list[str]
    pipeline_version: int = 1
    schema_version: int = SCHEMA_VERSION


class PlayerStat(_Loose):
    FPts: float
    FPG: float
    GP: float
    pos: str
    name: str
    team: str
    raw: dict = Field(default_factory=dict)


class PlayerWeek(_Loose):
    label: str
    stats: dict[str, PlayerStat]


class StandingsWeek(_Loose):
    label: str


class Matchup(_Loose):
    gw: str
    away: str
    home: str
    awayFPts: float
    homeFPts: float
    awayResult: Literal["W", "L", "D"]
    homeResult: Literal["W", "L", "D"]


class ClaimPair(_Loose):
    manager: str
    dt: str
    gw: str | int
    bid: float = Field(ge=0)
    pool: Literal["free_pickup", "paid_bid"]
    addPlayer: str
    addPid: str | None = None
    dropPlayer: str | None = None
    dropPid: str | None = None


class FailedBid(_Loose):
    player: str
    manager: str
    bid: float = Field(ge=0)
    dt: str


class TradeEvent(_Loose):
    dt: str
    teams: list[str]
    assets: list[dict]


def _check_labels(name: str, labels: list[str]) -> None:
    """Every gameweek label is "GW<n>" and none repeats."""
    if bad := [x for x in labels if not GW_LABEL.match(x)]:
        raise ValueError(f"{name} has malformed labels {bad}")
    if len(set(labels)) != len(labels):
        raise ValueError(f"{name} has duplicate labels")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Source(_Strict):
    kind: Literal["api_pull", "roster_csv", "matchups_csv", "typed", "lineup_log", "unrecorded"]
    file: str | None
    adjusted: int | None = Field(default=None, ge=0)


class Provenance(_Strict):
    lineups: dict[str, dict[str, Source]]
    matchups: dict[str, Source]


class SeasonStateModel(_Loose):
    meta: Meta
    player_weeks: list[PlayerWeek]
    standings_weeks: list[StandingsWeek]
    claim_pairs: list[ClaimPair]
    unmatched_claims: list = Field(default_factory=list)
    failed_bids: list[FailedBid] = Field(default_factory=list)
    trade_events: list[TradeEvent] = Field(default_factory=list)
    failed_trade_events: list = Field(default_factory=list)
    starting_xi: dict = Field(default_factory=dict)
    starting_xi_unmatched: dict = Field(default_factory=dict)
    team_rosters: dict = Field(default_factory=dict)
    bench_watch: dict = Field(default_factory=dict)
    matchups: dict[str, list[Matchup]] = Field(default_factory=dict)
    provenance: Provenance

    @model_validator(mode="after")
    def _consistent(self) -> "SeasonStateModel":
        # elapsed_gw gates every "through GW N" label downstream (house rule): it must
        # equal the number of standings snapshots, and every loaded week needs one.
        if self.meta.elapsed_gw != len(self.standings_weeks):
            raise ValueError(f"meta.elapsed_gw={self.meta.elapsed_gw} but {len(self.standings_weeks)} standings_weeks")
        _check_labels("player_weeks", [w.label for w in self.player_weeks])
        _check_labels("standings_weeks", [w.label for w in self.standings_weeks])
        if [w.label for w in self.standings_weeks] != self.meta.weeks_loaded:
            raise ValueError("meta.weeks_loaded does not match standings_weeks labels")
        return self


class StateError(ValueError):
    """The season state failed validation."""


def validate_state(state: Mapping[str, Any]) -> SeasonState:
    """Check the state's shape and return it typed. The checking is the pydantic model's; the cast only tells
    the type checker what that check established."""
    try:
        SeasonStateModel.model_validate(state)
    except ValidationError as e:
        first = e.errors()[0]
        raise StateError(
            f"season state invalid: {len(e.errors())} problem(s); first at "
            f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
        ) from e
    return cast(SeasonState, state)
