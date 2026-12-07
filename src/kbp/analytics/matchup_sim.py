"""One gameweek between two squads, simulated, and the lineup that gives the best chance of winning it.

A squad's score is the sum of its eleven starters (one keeper, ten outfielders with at most 5 D, 5 M and 3 F). Each
starter plays with the form model's chance of playing; when he plays he scores around the model's expected points for
a game he plays, with a spread that is his own (his games so far) pulled toward his position's. Teammates are not
drawn independently: a club's keeper and defenders share its clean sheet, so each player's draw is split between a
club draw, shared by every player of his club and line on either side of the game, and his own. The split is the
league's measured same-week correlation between teammates (`club_link`: about 0.37 for keepers and defenders, near
zero for midfielders and forwards), so a squad stacked on one defence swings as much as real ones do.

Two lineups are compared. The *expected-points* lineup is the best XI by expected points. The *win-probability*
lineup is the XI, out of every legal one, that wins most often against the opponent's best XI. It is chosen on one set
of random weeks and judged on another so that picking the best of thousands of near-equal lineups cannot flatter it:
when the gain is within what the simulation can resolve, the answer is to play the expected-points lineup.

The odds keep only the share of the gap between the two XIs' expected points that the league's scores show to be
skill (`weight`, kbp.analytics.skill): my side's simulated totals move by (weight - 1) x the gap, so at weight 0 both
sides expect the same score and only the shape of their weeks can separate them."""

import collections
import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp.analytics import form_model
from kbp.analytics.wire_board import MAXPOS
from kbp.records import Pid, Row

SIMS_PICK: Final = 4000  # random weeks the win-probability lineup is chosen on
SIMS_EVAL: Final = 20000  # independent random weeks everything is judged on
SEED: Final = 7
OWN_WEIGHT: Final = 6  # a player's own spread counts n / (n + 6): six games weigh as much as his position's
OUTFIELD: Final = 10
XI_SIZE: Final = 1 + OUTFIELD  # one keeper and ten outfielders
MIN_GAIN: Final = 0.01  # a win-probability gain below this is within what the simulation resolves
MAX_LINK: Final = 0.6  # a measured link above this would be a thin-sample accident, not a clean sheet
LINE_GROUP: Final = {pos: name for name, poss in form_model.LINE_GROUPS for pos in poss}
Shocks = Mapping[tuple[str, str], np.ndarray]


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


def club_link(weekly: pd.DataFrame) -> dict[str, float]:
    """How strongly teammates' points move together in each line group, as measured this season, kept within
    [0, MAX_LINK]: what each player's `rho` is set from."""
    return {g: min(max(r, 0.0), MAX_LINK) for g, r in form_model.teammate_link(weekly).items()}


def _line(r: Row) -> tuple[str, str] | None:
    """The club line a player's draw is shared with, or None when he has no club or no link."""
    group = LINE_GROUP.get(str(r["pos"]))
    return (str(r["club"]), group) if group and r.get("club") and r.get("rho") else None


def club_shocks(sides: Sequence[Sequence[Row]], sims: int, rng: np.random.Generator) -> Shocks | None:
    """One standard-normal draw per simulated week for every club line the players of `sides` belong to, so the
    same club's players move together on both sides; None when no player has a link (and no draw is used)."""
    lines = sorted({key for side in sides for r in side if (key := _line(r)) is not None})
    return {key: rng.standard_normal(sims) for key in lines} or None


def draw_points(
    players: Sequence[Row], sims: int, rng: np.random.Generator, shocks: Shocks | None = None
) -> np.ndarray:
    """Points each player scores in each simulated week (sims x players): zero when he does not play. A player's row
    carries `mean` (points for a game he plays, level-adjusted), `sd` and `p_play`, and may carry `club` and `rho`:
    then a share `rho` of his draw's variance is his club line's from `shocks`."""
    mean, sd, p = (np.array([float(r[k]) for r in players]) for k in ("mean", "sd", "p_play"))
    plays = rng.random((sims, len(players))) < p
    z = rng.standard_normal((sims, len(players)))
    if shocks:
        for j, r in enumerate(players):
            if (key := _line(r)) is not None and key in shocks:
                rho = float(r["rho"])
                z[:, j] = math.sqrt(1.0 - rho) * z[:, j] + math.sqrt(rho) * shocks[key]
    return plays * (mean + sd * z)


def draw_game(
    mine: Sequence[Row], theirs: Sequence[Row], sims: int, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    """Both sides' players drawn over the same simulated weeks, sharing their clubs' draws."""
    shocks = club_shocks([mine, theirs], sims, rng)
    return draw_points(mine, sims, rng, shocks), draw_points(theirs, sims, rng, shocks)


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
    draws: np.ndarray, lineups: Sequence[tuple[int, ...]], rival: np.ndarray, shift: float = 0.0, chunk: int = 1000
) -> np.ndarray:
    """Share of the simulated weeks each lineup, `shift` points added, beats `rival` (a tie counting half), in chunks
    to bound memory."""
    out = np.empty(len(lineups))
    for start in range(0, len(lineups), chunk):
        part = lineups[start : start + chunk]
        pick = np.zeros((draws.shape[1], len(part)), dtype=np.float32)
        for j, lineup in enumerate(part):
            pick[list(lineup), j] = 1.0
        totals = draws.astype(np.float32) @ pick + np.float32(shift)
        out[start : start + chunk] = ((totals > rival[:, None]) + 0.5 * (totals == rival[:, None])).mean(axis=0)
    return out


def expected_total(players: Sequence[Row]) -> float:
    """Expected points of a group of players: each one's points for a game he plays times his chance of playing."""
    return float(sum(r["mean"] * r["p_play"] for r in players))


def skill_shift(mine: Sequence[Row], theirs: Sequence[Row], weight: float) -> float:
    """Points to add to `mine` so the gap in expected points between the two XIs keeps only the share `weight` of
    itself that the league's scores show to be skill (kbp.analytics.skill); 0.0 at weight 1."""
    return (weight - 1.0) * (expected_total(mine) - expected_total(theirs))


def best_xi_indices(players: Sequence[Row]) -> tuple[int, ...] | None:
    """The XI with the highest total expected points (`mean * p_play`), or None when no legal XI exists."""
    lineups = candidate_lineups(players)
    if not lineups:
        return None
    value = np.array([r["mean"] * r["p_play"] for r in players])
    return max(lineups, key=lambda lineup: float(value[list(lineup)].sum()))


def lineup_choice(squad: Sequence[Row], opponent_xi: Sequence[Row], weight: float = 1.0) -> Row | None:
    """The two lineups for `squad` against a fixed opposing XI, and their win probabilities judged on weeks the
    choice never saw. `squad` is every player available; None when no legal XI exists. `weight` scales the gap
    between the expected-points XI and the opponent's (skill_shift); every lineup is judged with the same shift."""
    expected = best_xi_indices(squad)
    lineups = candidate_lineups(squad)
    if expected is None:
        return None
    shift = skill_shift([squad[i] for i in expected], opponent_xi, weight)
    rng = np.random.default_rng(SEED)
    pick_mine, pick_theirs = draw_game(squad, opponent_xi, SIMS_PICK, rng)
    chosen = lineups[int(np.argmax(_win_rates(pick_mine, lineups, pick_theirs.sum(axis=1), shift)))]
    eval_mine, eval_theirs = draw_game(squad, opponent_xi, SIMS_EVAL, rng)
    eval_theirs = eval_theirs.sum(axis=1)
    p_expected, p_chosen = (float(_win_rates(eval_mine, [x], eval_theirs, shift)[0]) for x in (expected, chosen))
    gain = p_chosen - p_expected
    return {
        "expected_xi": [int(i) for i in expected],
        "win_xi": [int(i) for i in (chosen if gain >= MIN_GAIN else expected)],
        "p_expected": round(p_expected, 4),
        "p_win_xi": round(p_chosen if gain >= MIN_GAIN else p_expected, 4),
        "gain": round(max(gain, 0.0), 4),
        "meaningful": gain >= MIN_GAIN,
    }


def win_chance(squad: Sequence[Row], xi: Sequence[int], opponent_xi: Sequence[Row], weight: float = 1.0) -> float:
    """How often the XI `xi` (indices into `squad`) beats `opponent_xi`, over SIMS_EVAL simulated weeks, with the gap
    in expected points between them scaled by `weight` (skill_shift)."""
    shift = skill_shift([squad[i] for i in xi], opponent_xi, weight)
    mine, theirs = draw_game(squad, opponent_xi, SIMS_EVAL, np.random.default_rng(SEED))
    return round(float(_win_rates(mine, [tuple(xi)], theirs.sum(axis=1), shift)[0]), 4)
