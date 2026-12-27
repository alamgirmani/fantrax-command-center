"""Edge Lab league-level tests: what a standing edge is worth against the week-to-week luck, and which scoring
categories repeat (split-half reliability) and which are luck."""

import math
from collections.abc import Callable, Mapping, Sequence

from kbp.analytics import luck_tables, skill
from kbp.analytics.edge_core import SEASON_WEEKS, WeekRow, by_player, corr, odd_even_rates
from kbp.ingest import loaders
from kbp.records import Pid, Row, SeasonState


# --------------------------------------------------------------------------
def league_signal(state: SeasonState) -> Row | None:
    """How far one team swings from week to week, and what a standing edge is then worth over the weeks left."""
    scores = luck_tables.week_scores(state["matchups"])
    measured = skill.measure(scores)
    if measured is None or len(scores) < 3:
        return None
    swing = measured["noise_sd"]
    remaining = max(0, SEASON_WEEKS - len(scores))
    return {
        "weeks": len(scores),
        "sigmaWeekly": swing,
        "worth": _edge_worth(swing * math.sqrt(2), remaining),
        "remaining": remaining,
    }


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
    look like a repeating skill simply because defenders differ from forwards.
    `costs` marks a category that takes points away: that it repeats is no reason to want it."""
    bp = by_player(rows)
    worth = loaders.load_scoring_rules()["OF"]["default"]
    cats = list(worth)
    cat_abs = {c: sum(abs(r["comps"].get(c, 0)) for r in rows if r["pos"] != "G") for c in cats}
    total_abs = sum(cat_abs.values()) or 1
    out: list[Row] = []
    for c in cats:
        share = cat_abs[c] / total_abs
        split = _split_half(bp, c)
        if split is None or share < 0.01:
            continue
        r_, n = split
        verdict = _reliability_verdict(r_)
        out.append({"cat": c, "r": r_, "share": share, "verdict": verdict, "n": n, "costs": worth[c] < 0})
    return sorted(out, key=lambda d: -d["share"])


CAT_NAMES = {
    "G": "Goals",
    "AT": "Assists",
    "KP": "Key passes",
    "SOT": "Shots on target",
    "TkW": "Tackles won",
    "CS": "Clean sheets (on field)",
    "GAD": "Goals against while on the pitch",
    "AER": "Aerials won",
    "CLR": "Clearances",
    "Int": "Interceptions",
    "CoS": "Dribbles won",
    "ACNC": "Accurate crosses",
    "DIS": "Losing the ball",
    "YC": "Yellow cards",
    "RC": "Red cards",
    "BCM": "Big chances missed",
    "PKM": "Penalties missed",
    "OG": "Own goals",
    "TLM": "Last-man tackles",
}
