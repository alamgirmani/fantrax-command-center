"""Where a player is in his career, from what he has given: rising, holding his level, falling, or up and down.

It is read from his points a game in the seasons he played in full. A step from one season to the next counts when it is
bigger than the `swing`, the middle change of everybody bought, since most changes are only that. Two steps the same way
make him rising or falling; staying within one swing is holding. Nobody's age is on file, so a fall cannot be told from
a bad spell: what the manager says of a player (config/overrides.yaml, `career`) stands over what is read here.

`counts` sets how many were found of each kind beside how many the same seasons in a shuffled order would give. A stage
is told and does not move a price: over the seasons on file, a rise has not carried on by itself."""

from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Final

import numpy as np

from kbp.records import Row

STAGES: Final = ("rising", "holding", "falling", "up and down")
FULL: Final = 1 / 3  # of a season's weeks, as for a grade
SHUFFLES: Final = 200
SEED: Final = 11


def stage(a_game: Sequence[float], swing: float) -> str | None:
    """One of STAGES, None with fewer than three full seasons."""
    if len(a_game) < 3:
        return None
    steps = [b - a for a, b in pairwise(a_game)]
    if all(s > swing for s in steps[-2:]):
        return "rising"
    if all(s < -swing for s in steps[-2:]):
        return "falling"
    return "holding" if max(a_game) - min(a_game) <= swing else "up and down"


def _played(lines: Sequence[tuple[str, Mapping[str, Row], int]]) -> dict[str, list[float]]:
    """{pid: his points a game in each season he played in full, oldest first}."""
    out: dict[str, list[float]] = {}
    for _, now, weeks in lines:
        for pid, v in now.items():
            if v["gp"] and v["gp"] / weeks >= FULL:
                out.setdefault(pid, []).append(v["pts"] / v["gp"])
    return out


def _shuffled(seasons: Sequence[Sequence[float]], swing: float) -> dict[str, float]:
    """How many of each stage the same seasons give in a random order, on average."""
    rng, found = np.random.default_rng(SEED), Counter[str | None]()
    for _ in range(SHUFFLES):
        found.update(stage(rng.permutation(mine).tolist(), swing) for mine in seasons)
    return {s: found[s] / SHUFFLES for s in STAGES}


def _usual_step(played: Mapping[str, Sequence[float]]) -> float:
    steps = [abs(b - a) for mine in played.values() for a, b in pairwise(mine)]
    return float(np.median(steps)) if steps else 0.0


def _counts(played: Mapping[str, Sequence[float]], swing: float) -> list[Row]:
    seasons = [mine for mine in played.values() if len(mine) >= 3]
    found, chance = Counter(stage(mine, swing) for mine in seasons), _shuffled(seasons, swing)
    return [{"stage": s, "found": found[s], "chance": chance[s]} for s in STAGES]


def board(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row], said: Mapping[str, str]) -> Row:
    """{players: {pid: {stage, a_game, said}}, counts, swing}. `lines` is (season, its player lines, weeks played),
    oldest first; `said` {pid: the stage the manager gives him}, which stands over the one read."""
    played = _played(lines)
    bought = {d["pid"]: played[d["pid"]] for d in drafts if d["pid"] in played}
    swing = _usual_step(bought)
    told = {
        pid: {
            "stage": said.get(pid) or stage(played.get(pid, []), swing),
            "a_game": played.get(pid, []),
            "said": pid in said,
        }
        for pid in {*played, *said}
    }
    return {"players": told, "counts": _counts(bought, swing), "swing": swing}
