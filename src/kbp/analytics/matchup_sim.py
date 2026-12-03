"""One gameweek between two squads, simulated, and the lineup that gives the best chance of winning it.

A squad's score is the sum of its eleven starters (one keeper, ten outfielders with at most 5 D, 5 M and 3 F). Each
starter plays with the form model's chance of playing; when he plays he scores around the model's expected points for
a game he plays, with a spread that is his own (his games so far) pulled toward his position's. Players are drawn
independently, which is the simplification to keep in mind: two defenders from one club share a clean sheet, so real
weeks are somewhat more variable than these.

Two lineups are compared. The *expected-points* lineup is the best XI by expected points. The *win-probability*
lineup is the XI, out of every legal one, that wins most often against the opponent's best XI. It is chosen on one set
of random weeks and judged on another so that picking the best of thousands of near-equal lineups cannot flatter it:
when the gain is within what the simulation can resolve, the answer is to play the expected-points lineup."""

import collections
import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp.analytics.wire_board import MAXPOS
from kbp.records import Pid, Row

SIMS_PICK: Final = 4000  # random weeks the win-probability lineup is chosen on
SIMS_EVAL: Final = 20000  # independent random weeks everything is judged on
SEED: Final = 7
OWN_WEIGHT: Final = 6  # a player's own spread counts n / (n + 6): six games weigh as much as his position's
OUTFIELD: Final = 10
XI_SIZE: Final = 1 + OUTFIELD  # one keeper and ten outfielders
MIN_GAIN: Final = 0.01  # a win-probability gain below this is within what the simulation resolves


def position_spread(weekly: pd.DataFrame) -> dict[str, float]:
    """Standard deviation of a single appearance's points, by position."""
    played = weekly[weekly["played"] == 1]
    return {pos: float(g["fp"].std(ddof=1)) for pos, g in played.groupby("pos") if len(g) > 1}


def spreads(weekly: pd.DataFrame, by_position: Mapping[str, float]) -> dict[Pid, float]:
    """Each player's spread: his own deviation over the games he has played, pulled toward his position's."""
    out: dict[Pid, float] = {}
    for pid, g in weekly[weekly["played"] == 1].groupby("pid"):
        pos_sd = by_position.get(str(g["pos"].iloc[0]))
        if pos_sd is None:
            continue
        n = len(g)
        own = float(g["fp"].std(ddof=1)) if n > 1 else pos_sd
        out[Pid(str(pid))] = math.sqrt((n * own**2 + OWN_WEIGHT * pos_sd**2) / (n + OWN_WEIGHT))
    return out


def draw_points(players: Sequence[Row], sims: int, rng: np.random.Generator) -> np.ndarray:
    """Points each player scores in each simulated week (sims x players): zero when he does not play. A player's row
    carries `mean` (points for a game he plays, level-adjusted), `sd` and `p_play`."""
    mean, sd, p = (np.array([float(r[k]) for r in players]) for k in ("mean", "sd", "p_play"))
    plays = rng.random((sims, len(players))) < p
    return plays * (mean + sd * rng.standard_normal((sims, len(players))))


def _legal(players: Sequence[Row], ten: Sequence[int]) -> bool:
    counts = collections.Counter(players[i]["pos"] for i in ten)
    return all(counts[pos] <= cap for pos, cap in MAXPOS.items())


def candidate_lineups(players: Sequence[Row]) -> list[tuple[int, ...]]:
    """Every legal XI as indices into `players`: each keeper alone, with every legal ten of the outfielders."""
    keepers = [i for i, r in enumerate(players) if r["pos"] == "G"]
    outfield = [i for i, r in enumerate(players) if r["pos"] in MAXPOS]
    tens = [c for c in itertools.combinations(outfield, OUTFIELD) if _legal(players, c)]
    return [(k, *c) for k in keepers for c in tens]


def _win_rates(
    draws: np.ndarray, lineups: Sequence[tuple[int, ...]], rival: np.ndarray, chunk: int = 1000
) -> np.ndarray:
    """Share of the simulated weeks each lineup beats `rival` (a tie counting half), in chunks to bound memory."""
    out = np.empty(len(lineups))
    for start in range(0, len(lineups), chunk):
        part = lineups[start : start + chunk]
        pick = np.zeros((draws.shape[1], len(part)), dtype=np.float32)
        for j, lineup in enumerate(part):
            pick[list(lineup), j] = 1.0
        totals = draws.astype(np.float32) @ pick
        out[start : start + chunk] = ((totals > rival[:, None]) + 0.5 * (totals == rival[:, None])).mean(axis=0)
    return out


def best_xi_indices(players: Sequence[Row]) -> tuple[int, ...] | None:
    """The XI with the highest total expected points (`mean * p_play`), or None when no legal XI exists."""
    lineups = candidate_lineups(players)
    if not lineups:
        return None
    value = np.array([r["mean"] * r["p_play"] for r in players])
    return max(lineups, key=lambda lineup: float(value[list(lineup)].sum()))


def lineup_choice(squad: Sequence[Row], opponent_xi: Sequence[Row]) -> Row | None:
    """The two lineups for `squad` against a fixed opposing XI, and their win probabilities judged on weeks the
    choice never saw. `squad` is every player available; None when no legal XI exists."""
    expected = best_xi_indices(squad)
    lineups = candidate_lineups(squad)
    if expected is None:
        return None
    rng = np.random.default_rng(SEED)
    pick_mine = draw_points(squad, SIMS_PICK, rng)
    pick_theirs = draw_points(opponent_xi, SIMS_PICK, rng).sum(axis=1)
    chosen = lineups[int(np.argmax(_win_rates(pick_mine, lineups, pick_theirs)))]
    eval_mine = draw_points(squad, SIMS_EVAL, rng)
    eval_theirs = draw_points(opponent_xi, SIMS_EVAL, rng).sum(axis=1)
    p_expected, p_chosen = (float(_win_rates(eval_mine, [x], eval_theirs)[0]) for x in (expected, chosen))
    gain = p_chosen - p_expected
    return {
        "expected_xi": [int(i) for i in expected],
        "win_xi": [int(i) for i in (chosen if gain >= MIN_GAIN else expected)],
        "p_expected": round(p_expected, 4),
        "p_win_xi": round(p_chosen if gain >= MIN_GAIN else p_expected, 4),
        "gain": round(max(gain, 0.0), 4),
        "meaningful": gain >= MIN_GAIN,
    }


def win_chance(squad: Sequence[Row], xi: Sequence[int], opponent_xi: Sequence[Row]) -> float:
    """How often the XI `xi` (indices into `squad`) beats `opponent_xi`, over SIMS_EVAL simulated weeks."""
    rng = np.random.default_rng(SEED)
    mine = draw_points(squad, SIMS_EVAL, rng)
    theirs = draw_points(opponent_xi, SIMS_EVAL, rng).sum(axis=1)
    return round(float(_win_rates(mine, [tuple(xi)], theirs)[0]), 4)
