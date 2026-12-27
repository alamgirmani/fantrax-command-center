"""What became of the squads after the auction: how many of the players each manager bought were still theirs at the end
of the season, what those gave, what the ones let go gave, and what the players picked up in their place gave.

An auction is the start and not the end. Points a week are a player's season over all its weeks, whoever owned him at
the time: no past export says who had him in which week. So a player let go early for a poor start counts with his whole
season, and one picked up late does too. The season still going is taken as it stands today."""

from collections.abc import Mapping, Sequence
from itertools import pairwise

import numpy as np
from scipy import stats

from kbp.analytics import links
from kbp.records import Row

MIN_SHARED = 5  # managers two seasons must share to be compared


def _average(pids: Sequence[str], weekly: Mapping[str, float]) -> float | None:
    return float(np.mean([weekly.get(p, 0.0) for p in pids])) if pids else None


def _season(m: str, picks: Sequence[Row], owners: Mapping[str, str], weekly: Mapping[str, float], claims: int) -> Row:
    mine = {d["pid"]: d["bid"] for d in picks if d["manager"] == m}
    held = {p for p, o in owners.items() if o == m}
    kept, gone, later = sorted(mine.keys() & held), sorted(mine.keys() - held), sorted(held - mine.keys())
    return {
        "bought": len(mine),
        "kept": len(kept),
        "share": len(kept) / len(mine),
        "money": sum(mine[p] for p in kept) / sum(mine.values()),
        "stayed": _average(kept, weekly),
        "gone": _average(gone, weekly),
        "later": _average(later, weekly),
        "claims": claims,
    }


def _squads(
    picks: Sequence[Row], owners: Mapping[str, str], weekly: Mapping[str, float], claims: Mapping[str, int]
) -> dict[str, Row]:
    """{manager: his season} for everybody who bought in one draft."""
    return {m: _season(m, picks, owners, weekly, claims.get(m, 0)) for m in sorted({d["manager"] for d in picks})}


def _match(pairs: Sequence[tuple[float, float]]) -> Row:
    """How alike two rankings are, and how often luck alone makes them so; both None with too few to compare."""
    if len(pairs) < MIN_SHARED:
        return {"match": None, "chance": None}
    a, b = zip(*pairs, strict=True)
    return {"match": float(stats.spearmanr(a, b).statistic), "chance": links.chance(a, b)}


type Told = Mapping[str, Mapping[str, Row]]  # {season: {manager: his season}}


def _again(told: Told) -> list[Row]:
    """Whether the same managers kept their players from one season to the next."""

    def alike(a: str, b: str) -> Row:
        return _match([(told[a][m]["share"], told[b][m]["share"]) for m in told[a] if m in told[b]])

    return [{"from": a, "to": b, **alike(a, b)} for a, b in pairwise(told)]


def _pays(told: Told, averages: Mapping[str, Mapping[str, float]]) -> dict[str, Row]:
    """Whether keeping players went with a better team average, season by season."""
    return {
        s: _match([(r["share"], averages[s][m]) for m, r in mine.items() if m in averages.get(s, {})])
        for s, mine in told.items()
    }


def _clearly(pays: Sequence[Row]) -> str | None:
    """Whether those who kept more scored "less" or "more" in every season, each time beyond luck; None if not."""
    if any(p["chance"] is None or p["chance"] > links.SURE for p in pays):
        return None
    ways = {"less" if p["match"] < 0 else "more" for p in pays}
    return ways.pop() if len(ways) == 1 else None


def _usually(row: Row) -> float:
    """The share of the players a manager bought that they still had at the end, on average."""
    return float(np.mean([d["share"] for d in row["by"].values()]))


def _league(squads: Mapping[str, Row]) -> dict[str, int]:
    return {k: sum(r[k] for r in squads.values()) for k in ("kept", "bought")}


def _rows(told: Told) -> list[Row]:
    """Everybody in the last draft, season by season, those who keep the most first."""
    rows = [{"manager": m, "by": {s: mine[m] for s, mine in told.items() if m in mine}} for m in told[max(told)]]
    return sorted(rows, key=_usually, reverse=True)


def board(
    drafts: Sequence[Row],
    owners: Mapping[str, Mapping[str, str]],
    weekly: Mapping[str, Mapping[str, float]],
    claims: Mapping[str, Mapping[str, int]],
    averages: Mapping[str, Mapping[str, float]],
) -> Row | None:
    """{seasons, managers, league, again, pays}: every manager of the last draft season by season, those who keep the
    most first, with `_again` and `_pays` as rank correlations. All inputs by {season: {...}}; None without a season
    that says who owned whom."""
    seasons = sorted(s for s in {d["season"] for d in drafts} if owners.get(s))
    told = {
        s: _squads([d for d in drafts if d["season"] == s], owners[s], weekly[s], claims.get(s, {})) for s in seasons
    }
    if not told:
        return None
    again, pays = _again(told), _pays(told, averages)
    return {
        "seasons": seasons,
        "managers": _rows(told),
        "again": again,
        "comes_back": links.comes_back([(a["match"], a["chance"]) for a in again]),
        "pays": pays,
        "pays_clearly": _clearly(list(pays.values())),
        "league": {s: _league(mine) for s, mine in told.items()},
    }
