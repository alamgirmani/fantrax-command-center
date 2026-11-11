"""Edge Lab league-level tests: is team skill visible in weekly scores or is the table noise, and which scoring
categories repeat (split-half reliability) and which are luck."""

import collections
import math
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from kbp import gameweek
from kbp.analytics.edge_core import SEASON_WEEKS, WeekRow, by_player, corr, odd_even_rates
from kbp.ingest import loaders
from kbp.records import GwLabel, Manager, Pid, Row, SeasonState


# --------------------------------------------------------------------------
def league_signal(state: SeasonState) -> Row | None:
    """Variance decomposition of weekly team scores. If between-team differences
    are no bigger than week-to-week noise would produce, the table is not yet
    measuring skill. Permutation null for the ICC; luck-only simulation for the
    spread of wins using the real weekly pairings."""
    weeks, sc, pairs = _weekly_scores(state)
    teams = sorted(sc)
    M = np.array([[sc[t][g] for g in weeks] for t in teams], float)
    k, n = M.shape
    if n < 3:
        return None
    gm = M.mean()
    tm = M.mean(axis=1)
    icc, msw = _icc(M, tm, gm)
    rng = np.random.default_rng(11)  # permutation draws first, then the coin-flip league: the order fixes the seed
    p_skill = _permutation_p(rng, M, gm, icc)
    actual_sd, luck_sd, p_wins = _wins_spread(rng, weeks, pairs, sc, teams)
    sigma_w = math.sqrt(msw)  # weekly noise inside a team
    remaining = max(0, SEASON_WEEKS - n)
    return {
        "weeks": n,
        "icc": float(icc),
        "pSkill": p_skill,
        "actualSd": actual_sd,
        "luckSd": luck_sd,
        "pWins": p_wins,
        "sigmaWeekly": sigma_w,
        "between_sd": float(tm.std(ddof=1)),
        "leagueMean": float(gm),
        "worth": _edge_worth(sigma_w * math.sqrt(2), remaining),
        "remaining": remaining,
    }


def _weekly_scores(
    state: SeasonState,
) -> tuple[list[GwLabel], dict[Manager, dict[GwLabel, float]], list[list[tuple[Manager, Manager]]]]:
    """(weeks, {team: {gw: score}}, [[(away, home), ...] per week]) from the real matchups."""
    weeks = sorted(state["matchups"].keys(), key=gameweek.sort_key)
    sc: dict[Manager, dict[GwLabel, float]] = collections.defaultdict(dict)
    pairs: list[list[tuple[Manager, Manager]]] = []
    for g in weeks:
        wk_pairs = []
        for m in state["matchups"][g]:
            a = Manager(m["away"].replace("’", "'"))
            h = Manager(m["home"].replace("’", "'"))
            sc[a][g] = m["awayFPts"]
            sc[h][g] = m["homeFPts"]
            wk_pairs.append((a, h))
        pairs.append(wk_pairs)
    return weeks, sc, pairs


def _icc(M: np.ndarray, tm: np.ndarray, gm: float) -> tuple[float, float]:
    """Intraclass correlation of a teams x weeks score matrix, and the within-team mean square."""
    k, n = M.shape
    msb = n * ((tm - gm) ** 2).sum() / (k - 1)
    msw = ((M - tm[:, None]) ** 2).sum() / (k * (n - 1))
    return (msb - msw) / (msb + (n - 1) * msw), msw


def _permutation_p(rng: np.random.Generator, M: np.ndarray, gm: float, icc: float, reps: int = 3000) -> float:
    """Share of shuffled leagues (scores reassigned to teams at random) whose ICC is at least the real one."""
    k, n = M.shape
    flat = M.ravel()
    hits = 0
    for _ in range(reps):
        p = rng.permutation(flat).reshape(k, n)
        t_ = p.mean(axis=1)
        b = n * ((t_ - gm) ** 2).sum() / (k - 1)
        w = ((p - t_[:, None]) ** 2).sum() / (k * (n - 1))
        if (b - w) / (b + (n - 1) * w) >= icc:
            hits += 1
    return hits / reps


def _actual_win_sd(
    weeks: Sequence[GwLabel],
    pairs: Sequence[Sequence[tuple[Manager, Manager]]],
    sc: Mapping[Manager, Mapping[GwLabel, float]],
    teams: Sequence[Manager],
) -> float:
    wins: collections.Counter[Manager] = collections.Counter()
    for g, wk_pairs in zip(weeks, pairs, strict=True):
        for a, h in wk_pairs:
            if sc[a][g] > sc[h][g]:
                wins[a] += 1
            elif sc[h][g] > sc[a][g]:
                wins[h] += 1
    return float(np.std([wins[t] for t in teams], ddof=1))


def _coin_flip_sd(rng: np.random.Generator, pairs: Sequence[Sequence[tuple[str, str]]], teams: Sequence[str]) -> float:
    """Spread of win totals when every game in `pairs` is decided by a fair coin."""
    w_: collections.Counter[str] = collections.Counter()
    for wk_pairs in pairs:
        for a, h in wk_pairs:
            w_[a if rng.random() < 0.5 else h] += 1
    return float(np.std([w_[t] for t in teams], ddof=1))


def _wins_spread(
    rng: np.random.Generator,
    weeks: Sequence[GwLabel],
    pairs: Sequence[Sequence[tuple[Manager, Manager]]],
    sc: Mapping[Manager, Mapping[GwLabel, float]],
    teams: Sequence[Manager],
    reps: int = 2000,
) -> tuple[float, float, float]:
    """Spread of team win totals: actual versus a coin-flip league on the same pairings."""
    actual_sd = _actual_win_sd(weeks, pairs, sc, teams)
    sims = [_coin_flip_sd(rng, pairs, teams) for _ in range(reps)]
    return actual_sd, float(np.mean(sims)), float(np.mean(np.array(sims) >= actual_sd))


def _edge_worth(sigma_diff: float, remaining: int) -> list[Row]:
    """What a standing per-week scoring edge of 5/10/15 points is worth in win probability and extra wins."""
    worth: list[Row] = []
    for edge in (5, 10, 15):
        p_win = 0.5 * (1 + math.erf(edge / sigma_diff / math.sqrt(2)))
        worth.append({"edge": edge, "winP": p_win, "extraWins": (p_win - 0.5) * remaining})
    return worth


# --------------------------------------------------------------------------
def _category_points(cat: str) -> Callable[[WeekRow], float]:
    return lambda r: r["comps"].get(cat, 0.0)


def _split_half(bp: Mapping[Pid, Sequence[WeekRow]], category: str) -> tuple[float, int] | None:
    """The category's odd/even reliability averaged over D, M and F weighted by sample size, with the total sample,
    or None when no position has enough players for a correlation."""
    num = den = 0.0
    for posn in ("D", "M", "F"):
        xs, ys = odd_even_rates(bp, posn, _category_points(category), 3)
        r_ = corr(xs, ys) if len(xs) >= 25 else None
        if r_ is not None:
            num += r_ * len(xs)
            den += len(xs)
    return (num / den, int(den)) if den else None


def _reliability_verdict(r: float) -> str:
    return "repeats" if r >= 0.5 else ("partly" if r >= 0.25 else "noise")


def points_dna(rows: Sequence[WeekRow]) -> list[Row]:
    """Per scoring category (outfielders): share of category points and the
    odd/even-week split-half reliability of a player's per-game rate, computed
    WITHIN each position (D, M, F) and averaged by sample size. Pooling positions
    would make anything a position drives (clean sheets, clearances, aerials)
    look like a repeating skill simply because defenders differ from forwards."""
    bp = by_player(rows)
    cats = list(loaders.load_scoring_rules()["OF"]["default"])
    cat_abs = {c: sum(abs(r["comps"].get(c, 0)) for r in rows if r["pos"] != "G") for c in cats}
    total_abs = sum(cat_abs.values()) or 1
    out: list[Row] = []
    for c in cats:
        share = cat_abs[c] / total_abs
        split = _split_half(bp, c)
        if split is None or share < 0.01:
            continue
        r_, n = split
        out.append({"cat": c, "r": r_, "share": share, "verdict": _reliability_verdict(r_), "n": n})
    return sorted(out, key=lambda d: -d["share"])


CAT_NAMES = {
    "G": "Goals",
    "AT": "Assists",
    "KP": "Key passes",
    "SOT": "Shots on target",
    "TkW": "Tackles won",
    "CS": "Clean sheets (on field)",
    "GAD": "Goals against while on field (mostly tracks minutes played)",
    "AER": "Aerials won",
    "CLR": "Clearances",
    "Int": "Interceptions",
    "CoS": "Dribbles won",
    "ACNC": "Accurate crosses",
    "DIS": "Dispossessed",
    "YC": "Yellow cards",
    "RC": "Red cards",
    "BCM": "Big chances missed",
    "PKM": "Penalties missed",
    "OG": "Own goals",
    "TLM": "Last-man tackles",
}
