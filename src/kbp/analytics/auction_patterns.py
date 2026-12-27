"""What the room has paid for that did not come back in points, over every auction on file.

Each buy is set against what its price usually brings, a week, above a free player of his position (auction_base.came).
`GROUPS` are kinds of buys that could be told apart on the day. One that has beaten its price in fewer than POOR of the
cases, FEW of them at least, is a warning beside such a player in the next auction (`warnings`), never a ban, and not
beside one who has beaten his own price every time.

`moves` asks what goes with a price and what goes with the points that follow, of what was known on the day: last
season, the one before, and what he cost last time. Each is counted with the other two held still, so 0 says it
adds nothing.

A position is the one in the season's stats, which put whoever can play in midfield and attack in midfield. The draft
file calls most of them forwards, and they have done as well as any midfielder: it is the ones who can only play up
front that have not."""

from collections.abc import Callable, Mapping, Sequence
from typing import Final

import numpy as np
import pandas as pd

from kbp import season_name
from kbp.analytics import auction_base, auction_curves, auction_grades
from kbp.analytics.auction_given import Given, Played
from kbp.records import Row

DEAR: Final = 60  # dollars from which a buy is dear
HALF: Final = 0.5  # the share of last season under which a player missed too much of it
POOR: Final = 1 / 3
FEW: Final = 8
MIN_BUYS: Final = 30
GROUPS: Final[dict[str, tuple[str, Callable[[Row], bool]]]] = {
    "forward": (
        f"Forwards who cannot play in midfield, ${DEAR} or more",
        lambda b: b["pos"] == "F" and b["bid"] >= DEAR,
    ),
    "midfielder": (f"Midfielders, ${DEAR} or more", lambda b: b["pos"] == "M" and b["bid"] >= DEAR),
    "absent": (
        f"Played under half of last season, ${DEAR} or more",
        lambda b: b["share"] < HALF and b["bid"] >= DEAR,
    ),
    "present": (
        f"Played half of last season or more, ${DEAR} or more",
        lambda b: b["share"] >= HALF and b["bid"] >= DEAR,
    ),
}


def _seasons(given: Given) -> dict[str, Played]:
    return {p.season: p for p in (*([given.prelude] if given.prelude else []), *given.lines)}


def _week(played: Played | None, pid: str, free: float) -> tuple[float, float] | None:
    """(his points a week with missed weeks filled, the share of the season he played); None without a game."""
    line = played.players.get(pid) if played else None
    if played is None or line is None or not line["gp"]:
        return None
    share = line["gp"] / played.weeks
    return auction_grades.filled(line["pts"] / played.weeks, share, free), share


def buys(base: auction_base.Base, given: Given) -> list[Row]:
    """Every buy of a player who had played the season before: {season, pos, bid, share, was, older, last, over}."""
    seasons, came = _seasons(given), auction_base.came(base, given.drafts)
    drafts = [d for d in given.drafts if d["season"] in came]
    gave = [came[d["season"]].get(d["pid"], base.stand_in) for d in drafts]
    rate = auction_curves.rate([d["bid"] for d in drafts], gave)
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
                "pos": seasons[d["season"]].players.get(d["pid"], d)["pos"],
                "was": was[0],
                "share": was[1],
                "older": older[0] if older else None,
                "last": paid.get((last, d["pid"]), 0.0),
                "gave": got,
                "over": got - auction_curves.usually(rate, d["bid"]),
            }
        )
    return out


def _average(rows: Sequence[Row]) -> float | None:
    return float(np.mean([b["over"] for b in rows])) if rows else None


def groups(bought: Sequence[Row]) -> list[Row]:
    """How each of GROUPS has done against its price, in all and auction by auction, the latest first."""
    seasons, out = sorted({b["season"] for b in bought}, reverse=True), []
    for key, (name, belongs) in GROUPS.items():
        if mine := [b for b in bought if belongs(b)]:
            by = [{"season": s, "over": _average([b for b in mine if b["season"] == s])} for s in seasons]
            beat = float(np.mean([b["over"] >= 0 for b in mine]))
            out.append({"key": key, "name": name, "n": len(mine), "beat": beat, "over": _average(mine), "by": by})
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


def warnings(told: Sequence[Row], players: Mapping[str, Row]) -> dict[str, list[str]]:
    """{pid: what kinds of buys like him have done}, for `players` {pid: {pos, bid, share, proven}} at the price they
    should start from."""
    poor = [g for g in told if g["n"] >= FEW and g["beat"] < POOR]
    out = {}
    for pid, p in players.items():
        said = [
            f"{g['name'][0].lower()}{g['name'][1:]}: {g['beat']:.0%} of {g['n']} past buys beat their price"
            for g in poor
            if not p["proven"] and GROUPS[g["key"]][1](p)
        ]
        if said:
            out[pid] = said
    return out


def board(base: auction_base.Base | None, given: Given) -> Row:
    """The groups and the moves, empty without prices."""
    bought = buys(base, given) if base else []
    return {"groups": groups(bought), "moves": moves(bought) if bought else []}
