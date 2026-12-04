"""Shapes of the data that moves between layers.

These are `TypedDict`s, not classes: the season state is JSON on disk and every consumer already reads it
as dicts, so the types cost nothing at run time and let mypy check every key a function touches. The pydantic
models in `kbp.ingest.schema` validate the same shapes at the file boundary. This module imports nothing from
the package, so every layer may use it.

Board output (the plain data a template renders) is deliberately not typed here: each board is a document
for one template and is pinned by its golden file.
"""

from collections.abc import Callable
from typing import Any, Literal, NewType, NotRequired, TypedDict

type Result = Literal["W", "L", "D"]
type Row = dict[str, Any]  # one table row or document in a board; its keys are pinned by the golden files
Pid = NewType("Pid", str)  # Fantrax player id
Manager = NewType("Manager", str)  # canonical manager (team) name
GwLabel = NewType("GwLabel", str)  # "GW7"


class PlayerStat(TypedDict):
    """One player's cumulative line in one weekly stats export."""

    FPts: float
    FPG: float
    GP: float
    pos: str
    name: str
    team: str
    raw: dict[str, Any]
    posEligible: NotRequired[list[str]]


class PlayerWeek(TypedDict):
    label: GwLabel
    stats: dict[Pid, PlayerStat]


class StandingsLine(TypedDict):
    rank: int
    fpts: float
    fpg: float
    gp: int
    gPts: float
    ofPts: float
    pbl: float  # points behind the leader


class CategoryPoints(TypedDict):
    fpts: float
    cats: dict[str, float]


class StandingsWeek(TypedDict):
    label: GwLabel
    standings: dict[Manager, StandingsLine]
    pointsGk: dict[Manager, CategoryPoints]
    pointsOf: dict[Manager, CategoryPoints]
    statsGk: dict[Manager, CategoryPoints]
    statsOf: dict[Manager, CategoryPoints]


class Matchup(TypedDict):
    gw: GwLabel
    away: Manager
    home: Manager
    awayFPts: float
    homeFPts: float
    awayResult: Result
    homeResult: Result


class ClaimPair(TypedDict):
    """A waiver add matched with the drop it paid for."""

    manager: Manager
    dt: str
    gw: GwLabel
    bid: float
    pool: Literal["free_pickup", "paid_bid"]
    addPlayer: str
    addPid: Pid | None
    dropPlayer: str | None
    dropPid: Pid | None
    addTeam: NotRequired[str]
    addPos: NotRequired[str]
    dropTeam: NotRequired[str]
    dropPos: NotRequired[str]
    addFairValue: NotRequired[float | None]
    addVerdict: NotRequired[str | None]
    dropFairValue: NotRequired[float | None]
    addFPts: NotRequired[float]
    dropFPts: NotRequired[float]


class FailedBid(TypedDict):
    player: str
    playerTeam: str
    pos: str
    type: str
    manager: Manager
    bid: float
    dateRaw: str
    gw: GwLabel | Literal[""]  # empty: the claim lost its bid
    dt: str


TradeAsset = TypedDict(  # functional form: "from" is a keyword
    "TradeAsset",
    {
        "type": Literal["player", "budget"],
        "from": Manager,
        "to": Manager,
        "player": NotRequired[str],
        "team": NotRequired[str],
        "pos": NotRequired[str],
        "fairValue": NotRequired[float | None],
        "fpts": NotRequired[float | None],
        "amount": NotRequired[float],
    },
)


class TradeEvent(TypedDict):
    dt: str
    gw: GwLabel
    teams: list[Manager]
    assets: list[TradeAsset]


class BenchFlag(TypedDict):
    name: str
    pos: str
    weeksFlagged: int
    gws: list[GwLabel]


class Meta(TypedDict):
    season: str
    last_updated: str | None
    elapsed_gw: int
    weeks_loaded: list[GwLabel]
    pipeline_version: NotRequired[int]
    schema_version: NotRequired[int]


class Source(TypedDict):
    """Where one stored value came from: how it arrived and, when it was a file, which one (API pull file names
    carry the pull date). `unrecorded` is what a value gets when it was stored before provenance existed."""

    kind: Literal["api_pull", "api_final", "roster_csv", "matchups_csv", "typed", "lineup_log", "derived", "unrecorded"]
    file: str | None
    adjusted: NotRequired[int]  # matchup scores later overridden by the standings' own week-on-week change


class TableLine(TypedDict):
    """One team's row of the plain standings table: its league record and the points it scored and conceded."""

    won: int
    drawn: int
    lost: int
    pts_for: float
    pts_against: float


class Provenance(TypedDict):
    lineups: dict[GwLabel, dict[Manager, Source]]
    matchups: dict[GwLabel, Source]


class SeasonState(TypedDict):
    """The whole season, as stored in data/state/live-season-state.json."""

    meta: Meta
    player_weeks: list[PlayerWeek]
    standings_weeks: list[StandingsWeek]
    claim_pairs: list[ClaimPair]
    unmatched_claims: list[Row]
    failed_bids: list[FailedBid]
    trade_events: list[TradeEvent]
    failed_trade_events: list[TradeEvent]
    starting_xi: dict[GwLabel, dict[Manager, list[Pid]]]
    starting_xi_unmatched: dict[GwLabel, dict[Manager, list[str]]]
    lineup_slots: NotRequired[dict[GwLabel, dict[Manager, dict[Pid, str]]]]  # the slot each player filled
    team_rosters: dict[GwLabel, dict[Manager, list[Pid]]]
    bench_watch: dict[Manager, dict[Pid, BenchFlag]]
    matchups: dict[GwLabel, list[Matchup]]
    provenance: Provenance


class RosterItem(TypedDict):
    playerId: Pid
    pos: str | None
    status: str | None  # Fantrax: ACTIVE or RESERVE


class DraftPick(TypedDict):
    pick: int | None
    manager: Manager | None
    bid: float | None
    playerId: Pid | None


class Player(TypedDict):
    """One entry of the player index: who a player is and who holds him now."""

    id: Pid
    name: str
    team: str
    pos: str
    posEligible: list[str]
    owned: bool
    owner: Manager | None
    bid: float | None
    fairValue: float | None
    verdict: str | None
    acquisition: Literal["auction", "waiver", "trade"] | None
    acquiredGw: str | None
    aliases: NotRequired[list[str]]


type PlayerIndex = dict[Pid, Player]


class Stint(TypedDict):
    """One spell of one manager owning one player."""

    owner: Manager | None
    type: str  # auction | waiver_add | trade_in
    startGw: str | None
    endGw: str | None
    bid: float | None
    ongoing: bool
    pts: NotRequired[float | None]
    gapPts: NotRequired[float | None]  # points scored between this stint ending and the next starting
    gapClaimedBy: NotRequired[Manager | None]


class TimelineEntry(TypedDict):
    """A player's whole season of ownership, stint by stint."""

    name: str | None
    pos: str | None
    posEligible: list[str]
    team: str | None
    currentOwner: Manager | None
    currentStatus: str
    stints: list[Stint]
    totalPts: float | None
    postDropPts: float | None  # points since his latest departure, while he is a free agent


type Timeline = dict[Pid, TimelineEntry]


type Log = Callable[[str], object]  # where a long-running command writes its progress (print, or a test's collector)


class Manifest(TypedDict):
    """What a build was made from: stamped into the page footer and compared to decide if the stamp changed."""

    git_commit: str
    git_dirty: bool
    through_gw: int
    inputs: dict[str, str]  # input file (relative to the repo root) -> sha256
    config_hash: str
    built_at: str
