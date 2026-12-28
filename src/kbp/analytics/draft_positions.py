"""Where Fantrax's other leagues draft each player, beside what this league pays, and how well either told later points.

Fantrax gives one average position a player and no dates, so every pull keeps a dated list. The test (`tested`) takes
the first list of the season and counts only the points of gameweeks that began after it was saved: what the list could
not have known. It is set against the prices paid in the season's auction and against the points so far, which anybody
can see. Nothing here changes a price, a worth or what the coach says."""

from collections.abc import Mapping, Sequence
from typing import Final

import pandas as pd
from scipy.stats import rankdata, spearmanr

from kbp.records import Row

LEAST: Final = 4  # gameweeks after a list before it is judged

type Listed = tuple[str, Mapping[str, float]]  # the day a list was saved, and {pid: his average position}


def places(positions: Mapping[str, float]) -> dict[str, int]:
    """{pid: 1 for the first drafted, 2 for the next}; players drafted at the same position share the first place."""
    return {p: int(k) for p, k in zip(positions, rankdata(list(positions.values()), method="min"), strict=True)}


def _alike(told: Mapping[str, float], came: Mapping[str, float], who: Sequence[str]) -> float:
    """How alike two orders of the same players are: 1 the same, 0 nothing in common."""
    one, two = ([values.get(p, 0.0) for p in who] for values in (told, came))
    return float(spearmanr(one, two)[0]) if len(set(one)) > 1 and len(set(two)) > 1 else 0.0


def tested(first: Listed, paid: Mapping[str, float], weeks: pd.DataFrame, since: int) -> Row:
    """How well the `first` list, the prices `paid` and the points before gameweek `since` told the points from it on,
    over the players bought. The three are None until LEAST gameweeks have been played."""
    day, positions = first
    who = sorted(set(paid) & set(positions))
    after = weeks[weeks.gw >= since]
    played = int(after.gw.nunique())
    told: Row = {"saved": day, "since": since, "weeks": played, "least": LEAST, "players": len(who)}
    if played < LEAST or len(who) < 3:
        return {**told, "drafted": None, "paid": None, "so_far": None}
    came, before = (w.groupby("pid")["fp"].sum().to_dict() for w in (after, weeks[weeks.gw < since]))
    early = {p: -positions[p] for p in who}  # drafted early is thought good
    return {
        **told,
        "drafted": _alike(early, came, who),
        "paid": _alike(paid, came, who),
        "so_far": _alike(before, came, who),
    }


def board(
    lists: Sequence[Listed], paid: Mapping[str, float], weeks: pd.DataFrame, since: int | None, season: str
) -> Row | None:
    """The newest list as places, and the test of the first; None without a list. `since` is the first gameweek to
    begin after the first list was saved, None when the season had none left."""
    if not lists:
        return None
    day, positions = lists[-1]
    return {
        "season": season,
        "saved": day,
        "lists": len(lists),
        "places": places(positions),
        "tested": tested(lists[0], paid, weeks, since) if since else None,
    }
