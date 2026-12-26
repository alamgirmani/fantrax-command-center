"""What players are worth in auction money, and the counts everything else about the auction rests on.

Worth is points above replacement under the lineup caps (one keeper and ten outfielders, at most 5 defenders,
5 midfielders and 3 forwards): the league's starting places are filled with the best projected players the caps
allow, each position's replacement is the best player left over, and the league's auction money beyond $1 a pick is
shared among the starters by how far each is above his replacement. That is what a finished season was worth."""

from collections.abc import Mapping, Sequence
from typing import Final

from kbp.analytics import projection
from kbp.records import Row

CAPS: Final = {"D": 5, "M": 5, "F": 3}  # most starters a line may have (wire_board.MAXPOS)
OUTFIELD: Final = 10
POS: Final = ("G", "D", "M", "F")
type Points = Mapping[str, tuple[str, float]]  # pid -> (position, season points)


def _starters(points: Points, teams: int) -> set[str]:
    """The league's starting places filled with the best players the caps allow: a keeper and ten outfielders a team."""
    ranked = sorted(points, key=lambda pid: -points[pid][1])
    starters = [pid for pid in ranked if points[pid][0] == "G"][:teams]
    used = dict.fromkeys(CAPS, 0)
    for pid in ranked:
        pos = points[pid][0]
        if pos in CAPS and used[pos] < CAPS[pos] * teams and sum(used.values()) < OUTFIELD * teams:
            used[pos] += 1
            starters.append(pid)
    return set(starters)


def _best_left(points: Points, starters: set[str], pos: str) -> float:
    return max((pts for pid, (p, pts) in points.items() if p == pos and pid not in starters), default=0.0)


def worth(points: Points, teams: int, money: float) -> tuple[dict[str, float], dict[str, float]]:
    """({pid: worth in dollars}, {position: replacement points}) for one season's points."""
    starters = _starters(points, teams)
    repl = {p: _best_left(points, starters, p) for p in POS}
    above = {pid: max(points[pid][1] - repl[points[pid][0]], 0.0) for pid in starters}
    total = sum(above.values())
    return {pid: (v / total * money if total else 0.0) for pid, v in above.items()}, repl


def money(picks: Sequence[Row]) -> float:
    """A draft's money for points: what it spent beyond the $1 every pick costs."""
    return sum(p["bid"] for p in picks) - len(picks)


def drafted(drafts: Sequence[Row], season: str) -> list[Row]:
    return [d for d in drafts if d["season"] == season]


def spells(played: Mapping[str, tuple[str, float, float]], repl: Mapping[str, float]) -> dict[str, float]:
    """{pid: a season's points above a stand-in}, from {pid: (position, share of the weeks played, points a game)}. A
    week a player misses is not lost: somebody left free plays instead, for his position's replacement points."""
    weeks = projection.PAST_WEEKS
    return {pid: weeks * share * (ppg - repl[pos] / weeks) for pid, (pos, share, ppg) in played.items()}


def finishes(now: Mapping[str, Row], weeks: int, repl: Mapping[str, float]) -> dict[str, float]:
    """What each player of a season gave above a stand-in, at its pace over a whole one."""
    played = {p: (v["pos"], v["gp"] / weeks, v["pts"] / v["gp"] if v["gp"] else 0.0) for p, v in now.items()}
    return spells(played, repl)


def left_free(now: Mapping[str, Row], weeks: int, teams: int) -> dict[str, float]:
    """{position: the points of the best player left free} in a season as it was played, at its pace over a whole
    one."""
    final = {pid: (v["pos"], v["pts"] / weeks * projection.PAST_WEEKS) for pid, v in now.items()}
    return worth(final, teams, 0.0)[1]
