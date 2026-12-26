"""Who has been lucky, who is underrated and who is steady: three words on the player forecast, each put to the test.

**Luck** is points a game from goals and assists beyond what a player's shots on target and key passes usually bring at
his position. It hardly ever comes again: of players with the same points, the luckier ones went on to give less, by
about the luck they had had. So points without the luck say better what to expect.

  lucky       the fifth with the most luck
  underrated  the fifth with the least, whose points without the bad luck beat a free player's, and who is free now or
              cost CHEAP or less at the auction: somebody to be had for less than he should give
  steady      the fifth whose weeks lie closest together for the points they give, and who gives a free player's or more

Goalkeepers have no shots to go by and get no label. `tested` labels players as they stood earlier, after each finished
season and at the middle of this one, and looks at what came next."""

from collections.abc import Collection, Mapping, Sequence
from itertools import pairwise
from typing import Any, Final

import numpy as np

from kbp.analytics.stat_signals import Lines
from kbp.domain.rules import stat_weight
from kbp.records import Row

FIFTH: Final = 0.2  # the share of players at either end that gets a label
MIN_GP: Final = 6  # games before a player is labelled
FULL_GP: Final = 12  # games in a finished season before he is tested on
HALF_GP: Final = 4  # games in each half of this season for the test
CHEAP: Final = 25  # dollars at the auction that still make a player a bargain
LABELS: Final = {
    "lucky": "goals and assists beyond what his chances usually bring; expect fewer points",
    "underrated": "fewer goals and assists than his chances usually bring, and free or bought cheaply; expect more",
    "steady": "his weeks lie close together for the points he gives",
}
MADE_FROM: Final = (("G", "SOT"), ("AT", "KP"))  # what counts, and the chances it comes from


def _beyond(mine: Lines, pos: str, rules: Mapping[str, Any]) -> dict[str, float]:
    """{pid: points a game beyond what his chances bring} for the players of one position."""
    out = dict.fromkeys(mine, 0.0)
    for made, chance in MADE_FROM:
        usual = sum(r[made] for r in mine.values()) / max(sum(r[chance] for r in mine.values()), 1)
        for p, r in mine.items():
            out[p] += stat_weight(rules, pos, made) * (r[made] - usual * r[chance]) / r["gp"]
    return out


def luck(players: Lines, rules: Mapping[str, Any], least: float) -> dict[str, float]:
    """{pid: points a game from luck} for outfielders with `least` games."""
    out: dict[str, float] = {}
    for pos in "DMF":
        out |= _beyond({p: r for p, r in players.items() if r["pos"] == pos and r["gp"] >= least}, pos, rules)
    return out


def _ends(values: Mapping[str, float]) -> tuple[set[str], set[str]]:
    """(the lowest FIFTH, the highest)."""
    if not values:
        return set(), set()
    low, high = np.quantile(list(values.values()), [FIFTH, 1 - FIFTH])
    return {p for p, v in values.items() if v <= low}, {p for p, v in values.items() if v >= high}


def swings(points: Mapping[str, Sequence[float]]) -> dict[str, float]:
    """{pid: how far his weeks lie apart, beyond what is usual for the points he gives}: who scores more also swings
    more. `points` are those of the weeks he played."""
    told = {p: (float(np.mean(v)), float(np.std(v, ddof=1))) for p, v in points.items()}
    if len(told) < 3:
        return {}
    level, apart = np.array(list(told.values())).T
    return dict(zip(told, (apart - np.polyval(np.polyfit(level, apart, 1), level)).tolist(), strict=True))


def _weeks(weekly: Sequence[Lines], least: int, first: int, last: int) -> dict[str, list[float]]:
    """{pid: his points in each week he played from week `first` to `last`}, for outfielders with `least` of them."""
    out: dict[str, list[float]] = {}
    for before, now in zip([{}, *weekly][first - 1 : last], weekly[first - 1 : last], strict=True):
        for pid, r in now.items():
            was = before.get(pid, {"gp": 0.0, "pts": 0.0})
            if r["pos"] != "G" and r["gp"] > was["gp"]:
                out.setdefault(pid, []).append(r["pts"] - was["pts"])
    return {p: v for p, v in out.items() if len(v) >= least}


def _rest(first: Lines, last: Lines) -> dict[str, dict[str, Any]]:
    """What each player added after `first`."""
    none = {"pts": 0.0, "gp": 0.0}
    return {p: {k: r[k] - first.get(p, none)[k] for k in none} for p, r in last.items()}


def _turn(name: str, before: Lines, after: Lines, rules: Mapping[str, Any], least: tuple[int, int]) -> Row | None:
    """How the points a game of the luckiest and unluckiest fifth, and of everybody, changed from one stretch to the
    next: a season with other scoring moves everybody."""
    had = {p: v for p, v in luck(before, rules, least[0]).items() if after.get(p, {"gp": 0})["gp"] >= least[1]}
    low, high = _ends(had)
    if len(had) < 30:
        return None

    def change(who: Collection[str]) -> float:
        return float(
            np.mean([after[p]["pts"] / after[p]["gp"] - before[p]["pts"] / before[p]["gp"] for p in sorted(who)])
        )

    return {"name": name, "players": len(had), "lucky": change(high), "unlucky": change(low), "everybody": change(had)}


def _still_steady(weekly: Sequence[Lines], half: int) -> float | None:
    """Of the players steadiest up to week `half`, the share who were steadier than the middle player after it."""
    one, two = (swings(_weeks(weekly, HALF_GP, *span)) for span in ((1, half), (half + 1, len(weekly))))
    calm, _wild = _ends({p: v for p, v in one.items() if p in two})
    if len(calm) < HALF_GP:
        return None
    middle = float(np.median(list(two.values())))
    return float(np.mean([two[p] < middle for p in sorted(calm)]))


def tested(past: Sequence[tuple[str, Lines]], season: str, weekly: Sequence[Lines], rules: Mapping[str, Any]) -> Row:
    """`luck`: each stretch and the next. `steady`: of the players steadiest to the middle of the season, the share who
    were steadier than the middle player after it (half, if it meant nothing); None before there are enough."""
    half = len(weekly) // 2
    turns = [
        _turn(f"{a} to {b}", before, after, rules, (FULL_GP, MIN_GP))
        for (a, before), (b, after) in pairwise([*past, (season, weekly[-1])])
    ]
    if half:
        now = f"GW1-{half} to GW{half + 1}-{len(weekly)}"
        turns.append(_turn(now, weekly[half - 1], _rest(weekly[half - 1], weekly[-1]), rules, (HALF_GP, HALF_GP)))
    return {"luck": [t for t in turns if t], "steady": _still_steady(weekly, half)}


def labelled(board: Row, weekly: Sequence[Lines], costs: Mapping[str, float], rules: Mapping[str, Any]) -> list[Row]:
    """The board's players with their `luck`, their points a game without it (`fair`) and their `labels`."""
    had = luck(weekly[-1], rules, MIN_GP)
    unlucky, lucky = _ends(had)
    calm, _wild = _ends(swings(_weeks(weekly, MIN_GP, 1, len(weekly))))
    out = []
    for r in board["players"]:
        p, bar = r["pid"], board["free"].get(r["pos"], {"week": 0.0})["week"]
        fair = r["ppg"] - had.get(p, 0.0)
        to_be_had = r["owner"] == "wire" or costs.get(p, 0.0) <= CHEAP
        given = {
            "lucky": p in lucky,
            "underrated": p in unlucky and to_be_had and fair * r["plays"] > bar,
            "steady": p in calm and r["week"] >= bar,
        }
        out.append({**r, "luck": had.get(p), "fair": fair, "labels": [k for k in LABELS if given[k]]})
    return out


def board(
    forecast: Row | None,
    weekly: Sequence[Lines],
    past: Sequence[tuple[str, Lines]],
    season: str,
    costs: Mapping[str, float],
    rules: Mapping[str, Any],
) -> Row | None:
    """The player forecast with a label on whoever earns one. `weekly` is this season's totals after each gameweek,
    `past` the finished seasons, oldest first, and `costs` what each player went for at this season's auction."""
    if forecast is None:
        return None
    return {
        **forecast,
        "players": labelled(forecast, weekly, costs, rules),
        "labels": LABELS,
        "lucky": sorted(_ends(luck(weekly[-1], rules, MIN_GP))[1]),  # of everybody, listed in the forecast or not
        "labels_tested": tested(past, season, weekly, rules),
        "cheap": CHEAP,
    }
