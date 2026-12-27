"""Whether a difference between managers, or a likeness between two seasons, is more than luck makes.

With ten managers almost any two rankings look a little alike and somebody always comes first, so a page names a link or
a gap only when luck makes one as large less often than SURE."""

from collections.abc import Collection, Sequence
from typing import Final

from scipy import stats

SURE: Final = 0.05  # how often luck may make it for a link or a gap to be told as one
LEAST: Final = 8  # results a manager needs to be set against the others


def chance(a: Sequence[float], b: Sequence[float]) -> float | None:
    """How often luck alone ranks two lists as alike, or as unlike, as these; None where they cannot be compared."""
    if len(a) < 3 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return float(stats.spearmanr(a, b).pvalue)


def apart(results: Collection[Sequence[float]]) -> float | None:
    """How often luck alone would set the averages of these managers as far apart (an analysis of variance over those
    with LEAST results); None without two of them."""
    enough = [r for r in results if len(r) >= LEAST]
    return float(stats.f_oneway(*enough).pvalue) if len(enough) > 1 else None


def comes_back(pairs: Sequence[tuple[float | None, float | None]]) -> bool:
    """Whether a habit is alike from every season to the next: `pairs` are (likeness, its chance by luck)."""
    return bool(pairs) and all(m is not None and p is not None and m > 0 and p <= SURE for m, p in pairs)
