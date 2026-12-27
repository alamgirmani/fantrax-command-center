"""Why players cost what they did: each auction's prices against what the players had done the season before, and
against what they went on to give.

An auction looks forward, but the room can only go by what it has seen. `follows` is how closely prices followed last
season's points a game; `price_told` and `points_told` how well the price and last season's points each told what the
player then gave (rank correlations: 1 the same order, 0 no link). A player new to the league has no season to go by.

The season before the first auction (`auction_given.Given.earlier`) is what that auction's players are judged by."""

from collections.abc import Sequence
from typing import Final

from scipy import stats

from kbp import season_name
from kbp.analytics.auction_given import Played
from kbp.records import Row

MIN_BUYS: Final = 10


def _game(line: Row | None) -> float | None:
    """His points a game, None without a game."""
    return line["pts"] / line["gp"] if line and line["gp"] else None


def _known(picks: Sequence[Row], before: Played, after: Played) -> list[Row]:
    """The players bought who had a season before: what they cost, what they had done and what they then gave."""
    return [
        {
            "bid": d["bid"],
            "was": was,
            "before": before.players[d["pid"]]["pts"],
            "points": (after.players.get(d["pid"]) or {"pts": 0.0})["pts"],
        }
        for d in picks
        if (was := _game(before.players.get(d["pid"]))) is not None
    ]


def _same_order(rows: Sequence[Row], one: str, other: str) -> float:
    return float(stats.spearmanr([r[one] for r in rows], [r[other] for r in rows])[0])


def _auction(picks: Sequence[Row], before: Played, after: Played) -> Row | None:
    rows = _known(picks, before, after)
    if len(rows) < MIN_BUYS:
        return None
    known = {d["pid"] for d in picks if _game(before.players.get(d["pid"])) is not None}
    new = [d["bid"] for d in picks if d["pid"] not in known]
    return {
        "season": after.season,
        "by": before.season,
        "known": len(rows),
        "follows": _same_order(rows, "bid", "was"),
        "price_told": _same_order(rows, "bid", "points"),
        "points_told": _same_order(rows, "before", "points"),
        "new": len(new),
        "new_money": float(sum(new)),
    }


def _by_season(drafts: Sequence[Row]) -> dict[str, list[Row]]:
    """{season: its buys}, the latest first."""
    return {s: [d for d in drafts if d["season"] == s] for s in sorted({d["season"] for d in drafts}, reverse=True)}


def board(drafts: Sequence[Row], lines: Sequence[Played]) -> Row | None:
    """Every auction with a season before it among `lines`, the latest first; None without one."""
    played = {p.season: p for p in lines}
    out = []
    for season, picks in _by_season(drafts).items():
        before, after = played.get(season_name.before(season)), played.get(season)
        if before and after:
            out.append(_auction(picks, before, after))
    told = [a for a in out if a]
    better = sum(a["points_told"] > a["price_told"] for a in told)
    return {"auctions": told, "better": better} if told else None
