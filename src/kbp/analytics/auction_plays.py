"""How much of a season a player goes on to play, from what past players like him did."""

from collections import Counter
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Final

import numpy as np

from kbp.records import Row

WIDTHS: Final = (
    0.2,
    0.3,
    0.4,
    0.5,
    0.6,
    0.8,
    1.0,
    1.5,
)  # how alike two players must be to tell of each other, tried in turn


class Plays:
    """What share of the next season a player goes on to play: what past players like him did, by the share of the weeks
    they had played and their points a game, the most alike counting most. No shape is assumed, and how alike they must
    be is what tells each past player best from the others."""

    def __init__(self, like: Sequence[tuple[float, float]], then: Sequence[float]) -> None:
        x = np.array(like, float)
        self.middle, self.scale = x.mean(axis=0), np.maximum(x.std(axis=0), 1e-9)
        self.like, self.then = (x - self.middle) / self.scale, np.array(then, float)
        self.width = min(WIDTHS, key=self._miss)

    def _told(self, at: np.ndarray, width: float, but: int | None = None) -> float:
        far = ((self.like - at) ** 2).sum(axis=1)
        weight = np.exp(-(far - far.min()) / (2 * width**2))
        if but is not None:
            weight[but] = 0.0
        return float(weight @ self.then / weight.sum()) if weight.sum() > 0 else float(self.then.mean())

    def _miss(self, width: float) -> float:
        return sum((self._told(at, width, k) - self.then[k]) ** 2 for k, at in enumerate(self.like))

    def __call__(self, share: float, a_game: float) -> float:
        return self._told((np.array([share, a_game]) - self.middle) / self.scale, self.width)


def plays_next(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row]) -> Plays | None:
    """`Plays` from every pair of seasons on file, by the players somebody had bought: those nobody wants play little
    one season and the next. None without a pair."""
    bought = {(d["season"], d["pid"]) for d in drafts}
    pairs = [
        ((mine["gp"] / weeks, mine["pts"] / mine["gp"]), then[pid]["gp"] / after)
        for (season, now, weeks), (_, then, after) in pairwise(lines)
        for pid, mine in now.items()
        if pid in then and mine["gp"] and (season, pid) in bought
    ]
    return Plays([like for like, _ in pairs], [then for _, then in pairs]) if pairs else None


def rested(said: Mapping[str, Row], plays: Plays | None) -> dict[str, Row]:
    """The projection with the weeks each player should play next season, as past players like him did (`Plays`), not
    what he has missed of late; as it stands with nothing to go by. A share the manager has said he can play (`plays`)
    comes off either."""
    if plays is None:
        return {pid: {**p, "avail": p["avail"] * p.get("plays", 1.0)} for pid, p in said.items()}
    out = {}
    for pid, p in said.items():
        share = plays(p["avail"], p["ppg"]) if p["avail"] else 0.0
        out[pid] = {
            **p,
            "avail": share * p.get("plays", 1.0),
            "points": p["points"] * share / p["avail"] if p["avail"] else 0.0,
        }
    return out


def games(lines: Sequence[tuple[str, Mapping[str, Row], int]]) -> Counter[str]:
    """{pid: the games he has on file} over some seasons."""
    out: Counter[str] = Counter()
    for _, played, _ in lines:
        out.update({pid: v["gp"] for pid, v in played.items()})
    return out


def finished(current: Mapping[str, Row], live: Mapping[str, Row], left: int) -> dict[str, Row]:
    """The season still going as the bidders will see it, over: what each player has done so far, and the `left` weeks
    at the rate and the share of the weeks the projection gives him. Half a season is not a whole one: whoever has
    missed most of it so far would look finished himself."""
    rest = {pid: live[pid]["avail"] * left if pid in live else 0.0 for pid in current}
    return {
        pid: {**v, "pts": v["pts"] + rest[pid] * live.get(pid, {}).get("ppg", 0.0), "gp": v["gp"] + rest[pid]}
        for pid, v in current.items()
    }
