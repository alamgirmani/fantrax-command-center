"""The words on the player forecast: whom to expect less from, who is underrated and who is steady.

  less        two of three signs say his points will drop (kbp.analytics.outlook)
  underrated  the fifth with the least luck, whose points without the bad luck beat a free player's, and who is free now
              or cost CHEAP or less at the auction: somebody to be had for less than he should give
  steady      the fifth whose weeks lie closest together for the points they give, and who gives a free player's or more

Goalkeepers have no shots to go by and get no label. Each word is tested on every build."""

from collections.abc import Mapping, Sequence
from typing import Any, Final

import numpy as np

from kbp.analytics import outlook
from kbp.analytics.player_rates import Past, Weeks
from kbp.analytics.stat_signals import Lines
from kbp.records import Row

HALF_GP: Final = 4  # games in each half of this season for the test of the steady ones
CHEAP: Final = 25  # dollars at the auction that still make a player a bargain
LABELS: Final = {  # key: (the word, what it means)
    "less": ("Expect less", "two of three signs say his points will drop"),
    "underrated": ("Underrated", "fewer goals and assists than his chances usually bring, and free or bought cheaply"),
    "steady": ("Steady", "his weeks lie close together for the points he gives"),
}


def swings(points: Mapping[str, Sequence[float]]) -> dict[str, float]:
    """{pid: how far his weeks lie apart, beyond what is usual for the points he gives}: who scores more also swings
    more. `points` are those of the weeks he played."""
    told = {p: (float(np.mean(v)), float(np.std(v, ddof=1))) for p, v in points.items()}
    if len(told) < 3:
        return {}
    level, apart = np.array(list(told.values())).T
    return dict(zip(told, (apart - np.polyval(np.polyfit(level, apart, 1), level)).tolist(), strict=True))


def _weeks(w: Weeks, least: int, first: int, last: int) -> dict[str, list[float]]:
    """{pid: his points in each week he played from week `first` to `last`}, for outfielders with `least` of them."""
    span = slice(first - 1, last)
    own = {p: w.points[i, span][w.played[i, span] > 0].tolist() for i, p in enumerate(w.pids) if w.pos[i] != "G"}
    return {p: v for p, v in own.items() if len(v) >= least}


def still_steady(w: Weeks) -> float | None:
    """Of the players steadiest to the middle of the season, the share who were steadier than the middle player after
    it (half, if it meant nothing); None before there are enough."""
    half = w.last // 2
    one, two = (swings(_weeks(w, HALF_GP, *span)) for span in ((1, half), (half + 1, w.last)))
    calm, _wild = outlook.ends({p: v for p, v in one.items() if p in two})
    if len(calm) < HALF_GP:
        return None
    middle = float(np.median(list(two.values())))
    return float(np.mean([two[p] < middle for p in sorted(calm)]))


def labelled(board: Row, w: Weeks, told: Mapping[str, Row], costs: Mapping[str, float]) -> list[Row]:
    """The board's players with their `labels`, and `why` for whoever shows a sign of less to come."""
    calm, _wild = outlook.ends(swings(_weeks(w, outlook.MIN_GP, 1, w.last)))
    out = []
    for r in board["players"]:
        p, bar = r["pid"], board["free"].get(r["pos"], {"week": 0.0})["week"]
        mine = told.get(p, {"less": [], "word": None, "luck": 0.0})
        to_be_had = r["owner"] == "wire" or costs.get(p, 0.0) <= CHEAP
        given = {
            "less": mine["word"] == "less",
            "underrated": mine["word"] == "unlucky" and to_be_had and (r["ppg"] - mine["luck"]) * r["plays"] > bar,
            "steady": p in calm and r["week"] >= bar,
        }
        out.append({**r, "labels": [k for k in LABELS if given[k]], "why": [outlook.SIGNS[k] for k in mine["less"]]})
    return out


def board(
    forecast: Row | None,
    w: Weeks,
    weekly: Sequence[Lines],
    past: Past,
    before: tuple[Mapping[str, float], Row | None],
    costs: Mapping[str, float],
    rules: Mapping[str, Any],
) -> Row | None:
    """The player forecast with a label on whoever earns one. `weekly` is this season's totals after each gameweek,
    `before` what the finished seasons say (each player's level, the fit of stat_signals), and `costs` what each player
    went for at this season's auction."""
    if forecast is None:
        return None
    levels, model = before
    told = outlook.signs(weekly[-1], levels, model, rules)
    return {
        **forecast,
        "players": labelled(forecast, w, told, costs),
        "labels": {k: {"name": name, "says": says} for k, (name, says) in LABELS.items()},
        "less": sorted(p for p, r in told.items() if r["word"] == "less"),  # listed in the forecast or not
        "outlook_tested": outlook.tested(weekly, w, past, levels, model, rules),
        "steady_tested": still_steady(w),
        "cheap": CHEAP,
    }
