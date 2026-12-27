"""How far the simulated auction's odds can be trusted: the last draft, played from what was known before it, against
what then happened.

Prints how many of every manager's likeliest squad went to him, how many would by chance, and how often players given
each chance went that way. The result stands in docs/models.md under "Who buys whom": run this again, and correct it
there, when kbp.analytics.auction_room, auction_going or auction_base changes.

Run from anywhere: python docs/research/scripts/auction_odds.py
"""

import sys
from itertools import pairwise
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from kbp import boards  # noqa: E402
from kbp.analytics import auction_base, auction_sim, history_science  # noqa: E402
from kbp.analytics.season import Season  # noqa: E402
from kbp.paths import STATE_PATH  # noqa: E402

BANDS = (0.0, 0.05, 0.1, 1.0)  # the odds checked together


def main() -> None:
    s = Season(STATE_PATH)
    given, budget = boards.auction_inputs(s), s.league.auction_budget
    base, claims = auction_base.priced(given), history_science.club_claims(s.state, s.league)
    assert base is not None
    again = auction_sim.replayed(base, given.drafts, claims, budget)
    assert again is not None
    last, picks, odds = again
    t, owner = auction_sim.trust(odds, picks, base.size), {d["pid"]: d["manager"] for d in picks}
    print(f"{last}: {t['right']} of {t['named']} players went to the manager named, {t['blind']:.1f} would by chance")
    said = [(chance, owner.get(p) == m) for p, o in odds.items() for m, chance in o["by"].items()]
    for low, high in pairwise(BANDS):
        inside = np.array([(c, hit) for c, hit in said if low < c <= high], float)
        if len(inside):
            chance, was = inside.mean(axis=0)
            print(f"  given {chance:.1%} on average, went that way {was:.1%} of the time ({len(inside)} chances)")


if __name__ == "__main__":
    main()
