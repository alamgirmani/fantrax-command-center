"""Whether a hand-saved player-stats export is the file it should be, checked before any of it is stored.

The exports are cumulative and saved by hand, so the usual mistakes are last week's file again, the other export under
this one's name, a download cut short, and a sign-in page instead of a file. The parsers read each of those without a
word: a column that is not there counts as zero. What tells them apart is the week before. In sixteen gameweeks no player
who had played ever left an export, and hundreds of players had a game more every week."""

from collections.abc import Collection, Mapping
from typing import Any

from kbp import gameweek
from kbp.records import GwLabel, Pid, SeasonState

NEEDED = ("ID", "Player", "Team", "Position", "FPts", "FP/G", "GP")
MOST_GONE = 0.05  # the share of last week's players who may be missing: a few leave the league, a cut file loses many
KEEPERS, OUTFIELD = "goalkeepers", "outfield players"

type Stats = Mapping[Pid, Mapping[str, Any]]


class ExportError(ValueError):
    """An export is not the file it should be; the message names the file and what is wrong with it."""


def _of_kind(stats: Stats, kind: str) -> Stats:
    return {pid: p for pid, p in stats.items() if (p["pos"] == "G") == (kind == KEEPERS)}


def scored(rules: Mapping[str, Any], kind: str) -> set[str]:
    """The stat columns the league's scoring gives points for in this export."""
    return {column for table in rules["GK" if kind == KEEPERS else "OF"].values() for column in table}


def _shape_problem(stats: Stats, kind: str, columns: Collection[str]) -> str | None:
    """What is wrong with the file itself: no players, columns missing, or the other export's players."""
    if not stats:
        return "has no players in it: is it a Fantrax Players export?"
    if gone := sorted({*NEEDED, *columns} - set(next(iter(stats.values()))["raw"])):
        return f"has no column {', '.join(gone)}"
    if len(_of_kind(stats, kind)) < len(stats) / 2:
        return f"does not hold the {kind}: is it the other export?"
    return None


def _week_problem(stats: Stats, before: Stats, last: GwLabel) -> str | None:
    """What is wrong with it as the export of a later week than `last`."""
    played = {pid: p["GP"] for pid, p in before.items() if p["GP"] > 0}
    gone = [pid for pid in played if pid not in stats]
    if len(gone) > MOST_GONE * len(played):
        return f"lacks {len(gone)} of the {len(played)} who had played by {last}: was it cut short?"
    if played and not any(p["GP"] > played.get(pid, 0) for pid, p in stats.items()):
        return f"shows nobody with a game more than in {last}: is it an earlier week's file?"
    return None


def week_before(state: SeasonState, label: GwLabel) -> tuple[GwLabel, Stats] | None:
    """The newest stored week before `label`, with its stats."""
    n = gameweek.number(label) or 0
    earlier = [w for w in state["player_weeks"] if (gameweek.number(w["label"]) or 0) < n]
    return (earlier[-1]["label"], earlier[-1]["stats"]) if earlier else None


def check_stats(
    name: str, stats: Stats, kind: str, state: SeasonState, label: GwLabel, rules: Mapping[str, Any]
) -> None:
    """Raise ExportError unless `stats`, read from the file `name`, can be the `kind` export of gameweek `label` in a
    league that scores by `rules`."""
    last = week_before(state, label)
    before = _of_kind(last[1], kind) if last else {}
    problem = _shape_problem(stats, kind, scored(rules, kind))
    if problem is None and last:
        problem = _week_problem(stats, before, last[0])
    if problem:
        raise ExportError(f"{label}'s {name} {problem}")
