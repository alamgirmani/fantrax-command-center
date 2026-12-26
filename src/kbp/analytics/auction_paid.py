"""What the managers would pay for a player, learned from what they have paid.

A theory of what a player should cost kept missing what he did cost: it knew last season's points and the last price,
took everybody below a stand-in for worth nothing, and its prices added up to a seventh less than the room spent. So
this one only asks what the room has gone by. For everybody who could have been bought in the past drafts, bought or
not, it sets the money he fetched (nothing, when nobody wanted him) against:

  step   his rung on the ladder of the draft before, by his projection and last price (auction_going)
  club   what the room had spent on his club in the drafts before: five clubs take most of the money
  top    the most anybody had ever paid for him
  pts    his points a week the season before, and
  ppg    his points a game in it
  pos    his position

The line is fitted to the dollars themselves and not to their logarithm (a Poisson likelihood). A fit to the logarithm
gives the typical price, and since prices run far up and never below $1, typical prices add up to less than the money
there is."""

from collections.abc import Callable, Mapping, Sequence
from typing import Final

import numpy as np
from scipy import optimize

from kbp.records import Row

HOLD: Final = 0.02  # how hard each thing the room goes by is held towards counting for nothing
MOST: Final = 9.0  # the log of a price nobody pays, to keep the search from running off
OPENING: Final = 0.25  # what a sale of the first auction on file counts for: see `opening`
MIN_SOLD: Final = 30  # sales it takes to learn from
SEEN: Final[dict[str, Callable[[Row], float]]] = {  # what the room goes by, as a number
    "step": lambda r: np.log(r["step"]),
    "club": lambda r: np.log1p(r["club"]),
    "top": lambda r: np.log1p(r["top"]),
    "pts": lambda r: r["pts"],
    "ppg": lambda r: r["ppg"],
    "G": lambda r: r["pos"] == "G",
    "D": lambda r: r["pos"] == "D",
    "F": lambda r: r["pos"] == "F",
    "opening": lambda r: r.get("opening", False),
}


def fit(
    x: np.ndarray, paid: np.ndarray, start: np.ndarray, hold: float, say: np.ndarray | None = None
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(middle, scale, beta) of the line whose exponential, times that of `start`, comes nearest to the dollars `paid`,
    each part of it held towards nothing by `hold`. The dollars it gives add up to those paid. `say` is how much each
    of them counts."""
    say = np.ones(len(x)) if say is None else say
    middle, scale, money = x.mean(axis=0), x.std(axis=0) + 1e-9, (paid * say).sum()
    z = np.column_stack([np.ones(len(x)), (x - middle) / scale])

    def off(beta: np.ndarray) -> tuple[float, np.ndarray]:
        line = np.clip(z @ beta + start, -20, MOST)
        said, held = np.exp(line), np.append(0.0, beta[1:])
        return float(((said - paid * line) * say).sum() / money + hold * (held**2).sum() / 2), z.T @ (
            (said - paid) * say
        ) / money + hold * held

    first = np.append(np.log(money / (np.exp(start) * say).sum()), np.zeros(x.shape[1]))
    return middle, scale, optimize.minimize(off, first, jac=True, method="BFGS").x


def says(rows: Sequence[Row]) -> np.ndarray:
    """How much each row counts: all of it, but for the `opening` auction's (OPENING)."""
    return np.array([OPENING if r.get("opening") else 1.0 for r in rows])


def _table(rows: Sequence[Row]) -> np.ndarray:
    return np.array([[float(see(r)) for see in SEEN.values()] for r in rows])


def learn(rows: Sequence[Row]) -> Row | None:
    """The line through everybody who could have been bought {step, club, top, pts, ppg, pos, bid}; None with too few
    sales."""
    if sum(r["bid"] > 0 for r in rows) < MIN_SOLD:
        return None
    middle, scale, beta = fit(
        _table(rows), np.array([r["bid"] for r in rows], float), np.zeros(len(rows)), HOLD, says(rows)
    )
    return {"middle": middle.tolist(), "scale": scale.tolist(), "beta": beta.tolist()}


def prices(rows: Sequence[Row], model: Row) -> list[float]:
    """What the room should pay for each player: never less than $1, nor more than the `most` his position has
    fetched."""
    z = (_table(rows) - np.array(model["middle"])) / np.array(model["scale"])
    beta = np.array(model["beta"])
    said = np.exp(np.clip(beta[0] + z @ beta[1:], -20, MOST))
    return np.clip(said, 1.0, [max(r["most"], 1.0) for r in rows]).tolist()


def opening(
    played: Mapping[str, Row],
    weeks: int,
    picks: Sequence[Row],
    step: Callable[[Mapping[str, float]], Mapping[str, float]],
    clubs: Mapping[str, str],
) -> list[Row]:
    """The players of the first auction on file, to learn from beside the others. No season before it says how the room
    saw them, so the points they went on to give stand in for it (`played`, `weeks` long), and what was spent on the
    rest of their club that day for what the room spends on it. That is hindsight, so it counts for OPENING only, and
    `opening` marks them, for a level of their own. `step` turns their points into rungs."""
    bid, at = {d["pid"]: d["bid"] for d in picks}, {**clubs, **{d["pid"]: d["club"].split("/")[-1] for d in picks}}
    week = {pid: v["pts"] / weeks for pid, v in played.items() if v["gp"] or pid in bid}
    rung, money = step(week), club_money(picks) if picks else {}
    return [
        {
            "pid": pid,
            "pos": played[pid]["pos"],
            "step": rung[pid],
            "club": max(money.get(at.get(pid, ""), 0.0) - bid.get(pid, 0.0), 0.0),
            "top": 0.0,
            "most": float("inf"),
            "pts": points,
            "ppg": played[pid]["pts"] / played[pid]["gp"] if played[pid]["gp"] else 0.0,
            "bid": bid.get(pid, 0.0),
            "opening": True,
        }
        for pid, points in week.items()
    ]


def club_money(drafts: Sequence[Row]) -> dict[str, float]:
    """What the room spent on each club in an average draft."""
    seasons, out = {d["season"] for d in drafts}, dict[str, float]()
    for d in drafts:
        club = d["club"].split("/")[-1]
        out[club] = out.get(club, 0.0) + d["bid"] / len(seasons)
    return out


def _most(drafts: Sequence[Row], key: str) -> dict[str, float]:
    """The most ever paid, by player or by position."""
    out: dict[str, float] = {}
    for d in drafts:
        out[d[key]] = max(out.get(d[key], 0.0), d["bid"])
    return out


def known(last: Mapping[str, Row], weeks: int, drafts: Sequence[Row], clubs: Mapping[str, str]) -> dict[str, Row]:
    """{pid: {club, top, most, pts, ppg}} before an auction: from the season before it (`last`, `weeks` long), the
    `drafts` before it and the club each player is at by then. `most` is the most anybody in his position has
    fetched."""
    money, top, most = club_money(drafts), _most(drafts, "pid"), _most(drafts, "pos")
    return {
        pid: {
            "club": money.get(clubs.get(pid, ""), 0.0),
            "top": top.get(pid, 0.0),
            "most": most.get(v["pos"], float("inf")),
            "pts": v["pts"] / weeks,
            "ppg": v["pts"] / v["gp"] if v["gp"] else 0.0,
        }
        for pid, v in last.items()
    }
