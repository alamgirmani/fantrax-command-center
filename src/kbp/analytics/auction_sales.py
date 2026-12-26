"""What the managers would pay (kbp.analytics.auction_paid) for the players of each draft, and every past sale as it stood when
the player was named."""

from collections.abc import Mapping, Sequence

import numpy as np

from kbp.analytics import auction_going, auction_paid, auction_worth
from kbp.records import Row

type Clubs = Mapping[str, Mapping[str, str]]  # {season: {pid: the club he is at when it starts}}
type Fresh = tuple[float, float]  # how many players without a record an auction sells, and what one goes for


def known_to_room(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row], clubs: Clubs, season: str) -> dict[str, Row]:  # fmt: skip
    """What the room could go by before the auction of `season` (auction_paid.known)."""
    _, last, weeks = [line for line in lines if line[0] < season][-1]
    at = {
        **clubs.get(season, {}),
        **{d["pid"]: d["club"].split("/")[-1] for d in auction_worth.drafted(drafts, season)},
    }
    return auction_paid.known(last, weeks, [d for d in drafts if d["season"] < season], at)


def as_paid(rows: Sequence[Row], model: Row | None) -> list[Row]:
    """The players with the `rung` the managers would put them on, from what they have paid (auction_paid), and their
    `place` by it. As they stand without enough sales to learn from."""
    if model is None:
        return list(rows)
    rung = dict(zip([r["pid"] for r in rows], auction_paid.prices(rows, model), strict=True))
    place = auction_going.places(rung)
    return [{**r, "rung": rung[r["pid"]], "place": place[r["pid"]]} for r in rows]


def opening(lines: Sequence[tuple[str, Mapping[str, Row], int]], drafts: Sequence[Row], clubs: Clubs) -> list[Row]:
    """The players of the first auction on file (auction_paid.opening); none without one."""
    season, played, weeks = lines[0]
    picks = auction_worth.drafted(drafts, season)
    curve = auction_going.ladder([d["bid"] for d in picks])
    if curve is None:
        return []
    return auction_paid.opening(played, weeks, picks, lambda week: auction_going.rungs(auction_going.places(week), curve), clubs.get(season, {}))  # fmt: skip


def opening_sales(drafts: Sequence[Row], season: str, rows: Sequence[Row], model: Row | None) -> list[Row]:
    """Its sales, to learn what the moment does from beside those of the later auctions."""
    if not rows or model is None:
        return []
    return [{**m, "opening": True} for m in moments(drafts, season, as_paid(rows, model))]


def by_others(stepped: Mapping[str, Sequence[Row]], opening: Sequence[Row]) -> dict[str, list[Row]]:
    """Each past draft's players with the prices the managers would pay, learned from the other drafts only."""
    others = {s: auction_paid.learn([*opening, *(r for q, rows in stepped.items() if q != s for r in rows)]) for s in stepped}  # fmt: skip
    return {s: as_paid(rows, others[s]) for s, rows in stepped.items()}


def fresh_buys(drafts: Sequence[Row], before: Mapping[str, Sequence[Row]], but: str | None = None) -> Fresh:
    """The players without a record of an average past auction, but that of season `but`."""
    others = {s: {r["pid"] for r in rows} for s, rows in before.items() if s != but}
    bids = [d["bid"] for s, known in others.items() for d in auction_worth.drafted(drafts, s) if d["pid"] not in known]
    return (len(bids) / len(others), float(np.mean(bids))) if bids else (0.0, 0.0)


def moments(drafts: Sequence[Row], season: str, known: Sequence[Row], purse: float | None = None, fresh: Fresh = (0.0, 0.0)) -> list[Row]:  # fmt: skip
    """Every sale of a past draft as it stood when he was named, from the players `known` before it."""
    place, rung, pos = ({r["pid"]: r[k] for r in known} for k in ("place", "rung", "pos"))
    return auction_going.moments(auction_worth.drafted(drafts, season), place, rung, pos, purse, fresh)
