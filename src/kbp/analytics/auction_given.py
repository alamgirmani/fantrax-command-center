"""What next season's auction prices are worked out from: the drafts, the seasons they were for and the projection."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from kbp.analytics import auction_worth, projection
from kbp.analytics.auction_worth import Points
from kbp.records import Row

type Clubs = Mapping[str, Mapping[str, str]]  # {season: {pid: the club he is at when it starts}}


class Played(NamedTuple):
    """A season as it was played: {pid: his line} over so many `weeks`."""

    season: str
    players: Mapping[str, Row]
    weeks: int


@dataclass(frozen=True)
class Given:
    """`ahead` is the projection board, `current` this season's player lines so far, and `past` those of the finished
    seasons, oldest first. `season` is the one being played; the prices are for the auction after it. `prelude` is the
    season before the first auction, when it is on file: what that auction's players are judged by. `luck` is the points
    a week each player had from goals and assists beyond his chances, by season
    (kbp.analytics.outlook). `records` is every season of players on file, oldest first, for what players are worth
    (kbp.analytics.auction_value): it may go back past the first auction, the prices may not (docs/adr/0021)."""

    drafts: Sequence[Row]
    seasons: Mapping[str, Points]
    ahead: Row | None
    current: Mapping[str, Row]
    past: Sequence[tuple[str, Mapping[str, Row]]]
    season: str
    teams: int
    clubs: Clubs = field(default_factory=dict)
    prelude: Played | None = None
    luck: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    records: Sequence[Played] = ()

    @property
    def last(self) -> list[Row]:
        """The buys of the last draft."""
        return auction_worth.drafted(self.drafts, self.season)

    @property
    def weeks_played(self) -> int:
        return self.ahead["through_gw"] if self.ahead else 0

    @property
    def weeks_left(self) -> int:
        return self.ahead["season_gws"] - self.weeks_played if self.ahead else 0

    @property
    def projected(self) -> Mapping[str, Row]:
        """{pid: his projection} of everybody on the league's list."""
        return self.ahead["players"] if self.ahead else {}

    @property
    def played(self) -> list[Played]:
        """Every season to judge players by, oldest first, the one being played last."""
        return [*(self.records or [*([self.prelude] if self.prelude else []), *self.lines])]

    @property
    def lines(self) -> list[Played]:
        """Every season on file, oldest first, the one being played last."""
        finished = [Played(season, players, projection.PAST_WEEKS) for season, players in self.past]
        return [*finished, Played(self.season, self.current, self.weeks_played)]
