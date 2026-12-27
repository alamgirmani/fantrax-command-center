"""Edge Lab lineup-edit tests: does a manager's swap pick the better player, and what does his bench give back?

swap_quality  -- every lineup swap in Fantrax's lineup-change log (one player moved to the bench and one moved in
                 by the same manager in the same minute, for the same gameweek), scored as the points of the
                 player moved in minus the player moved out that gameweek. Only swaps where both players played
                 are kept: then neither "he will not play" nor luck in who plays decides it, only the choice
                 between two who took the field. A manager's mean comes with a bootstrap interval; the league's
                 is also tested against flipping a coin on each swap (a random sign on each gain). When several
                 moves share one minute they are paired in the log's order, which is a guess for that minute.
bench_rescue  -- on verified weeks (the stored XI, after autosubs, reproduces the official score), the points the
                 autosubs scored for starters who did not play, and how many such starters had no one to cover
                 them. Bench players who can cover several positions are what earns these points."""

import collections
from collections.abc import Callable, Iterable, Sequence

import numpy as np

from kbp import gameweek
from kbp.analytics import flips, links
from kbp.domain.rules import week_span
from kbp.ingest.lineup_log import Change, batch_times, is_batch
from kbp.records import Manager, Pid, Row, SeasonState

MIN_SWAPS = 30  # league swaps (both players played) before the card is shown
MIN_MANAGER_SWAPS = 8  # a manager's swaps before his interval is read
BOOT_DRAWS = 2000
COIN_DRAWS = 5000
SEED = 7

type Swap = tuple[Manager, int, Pid, Pid]  # (manager, gameweek, player moved in, player moved out)
type Find = Callable[[str, str], Pid | None]  # (player name, club) -> player id


def _minutes(changes: Iterable[Change]) -> dict[tuple[Manager, int, object], tuple[list[Change], list[Change]]]:
    groups: dict[tuple[Manager, int, object], tuple[list[Change], list[Change]]] = collections.defaultdict(
        lambda: ([], [])
    )
    for c in changes:
        groups[(c.manager, c.week, c.at)][1 if c.was_active else 0].append(c)
    return groups


def pair_swaps(changes: Iterable[Change], find: Find) -> list[Swap]:
    """The log's moves paired into swaps: in the same minute, the k-th player moved in with the k-th moved out.
    Fantrax's autosub batch writes its moves into the same log; those are not the manager's and are left out."""
    changes = list(changes)
    batches = batch_times((c.week, c.at) for c in changes)
    out: list[Swap] = []
    manual = [c for c in changes if not is_batch(c.week, c.at, batches)]
    for (mgr, week, _at), (ins, outs) in _minutes(manual).items():
        for a, b in zip(ins, outs, strict=False):
            pa, pb = find(a.player, a.club), find(b.player, b.club)
            if pa and pb:
                out.append((mgr, week, pa, pb))
    return out


def swap_gains(state: SeasonState, swaps: Iterable[Swap]) -> dict[Manager, list[float]]:
    """{manager: [points in minus points out, one per swap where both players played a one-gameweek week]}."""
    pw = state["player_weeks"]
    index = {w["label"]: i for i, w in enumerate(pw)}
    read = flips.games_and_points(state)
    out: dict[Manager, list[float]] = collections.defaultdict(list)
    for mgr, week, a, b in swaps:
        i = index.get(gameweek.label(week))
        if i is None or week_span(pw, i) != 1:
            continue
        (gp_in, pts_in), (gp_out, pts_out) = read(a, i), read(b, i)
        if (gp_in or 0) > 0 and (gp_out or 0) > 0:
            out[mgr].append(pts_in - pts_out)
    return dict(out)


def _interval(d: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    means = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(BOOT_DRAWS)]
    return float(np.percentile(means, 5)), float(np.percentile(means, 95))


def _read(n: int, lo: float, hi: float) -> str:
    if n < MIN_MANAGER_SWAPS:
        return "few"
    if lo > 0:
        return "gains"
    return "loses" if hi < 0 else "unclear"


def _manager_row(mgr: Manager, gains: Sequence[float], rng: np.random.Generator) -> Row:
    d = np.array(gains)
    lo, hi = _interval(d, rng)
    return {
        "manager": mgr,
        "n": len(d),
        "mean": float(d.mean()),
        "lo": lo,
        "hi": hi,
        "helped": float(np.mean(d > 0)),
        "read": _read(len(d), lo, hi),
    }


def _coin_p(d: np.ndarray, rng: np.random.Generator) -> float:
    """How often a random sign on each gain gives a mean at least as high: the chance of the result if a swap
    were a coin flip between the two players."""
    flipped = (d * rng.choice([-1.0, 1.0], (COIN_DRAWS, len(d)))).mean(axis=1)
    return float(np.mean(flipped >= d.mean()))


def swap_quality(state: SeasonState, swaps: Iterable[Swap]) -> Row | None:
    """Per-manager and league swap gains, or None until MIN_SWAPS swaps where both players played exist."""
    gains = swap_gains(state, swaps)
    every = np.array([g for v in gains.values() for g in v])
    if len(every) < MIN_SWAPS:
        return None
    rng = np.random.default_rng(SEED)
    managers = sorted((_manager_row(m, v, rng) for m, v in gains.items()), key=lambda r: -r["mean"])
    lo, hi = _interval(every, rng)
    league: Row = {
        "n": len(every),
        "mean": float(every.mean()),
        "lo": lo,
        "hi": hi,
        "helped": float(np.mean(every > 0)),
    }
    league["apart"] = links.apart(gains.values())
    return {"league": {**league, "p": _coin_p(every, rng)}, "managers": managers}


def _rescue_row(mgr: Manager, weeks: Sequence[flips.Rescue]) -> Row:
    pts = sum(w[1] for w in weeks)
    return {
        "manager": mgr,
        "weeks": len(weeks),
        "subs": sum(w[0] for w in weeks),
        "pts": pts,
        "per_week": pts / len(weeks),
        "uncovered": sum(w[2] for w in weeks),
    }


def bench_rescue(state: SeasonState) -> Row | None:
    """Autosub points per verified week by manager, or None before any week is verified."""
    record = flips.autosub_record(state)
    if not record:
        return None
    rows = sorted((_rescue_row(m, w) for m, w in record.items()), key=lambda r: -r["per_week"])
    weeks = [w for v in record.values() for w in v]
    return {"managers": rows, "league_per_week": sum(w[1] for w in weeks) / len(weeks)}
