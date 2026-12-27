"""Where a player belongs in an auction: its epic phase, its middle or its value phase. The label is his and not the
moment's: one named late is still what he is. What he is worth at a price is his ladder's business
(kbp.analytics.auction_ladder).

  epic    has given over EPIC_POINTS a game in EPIC_SEASONS seasons or more, any on file, and gone for over EPIC_COST in
          EPIC_AUCTIONS auctions or more. It is gone when neither of the last two seasons gave KEEPS a week. The league
          manager's own rule (2026-12-27): the few the room always pays for and who deliver
  middle  the rest of the MIDDLE players the room should pay most for
  value   everybody else"""

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Final

from kbp.analytics.auction_given import Played
from kbp.analytics.auction_grades import filled
from kbp.records import Row

PHASES: Final = {"epic": "Epic", "middle": "Middle", "value": "Value"}
EPIC_POINTS: Final = 11.0  # points a game
EPIC_SEASONS: Final = 2
EPIC_COST: Final = 200.0
EPIC_AUCTIONS: Final = 2
KEEPS: Final = 10.0  # points a week, his missed weeks filled by a free player
LAST: Final = 2  # seasons, the latest, one of which has to give it
GAMES: Final = 10  # that make a season count
MIDDLE: Final = 60


def says() -> dict[str, str]:
    """What each label means, for the page to say."""
    return {
        "epic": f"over {EPIC_POINTS:.0f} points a game in {EPIC_SEASONS} seasons or more, over ${EPIC_COST:.0f} in "
        f"{EPIC_AUCTIONS} auctions or more, and {KEEPS:.0f} a week in one of the last {LAST} seasons: "
        "never yellow or red",
        "middle": f"the rest of the {MIDDLE} the room should pay most for, where most money is lost: hold to his worth",
        "value": "everybody else, where the bargains are",
    }


def _delivers(pid: str, last: Sequence[Played], stand_in: float) -> bool:
    """Whether one of the `last` seasons gave KEEPS a week."""
    for played in last:
        r = played.players.get(pid)
        if r and filled(r["pts"] / played.weeks, r["gp"] / played.weeks, stand_in) >= KEEPS:
            return True
    return False


def _great(played: Sequence[Played]) -> Counter[str]:
    """{pid: the seasons he gave over EPIC_POINTS a game in}."""
    lines = [(pid, r) for p in played for pid, r in p.players.items() if r["gp"] >= GAMES]
    return Counter(pid for pid, r in lines if r["pts"] / r["gp"] > EPIC_POINTS)


def epics(played: Sequence[Played], drafts: Sequence[Row], stand_in: float) -> set[str]:
    """The epic players after the seasons `played`, oldest first, and the auctions `drafts`."""
    great, dear = _great(played), Counter(d["pid"] for d in drafts if d["bid"] > EPIC_COST)
    proven = {p for p, n in dear.items() if n >= EPIC_AUCTIONS and great[p] >= EPIC_SEASONS}
    return {p for p in proven if _delivers(p, played[-LAST:], stand_in)}


def phases(rung: Mapping[str, float], epic: set[str]) -> dict[str, str]:
    """{pid: one of PHASES}, from the price the room should start each at."""
    dearest = set(sorted(rung, key=lambda p: (-rung[p], p))[:MIDDLE])
    return {p: "epic" if p in epic else "middle" if p in dearest else "value" for p in rung}
