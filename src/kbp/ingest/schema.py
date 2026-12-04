"""Shape of the season state. Checked on every load and save, so a corrupt or
misshapen state fails loudly at the boundary instead of three tabs later."""

import re
from collections.abc import Mapping
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from kbp.records import SeasonState

SCHEMA_VERSION = 3
GW_LABEL = re.compile(r"^GW\d+$")


class _Strict(BaseModel):
    """A stored shape with every field named: a key nobody declared is a bug (a typo, or a helper that leaked into
    the state), so it fails validation instead of being carried along."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Meta(_Strict):
    season: str
    last_updated: str | None = None
    elapsed_gw: int = Field(ge=0)
    weeks_loaded: list[str]
    pipeline_version: int = 1
    schema_version: int = SCHEMA_VERSION


class PlayerStat(_Strict):
    FPts: float
    FPG: float
    GP: float
    pos: str
    name: str
    team: str
    raw: dict[str, Any] = Field(default_factory=dict)
    posEligible: list[str] | None = None


class PlayerWeek(_Strict):
    label: str
    stats: dict[str, PlayerStat]


class StandingsLine(_Strict):
    rank: int
    fpts: float
    fpg: float
    gp: int
    gPts: float
    ofPts: float
    pbl: float


class CategoryPoints(_Strict):
    fpts: float
    cats: dict[str, float]


class StandingsWeek(_Strict):
    label: str
    standings: dict[str, StandingsLine]
    pointsGk: dict[str, CategoryPoints]
    pointsOf: dict[str, CategoryPoints]
    statsGk: dict[str, CategoryPoints]
    statsOf: dict[str, CategoryPoints]


class Matchup(_Strict):
    gw: str
    away: str
    home: str
    awayFPts: float
    homeFPts: float
    awayResult: Literal["W", "L", "D"]
    homeResult: Literal["W", "L", "D"]


class ClaimPair(_Strict):
    manager: str
    dt: str
    gw: str
    bid: float = Field(ge=0)
    pool: Literal["free_pickup", "paid_bid"]
    addPlayer: str
    addPid: str | None = None
    dropPlayer: str | None = None
    dropPid: str | None = None
    addTeam: str | None = None
    addPos: str | None = None
    dropTeam: str | None = None
    dropPos: str | None = None
    addFairValue: float | None = None
    addVerdict: str | None = None
    dropFairValue: float | None = None
    addFPts: float | None = None
    dropFPts: float | None = None


class FailedBid(_Strict):
    player: str
    playerTeam: str
    pos: str
    type: str
    manager: str
    bid: float = Field(ge=0)
    dateRaw: str
    gw: str
    dt: str


class TradeAsset(_Strict):
    type: Literal["player", "budget"]
    from_: str = Field(alias="from")
    to: str
    player: str | None = None
    team: str | None = None
    pos: str | None = None
    fairValue: float | None = None
    fpts: float | None = None
    amount: float | None = None


class TradeEvent(_Strict):
    dt: str
    gw: str
    teams: list[str]
    assets: list[TradeAsset]


class BenchFlag(_Strict):
    name: str
    pos: str
    weeksFlagged: int = Field(ge=0)
    gws: list[str]


def _check_labels(name: str, labels: list[str]) -> None:
    """Every gameweek label is "GW<n>" and none repeats."""
    if bad := [x for x in labels if not GW_LABEL.match(x)]:
        raise ValueError(f"{name} has malformed labels {bad}")
    if len(set(labels)) != len(labels):
        raise ValueError(f"{name} has duplicate labels")


class Source(_Strict):
    kind: Literal["api_pull", "api_final", "roster_csv", "matchups_csv", "typed", "lineup_log", "derived", "unrecorded"]
    file: str | None
    adjusted: int | None = Field(default=None, ge=0)


class Provenance(_Strict):
    lineups: dict[str, dict[str, Source]]
    matchups: dict[str, Source]


class SeasonStateModel(_Strict):
    meta: Meta
    player_weeks: list[PlayerWeek]
    standings_weeks: list[StandingsWeek]
    claim_pairs: list[ClaimPair]
    unmatched_claims: list[dict[str, Any]] = Field(default_factory=list)
    failed_bids: list[FailedBid] = Field(default_factory=list)
    trade_events: list[TradeEvent] = Field(default_factory=list)
    failed_trade_events: list[TradeEvent] = Field(default_factory=list)
    starting_xi: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    starting_xi_unmatched: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    team_rosters: dict[str, dict[str, list[str]]] = Field(default_factory=dict)
    lineup_slots: dict[str, dict[str, dict[str, str]]] = Field(default_factory=dict)
    bench_watch: dict[str, dict[str, BenchFlag]] = Field(default_factory=dict)
    matchups: dict[str, list[Matchup]] = Field(default_factory=dict)
    provenance: Provenance

    @model_validator(mode="after")
    def _consistent(self) -> "SeasonStateModel":
        # elapsed_gw gates every "through GW N" label downstream (house rule): it must be the gameweek number of
        # the latest standings snapshot (a catch-up snapshot after skipped weeks makes it exceed the snapshot count).
        latest = max((int(w.label[2:]) for w in self.standings_weeks), default=0)
        if self.meta.elapsed_gw != latest:
            raise ValueError(f"meta.elapsed_gw={self.meta.elapsed_gw} but the latest standings snapshot is GW{latest}")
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
