"""What kind of player he is, read from his own record. No price goes into it but into epic, and it moves no cost, worth
or colour but an epic player's: it says what his record looks like, not what he is worth. The first that fits:

  keeper    a goalkeeper
  epic      has given over EPIC_POINTS a game in EPIC_SEASONS seasons or more, any on file, and gone for over EPIC_COST
            in EPIC_AUCTIONS auctions or more. It is gone when neither of the last two seasons gave KEEPS a game
  unknown   under KNOWN games on file
  comeback  played under GONE of last season's weeks and gave GOOD a game in the seasons before; or gave under GOOD last
            season and once gave ONCE a game over a season of ONCE_GAMES
  fragile   GOOD a game last season, in under PLAYS of its weeks
  star      STAR a game last season
  anchor    GOOD a game last season, DEFENDS of it or more from defending
  solid     GOOD a game last season
  regular   REGULAR a game last season
  filler    everybody else

Last season is the one before the auction. The league manager's own rules (2026-12-27)."""

from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import chain
from typing import Any, Final, NamedTuple

from kbp.analytics.auction_given import Played
from kbp.domain.rules import stat_weight
from kbp.records import Row

TYPES: Final = {
    "epic": "Epic",
    "star": "Star",
    "solid": "Solid",
    "anchor": "Anchor",
    "fragile": "Fragile",
    "comeback": "Comeback",
    "regular": "Regular",
    "filler": "Filler",
    "keeper": "Keeper",
    "unknown": "Unknown",
}
EPIC_POINTS: Final = 11.0  # points a game
EPIC_SEASONS: Final = 2
EPIC_COST: Final = 200.0
EPIC_AUCTIONS: Final = 2
KEEPS: Final = 10.0  # points a game he played, as Fantrax has them: an injury alone does not cost him the label
LAST: Final = 2  # seasons, the latest, one of which has to give it
GAMES: Final = 10  # that make a season count

STAR: Final = 10.0  # points a game last season
GOOD: Final = 7.0
REGULAR: Final = 5.5
ONCE: Final = 9.0  # points a game in his best season
ONCE_GAMES: Final = 8
PLAYS: Final = 0.6  # of last season's weeks
GONE: Final = 1 / 3
DEFENDS: Final = 0.5  # of his points
KNOWN: Final = 5  # games, all seasons together

DEFENDING: Final = ("TkW", "Int", "TLM", "CLR", "AER", "CS")
SCORED: Final = (DEFENDING[:-1], DEFENDING[-1:], ("G", "SOT"), ("KP", "AT"), ("CoS", "DIS", "ACNC"))


class _Record(NamedTuple):
    """`a_game` and `share`, of its weeks, are last season's; `older` is what he gave a game in all the seasons before
    it, `best` in his best season of ONCE_GAMES, and `games` how many are on file."""

    games: float
    a_game: float
    share: float
    older: float
    best: float


def says() -> dict[str, str]:
    """What each type says of a player's record, for the page to say."""
    good, star = f"{GOOD:.0f}", f"{STAR:.0f}"
    return {
        "epic": f"over {EPIC_POINTS:.0f} points a game in {EPIC_SEASONS} seasons or more, over ${EPIC_COST:.0f} in "
        f"{EPIC_AUCTIONS} auctions or more, and {KEEPS:.0f} a game in one of the last {LAST} seasons: "
        "never yellow or red",
        "star": f"{star} points a game or more last season",
        "solid": f"{good} to {star} a game last season",
        "anchor": f"{good} to {star} a game last season, half of it or more from defending",
        "fragile": f"{good} a game or more last season, but played under {PLAYS:.0%} of the weeks",
        "comeback": f"gave {good} a game or more before and hardly played last season, or once gave {ONCE:.0f} and "
        f"fell under {good}",
        "regular": f"{REGULAR} to {good} a game last season",
        "filler": f"under {REGULAR} a game last season, or hardly played, and nothing better before to go by",
        "keeper": "a goalkeeper",
        "unknown": f"under {KNOWN} games on file",
    }


def _delivers(pid: str, last: Sequence[Played]) -> bool:
    """Whether one of the `last` seasons gave KEEPS a game."""
    for played in last:
        r = played.players.get(pid)
        if r and r["gp"] and r["pts"] / r["gp"] >= KEEPS:
            return True
    return False


def _great(played: Sequence[Played]) -> Counter[str]:
    """{pid: the seasons he gave over EPIC_POINTS a game in}."""
    lines = [(pid, r) for p in played for pid, r in p.players.items() if r["gp"] >= GAMES]
    return Counter(pid for pid, r in lines if r["pts"] / r["gp"] > EPIC_POINTS)


def epics(played: Sequence[Played], drafts: Sequence[Row]) -> set[str]:
    """The epic players after the seasons `played`, oldest first, and the auctions `drafts`."""
    great, dear = _great(played), Counter(d["pid"] for d in drafts if d["bid"] > EPIC_COST)
    proven = {p for p, n in dear.items() if n >= EPIC_AUCTIONS and great[p] >= EPIC_SEASONS}
    return {p for p in proven if _delivers(p, played[-LAST:])}


def defending(lines: Mapping[str, Mapping[str, Any]], rules: Mapping[str, Any]) -> dict[str, float]:
    """{pid: the share of his points that came from DEFENDING}, of all the kinds in SCORED that gave him any, from a
    season's totals by category."""
    out = {}
    for pid, r in lines.items():
        each = [max(sum(stat_weight(rules, r["pos"], c) * r.get(c, 0.0) for c in kind), 0.0) for kind in SCORED]
        out[pid] = sum(each[:2]) / sum(each) if any(each) else 0.0
    return out


def _a_game(lines: Sequence[Row]) -> float:
    """Points a game over the seasons of `lines`; 0 without one."""
    return sum(r["pts"] for r in lines) / sum(r["gp"] for r in lines) if lines else 0.0


def _record(pid: str, played: Sequence[Played]) -> _Record:
    """His record over the seasons `played`, oldest first."""
    *older, last = [[r] if (r := p.players.get(pid)) and r["gp"] else [] for p in played]
    before = [*chain(*older)]
    lines = [*before, *last]
    return _Record(
        games=sum(r["gp"] for r in lines),
        a_game=_a_game(last),
        share=sum(r["gp"] for r in last) / max(played[-1].weeks, 1),
        older=_a_game(before),
        best=max((_a_game([r]) for r in lines if r["gp"] >= ONCE_GAMES), default=0.0),
    )


def _good(r: _Record, defends: float) -> str:
    """The type of a player who gave GOOD a game last season."""
    if r.share < PLAYS:
        return "fragile"
    if r.a_game >= STAR:
        return "star"
    return "anchor" if defends >= DEFENDS else "solid"


def _outfielder(r: _Record, defends: float) -> str:
    if r.games < KNOWN:
        return "unknown"
    if r.share < GONE:
        return "comeback" if r.older >= GOOD else "filler"
    if r.a_game >= GOOD:
        return _good(r, defends)
    if r.best >= ONCE:
        return "comeback"
    return "regular" if r.a_game >= REGULAR else "filler"


def types(
    positions: Mapping[str, str], epic: set[str], played: Sequence[Played], defends: Mapping[str, float]
) -> dict[str, str]:
    """{pid: one of TYPES} for the players at `positions` after the seasons `played`, oldest first. `defends` is the
    share of last season's points that each made by `defending`."""

    def of(pid: str, pos: str) -> str:
        if pos == "G":
            return "keeper"
        return "epic" if pid in epic else _outfielder(_record(pid, played), defends.get(pid, 0.0))

    return {pid: of(pid, pos) for pid, pos in positions.items()}
