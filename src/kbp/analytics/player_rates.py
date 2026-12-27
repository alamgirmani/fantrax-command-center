"""Two numbers every page shares for a player: the points a game to expect of him, and the share of the gameweeks he
should play. The player forecast plays his season out from them (kbp.analytics.player_forecast), and the lineup, the
wire board and the next opponent read next gameweek from them (kbp.analytics.form_model), so no two pages disagree.

**Points a game** is the season projection's rate (kbp.analytics.projection): this season, a quarter of each season
back and four games of his position's average. **Share he plays** is his recent weeks, each one worth half of those
HALF_LIFE weeks later, mixed with his longer record (STEADY of it)."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp.analytics import projection
from kbp.records import Row

HALF_LIFE: Final = 3.0
STEADY: Final = 0.3

type Past = Sequence[Mapping[str, Row]]  # the finished seasons' {pid: {pts, gp, pos}}, last season's first


class Weeks:
    """Every player's points and games by gameweek, a row per player and a column per week."""

    def __init__(self, df: pd.DataFrame) -> None:
        def table(column: str) -> np.ndarray:
            wide = df.pivot_table(index="pid", columns="gw", values=column, aggfunc="sum")
            return wide.reindex(index=self.pids, columns=range(1, self.last + 1)).fillna(0.0).to_numpy()

        self.last, self.pids = int(df.gw.max()), sorted(df.pid.unique())
        self.played = table("played")
        self.points = table("fp") * (self.played > 0)
        listed = df.pivot_table(index="pid", columns="gw", values="pos", aggfunc="last")
        by_week = listed.reindex(index=self.pids, columns=range(1, self.last + 1)).ffill(axis=1).bfill(axis=1)
        self._listed = by_week.to_numpy()  # some change position in a season
        self.pos = self._listed[:, -1]

    def lines(self, through: int) -> dict[str, Row]:
        """The season as it stood, in the shape the projection reads."""
        pts, gp = self.points[:, :through].sum(axis=1), self.played[:, :through].sum(axis=1)
        return {
            p: {"pts": float(a), "gp": float(b), "pos": str(q), "name": p, "team": ""}
            for p, a, b, q in zip(self.pids, pts, gp, self._listed[:, through - 1], strict=True)
        }


def plays(played: np.ndarray, usual: np.ndarray) -> np.ndarray:
    """The share of the gameweeks to come each player should play, from his weeks so far and the share he played last
    season (`usual`, his share of this one where there was none)."""
    weeks = played.shape[1]
    weight = 0.5 ** ((weeks - 1 - np.arange(weeks)) / HALF_LIFE)
    season = played.mean(axis=1)
    longer = (np.where(np.isnan(usual), season, usual) + season) / 2
    return (1 - STEADY) * (played @ weight / weight.sum()) + STEADY * longer


def rate(w: Weeks, through: int, past: Past) -> np.ndarray:
    """The points a game to expect of every player, from the weeks to `through` only."""
    told = projection.project(w.lines(through), past, through, projection.PAST_WEEKS)
    return np.array([told[p]["ppg"] for p in w.pids])


def share(w: Weeks, through: int, past: Past) -> np.ndarray:
    """The share of the gameweeks to come every player should play, from the weeks to `through` only."""
    last = past[0] if past else {}
    usual = np.array([last[p]["gp"] / projection.PAST_WEEKS if p in last else np.nan for p in w.pids])
    return plays(w.played[:, :through], usual)
