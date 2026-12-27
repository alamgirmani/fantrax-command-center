"""How far the simulated auction's odds can be trusted: the last draft, played from what was known before it, against
what then happened.

Prints how many of every manager's likeliest squad went to him, how many would by chance, and how often players given
each chance went that way. The result stands in docs/models.md under "Who buys whom": run this again, and correct it
there, when kbp.analytics.auction_room, auction_going or auction_base changes.

Run from anywhere: python docs/research/scripts/auction_odds.py
"""

import sys
from functools import partial
from itertools import pairwise
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))

from kbp import boards  # noqa: E402
from kbp.analytics import auction_base, auction_going, auction_room, auction_sim, history_science  # noqa: E402
from kbp.analytics.season import Season  # noqa: E402
from kbp.paths import STATE_PATH  # noqa: E402

TIMES = 300  # auctions played
BANDS = (0.0, 0.05, 0.1, 1.0)  # the odds checked together


def main() -> None:
    s = Season(STATE_PATH)
    given, budget = boards.auction_inputs(s), s.league.auction_budget
    base, drafts, claims = auction_base.priced(given), given.drafts, history_science.club_claims(s.state, s.league)
    assert base is not None
    before, size = base.before, base.size
    *earlier, last = sorted(before)
    owner = {d["pid"]: d["manager"] for d in drafts if d["season"] == last}
    managers = sorted(set(owner.values()))

    beta = auction_room.learn([c for e in earlier for c in auction_room.choices(drafts, claims, e, size, budget)])
    going = auction_going.learn(base.sales(drafts, last, budget))
    market = auction_room.surprises({e: before[e] for e in earlier}, drafts, going)
    clubs = {d["pid"]: d["club"] for d in drafts}
    players = [{**r, "club": clubs.get(r["pid"], "")} for r in before[last]]
    seat = partial(auction_room.seated, drafts, claims, last, managers, size, budget)
    odds = auction_sim._odds(auction_sim._play(players, market, seat, beta, TIMES))

    named = [(p, m) for m in managers for p in sorted(odds, key=lambda p: -odds[p]["by"].get(m, 0.0))[:size]]
    right, blind = sum(owner.get(p) == m for p, m in named), sum(p in owner for p, _ in named) / len(managers)
    print(f"{last}: {right} of {len(named)} players went to the manager named, {blind:.1f} would by chance")
    said = [(chance, owner.get(p) == m) for p, o in odds.items() for m, chance in o["by"].items()]
    for low, high in pairwise(BANDS):
        inside = np.array([(c, hit) for c, hit in said if low < c <= high], float)
        if len(inside):
            chance, was = inside.mean(axis=0)
            print(f"  given {chance:.1%} on average, went that way {was:.1%} of the time ({len(inside)} chances)")


if __name__ == "__main__":
    main()
