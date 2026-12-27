"""What the room pays: the expected price of a player, from what the bidders could see.

It is fitted on every draft that has a season before it: the player's worth on the season before's points, what he cost
in that draft, and his position. Two fits, because the league's bids span $1 to $500: a log one for the cheap end and a
linear one for anyone it puts above SWITCH dollars (the log fit pulls star prices far too low)."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics import (
    auction_worth,
)
from kbp.analytics.auction_worth import Points
from kbp.records import Row

SWITCH: Final = 40.0  # expected prices above this use the linear fit
FLOP: Final = 40  # a price at or over this, for a season worth nothing, makes a player a flop


def _features(prev_worth: np.ndarray, last_price: np.ndarray, pos: Sequence[str], log: bool) -> np.ndarray:
    f = np.log1p if log else (lambda x: x)
    dummies = [np.array([p == q for p in pos], float) for q in ("D", "F", "G")]
    return np.column_stack([np.ones(len(pos)), f(prev_worth), f(last_price), *dummies])


def fit_market(examples: Sequence[Row]) -> Row:
    """The two price fits from bought players with a season before them, each {prev_worth, last_price, pos, bid}."""
    w = np.array([e["prev_worth"] for e in examples], float)
    p = np.array([e["last_price"] for e in examples], float)
    pos = [e["pos"] for e in examples]
    bid = np.array([e["bid"] for e in examples], float)
    log_beta = np.linalg.lstsq(_features(w, p, pos, log=True), np.log1p(bid), rcond=None)[0]
    lin_beta = np.linalg.lstsq(_features(w, p, pos, log=False), bid, rcond=None)[0]
    pred = expected({"log": log_beta.tolist(), "lin": lin_beta.tolist()}, w, p, pos)

    def rank(x: np.ndarray) -> np.ndarray:
        return np.argsort(np.argsort(x))

    return {
        "log": log_beta.tolist(),
        "lin": lin_beta.tolist(),
        "examples": len(examples),
        "typical_miss": round(float(np.median(np.abs(pred - bid))), 1),
        "rank_corr": round(float(np.corrcoef(rank(pred), rank(bid))[0, 1]), 2),
    }


def expected(fit: Row, prev_worth: np.ndarray, last_price: np.ndarray, pos: Sequence[str]) -> np.ndarray:
    """Expected prices: the log fit, or the linear fit wherever it says more than SWITCH; never below $1."""
    log = np.expm1(_features(prev_worth, last_price, pos, log=True) @ np.array(fit["log"]))
    lin = _features(prev_worth, last_price, pos, log=False) @ np.array(fit["lin"])
    return np.maximum(1.0, np.round(np.where(lin >= SWITCH, lin, log)))


def known_before(
    drafts: Sequence[Row], seasons: Mapping[str, Points], season: str, teams: int
) -> tuple[dict[str, float], dict[str, float]] | None:
    """What the bidders of `season` could see: ({pid: worth the season before}, {pid: price in the draft before}), or
    None without a season before it or a draft to share its money."""
    earlier = [s for s in seasons if s < season]
    picks = auction_worth.drafted(drafts, season)
    if not earlier or not picks:
        return None
    prev = max(earlier)
    return auction_worth.worth(seasons[prev], teams, auction_worth.money(picks))[0], {
        d["pid"]: d["bid"] for d in auction_worth.drafted(drafts, prev)
    }


def examples(drafts: Sequence[Row], seasons: Mapping[str, Points], teams: int) -> list[Row]:
    """Every bought player of a draft with a season before it, with what the bidders could see."""
    out = []
    for s in sorted(seasons):
        if known := known_before(drafts, seasons, s, teams):
            value, price = known
            out += [
                {
                    "season": s,
                    "prev_worth": value.get(d["pid"], 0.0),
                    "last_price": price.get(d["pid"], 0.0),
                    "pos": d["pos"],
                    "bid": d["bid"],
                }
                for d in auction_worth.drafted(drafts, s)
            ]
    return out


def seen(live: Mapping[str, Row], current: Mapping[str, Row], teams: int, money: float, weeks: int) -> dict[str, float]:
    """Each player's worth on what the bidders will see: this season's points so far plus the projection's rate over
    the `weeks` left."""
    final = {
        pid: (p["pos"], current.get(pid, {}).get("pts", 0.0) + p["ppg"] * p["avail"] * weeks) for pid, p in live.items()
    }
    return auction_worth.worth(final, teams, money)[0]


def flopped(last_price: float, prev_worth: float) -> bool:
    """Whether a player cost real money at the last auction and was worth nothing: the room may drop him."""
    return bool(last_price >= FLOP and prev_worth <= 0)
