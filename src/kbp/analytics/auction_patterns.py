"""What moves a price and what moves the points that follow, over every auction on file.

Of what was known on the day, last season, the one before, and what he cost last time (`moves`): each is counted with
the other two held still, so 0 says it adds nothing. Something that moves the price and not the points is what the
room overpays for."""

from collections.abc import Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp import season_name
from kbp.analytics import auction_base, auction_grades
from kbp.analytics.auction_given import Given, Played
from kbp.records import Row

MIN_BUYS: Final = 30


def _seasons(given: Given) -> dict[str, Played]:
    return {p.season: p for p in (*given.earlier[-1:], *given.lines)}


def _week(played: Played | None, pid: str, free: float) -> float | None:
    """His points a week with missed weeks filled; None without a game."""
    line = played.players.get(pid) if played else None
    if played is None or line is None or not line["gp"]:
        return None
    share = line["gp"] / played.weeks
    return auction_grades.filled(line["pts"] / played.weeks, share, free)


def buys(base: auction_base.Base, given: Given) -> list[Row]:
    """Every buy of a player who had played the season before: {season, bid, was, older, last, gave}."""
    seasons, came = _seasons(given), auction_base.came(base, given.drafts)
    drafts = [d for d in given.drafts if d["season"] in came]
    gave = [came[d["season"]].get(d["pid"], base.stand_in) for d in drafts]
    paid = {(d["season"], d["pid"]): d["bid"] for d in given.drafts}
    out = []
    for d, got in zip(drafts, gave, strict=True):
        last = season_name.before(d["season"])
        if (was := _week(seasons.get(last), d["pid"], base.stand_in)) is None:
            continue
        older = _week(seasons.get(season_name.before(last)), d["pid"], base.stand_in)
        out.append(
            {
                "season": d["season"],
                "bid": d["bid"],
                "was": was,
                "older": older,
                "last": paid.get((last, d["pid"]), 0.0),
                "gave": got,
            }
        )
    return out


def _levelled(values: Sequence[float], seasons: np.ndarray) -> np.ndarray:
    """In spreads from the average of the auction each belongs to."""
    out = np.array(values, float)
    for s in np.unique(seasons):
        mine = out[seasons == s]
        out[seasons == s] = (mine - mine.mean()) / (mine.std() or 1.0)
    return out


def _goes_with(known: Sequence[Sequence[float]], what: Sequence[float], seasons: np.ndarray) -> list[float]:
    """How much each of `known` goes with `what`, the others held still, in spreads."""
    x = np.column_stack([_levelled(values, seasons) for values in known])
    return np.linalg.lstsq(x, _levelled(what, seasons), rcond=None)[0].tolist()


def moves(bought: Sequence[Row]) -> list[Row]:
    """[{name, price, points}]: how much last season, the one before and the last price each go with what was paid and
    with what then came. Only buys with two seasons before them, and every auction by its own average."""
    kept = pd.DataFrame([b for b in bought if b["older"] is not None])
    if len(kept) < MIN_BUYS:
        return []
    seasons = kept.season.to_numpy()
    known = [kept.was.tolist(), kept.older.tolist(), np.log1p(kept["last"]).tolist()]
    price = _goes_with(known, np.log(kept.bid).tolist(), seasons)
    points = _goes_with(known, kept.gave.tolist(), seasons)
    names = ("Last season's points", "The season before that", "What he cost last time")
    return [{"name": n, "price": p, "points": q} for n, p, q in zip(names, price, points, strict=True)]


def board(base: auction_base.Base | None, given: Given) -> Row:
    """The moves, empty without prices."""
    return {"moves": moves(buys(base, given)) if base else []}
