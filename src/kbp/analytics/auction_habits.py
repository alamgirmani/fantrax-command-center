"""How each manager buys at the auction, draft by draft, and which of those habits come back.

The league's first auction was the start of it: every draft since has been bought by people with favourite clubs, old
players they want back and a way of spending. `stability` sets each pair of drafts side by side for a habit: 1 when
every manager did the same again, below 0 when they did the opposite, with how often managers matched up at random
would look as alike. One number for the league can hide that each manager goes their own way, so `path` says how the
money each put on their dearest players moved from draft to draft, whatever its shape, and their buys stand beside it.
Nothing here says why: what the drafts cannot show is the managers' to tell."""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from itertools import combinations, pairwise
from typing import Final

import numpy as np

from kbp.analytics import auction_stages, links
from kbp.analytics.auction_room import club
from kbp.records import Row

TOP: Final = 3  # a squad's dearest players, whose share of the money says how it was spent
SMALL: Final = 2  # dollars that make a player a filler
MOVED: Final = 0.12  # a share of the money that has moved this far has changed
SHUFFLES: Final = 2000
SEED: Final = 7
FAVOURITES: Final = 3  # clubs named for each manager
MIN_SHARED: Final = 5  # managers two drafts must share to be compared


def _squad(picks: Sequence[Row], names: Mapping[str, str]) -> Row:
    dear = sorted(picks, key=lambda p: -p["bid"])
    bids = [p["bid"] for p in dear]
    return {
        "n": len(bids),
        "top": sum(bids[:TOP]) / sum(bids),
        "spent": sum(bids),
        "small": sum(b <= SMALL for b in bids),
        "stars": [
            {"name": names.get(p["pid"], p["name"]), "bid": p["bid"], "phase": p.get("phase")} for p in dear[:TOP]
        ],
    }


def path(shares: Sequence[float]) -> str:
    """How a manager's share moved over the drafts: steady, more or less every time, back and forth, or none of them."""
    steps = np.diff(shares)
    if len(steps) < 2:
        return "short"
    if max(shares) - min(shares) <= MOVED:
        return "steady"
    if (steps > 0).all() or (steps < 0).all():
        return "more" if steps[0] > 0 else "less"
    return "swings" if (np.abs(steps) > MOVED).all() else "mixed"


def _mix(picks: Sequence[Row], key: Callable[[Row], str], keys: Sequence[str], weight: str | None) -> list[float]:
    """The share of each of `keys` in a squad, by players or by the money in `weight`."""
    count: Counter[str] = Counter()
    for p in picks:
        count[key(p)] += p[weight] if weight else 1
    return [count[k] / sum(count.values()) for k in keys]


def alike(first: np.ndarray, then: np.ndarray) -> Row:
    """How alike two drafts were (a row per manager), against the league's average in each: {match, chance}."""
    a, b = first - first.mean(axis=0), then - then.mean(axis=0)
    size = float(np.sqrt((a**2).sum() * (b**2).sum()))
    if not size:
        return {"match": 0.0, "chance": 1.0}
    match, rng = float((a * b).sum()) / size, np.random.default_rng(SEED)
    others = np.array([(a[rng.permutation(len(a))] * b).sum() / size for _ in range(SHUFFLES)])
    return {"match": match, "chance": float((np.abs(others) >= abs(match)).mean())}


def _measures(drafts: Sequence[Row]) -> dict[str, Callable[[Sequence[Row]], list[float]]]:
    """{habit: its numbers for one squad}."""
    clubs, spots = sorted({club(d["club"]) for d in drafts}), sorted({d["pos"] for d in drafts})
    return {
        "Clubs they buy from": lambda picks: _mix(picks, lambda p: club(p["club"]), clubs, None),
        "Money by position": lambda picks: _mix(picks, lambda p: p["pos"], spots, "bid"),
        f"Money on their {TOP} dearest": lambda picks: [_squad(picks, {})["top"]],
        f"Players for ${SMALL} or less": lambda picks: [_squad(picks, {})["small"] / len(picks)],
    }


def stability(squads: Mapping[str, Mapping[str, Sequence[Row]]], drafts: Sequence[Row]) -> list[Row]:
    """Each habit with how alike every two drafts were in it, the drafts next to each other first, and whether it
    `comes_back` from every one to the next."""
    seasons = sorted(squads)
    pairs = sorted(combinations(seasons, 2), key=lambda p: (seasons.index(p[1]) - seasons.index(p[0]), p))
    shared = {p: sorted(set(squads[p[0]]) & set(squads[p[1]])) for p in pairs}
    out = []
    for name, of in _measures(drafts).items():

        def table(s: str, who: Sequence[str], of: Callable[[Sequence[Row]], list[float]] = of) -> np.ndarray:
            return np.array([of(squads[s][m]) for m in who])

        told = [
            {"from": a, "to": b, "managers": len(who), **alike(table(a, who), table(b, who))}
            for (a, b), who in shared.items()
            if len(who) >= MIN_SHARED
        ]
        next_to = [(p["match"], p["chance"]) for p in told if (p["from"], p["to"]) in pairwise(seasons)]
        out.append({"habit": name, "pairs": told, "comes_back": links.comes_back(next_to)})
    return out


def _favourites(by_season: Mapping[str, Sequence[Row]]) -> list[Row]:
    """The clubs a manager has gone back to: bought from in the most drafts, then the most players."""
    drafts = {s: {club(p["club"]) for p in picks} for s, picks in by_season.items()}
    players = Counter(club(p["club"]) for picks in by_season.values() for p in picks)
    seen = Counter(c for clubs in drafts.values() for c in clubs)
    best = sorted((c for c in seen if seen[c] > 1), key=lambda c: (-seen[c], -players[c], c))[:FAVOURITES]
    return [{"club": c, "drafts": seen[c], "players": players[c]} for c in best]


def _bought_back(
    by_season: Mapping[str, Sequence[Row]], squads: Mapping[str, Mapping[str, Sequence[Row]]], m: str
) -> Row:
    """How many of his players of the draft before a manager bought again, of those who were sold again."""
    seasons, again, sold = sorted(squads), 0, 0
    for before, now in pairwise(seasons):
        had = {p["pid"] for p in by_season.get(before, [])}
        up = {p["pid"] for picks in squads[now].values() for p in picks}
        again += len(had & {p["pid"] for p in by_season.get(now, [])})
        sold += len(had & up) if m in squads[now] else 0
    return {"again": again, "sold": sold}


def _season(picks: Sequence[Row]) -> Row:
    """What an auction looked like as a whole: how many players it sold, in each phase, and the share for $1."""
    bids, sold = [p["bid"] for p in picks], Counter(p.get("phase") for p in picks)
    return {
        "sold": len(bids),
        "phases": {key: sold[key] for key in auction_stages.TAGS},
        "least": sum(b <= 1 for b in bids) / len(bids),
    }


def _manager(m: str, squads: Mapping[str, Mapping[str, Sequence[Row]]], names: Mapping[str, str]) -> Row:
    mine = {s: held[m] for s, held in squads.items() if m in held}
    squad = {s: _squad(picks, names) for s, picks in mine.items()}
    return {
        "manager": m,
        "drafts": squad,
        "path": path([squad[s]["top"] for s in sorted(squad)]),
        "clubs": _favourites(mine),
        "back": _bought_back(mine, squads, m),
    }


def board(drafts: Sequence[Row], names: Mapping[str, str]) -> Row | None:
    """The auction habits of everybody in the last draft, or None before there are two drafts to compare. `names` are
    the players' short names."""
    seasons = sorted({d["season"] for d in drafts})
    if len(seasons) < 2:
        return None
    squads: dict[str, dict[str, list[Row]]] = {s: {} for s in seasons}
    for d in drafts:
        squads[d["season"]].setdefault(d["manager"], []).append(d)
    rows = [_manager(m, squads, names) for m in sorted(squads[seasons[-1]])]
    return {
        "seasons": seasons,
        "top": TOP,
        "small": SMALL,
        "managers": rows,
        "stability": stability(squads, drafts),
        "auctions": {s: _season([d for d in drafts if d["season"] == s]) for s in seasons},
    }
