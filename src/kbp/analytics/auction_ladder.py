"""The price ladder of every player: the colour he has at each price, from the best to buying him at your own risk.

No player is good or bad value by himself, only at a price. Two questions set the price at which his colour changes:

  is he worth the points?   The chance that he gives more points a week than the money usually buys (the curve through
                            every past buy, auction_curves.rate). What to expect of him comes from his `record` (what he
                            gave a week last season, the weeks he missed filled by a free player), how much of it was
                            luck with goals and assists (kbp.analytics.outlook), which does not come again, his
                            position and the price. The record told better than a projection of several seasons, on
                            auctions new to both: what a player was two years ago moves the room and not his points.
                            The price still tells something the record does not, so a dear player is expected to give a
                            little more.
  need he cost that much?   How far the price is over his fair one, in dollars by price tier (auction_going.overs):
                            most players can be had for about that, so a long way over is a poor buy even of a good one.

Both are learned from everybody who could have been bought, not only those who were, and the more games a player has on
file the further he may land from what is expected of him: somebody who hardly plays seldom surprises. A player with no
games on file has no ladder (auction_facts.unknown_buys).

The worse answer is the colour. Epic is kept for the few: a player likely to give a star's season, or one who has beaten
his price every time, for as long as he is an even bet, and anybody whose chance is GREAT. A player who was `low`
(auction_grades) three seasons running is at your risk at any price. `tested` colours the buys of
each past draft at the price paid, knowing the other drafts only."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy import optimize, stats

from kbp.analytics import auction_curves, auction_going, auction_grades
from kbp.analytics.projection import PAST_WEEKS
from kbp.records import Row

LEVELS: Final = {  # the colours from the best down, and the word each goes with
    "epic": "Epic find",
    "right": "Right price",
    "doubt": "Small doubt",
    "warning": "Warning",
    "risk": "At your risk",
}
GOOD: Final = ("epic", "right")
CHANCES: Final = (0.45, 0.35, 0.25)  # the least chance of beating the price for right, doubt and warning
GREAT: Final = 0.8  # the chance that makes anybody an epic find
STAR: Final = (
    0.5  # the chance of a star's season (auction_curves.STAR points a week) that makes a player one of the few
)
SHARES: Final = (25, 50, 90)  # past overpays that stayed within the limit for right, doubt and warning, in %
MIN_BUYS: Final = 30
LINES: Final = ("G", "D", "F")  # the lines set against midfielders
HEARD: Final = 0.9  # at most this much of what a price buys can come from the price itself

type Bands = list[tuple[str, int | None]]  # (level, the highest price it holds to), None for no end


def rules() -> Row:
    """Where the colours change, for the page to say."""
    low = {"points": auction_grades.LOW, "seasons": auction_grades.LOW_SEASONS}
    return {"chances": CHANCES, "great": GREAT, "star": auction_curves.STAR, "low": low}


def _misses(games: np.ndarray, off: np.ndarray) -> list[float]:
    """How far players land from what was expected of them, by the games they had on file: the line through the log of
    the usual miss that makes the misses `off` likeliest."""
    known = np.log1p(games)

    def unlikely(line: np.ndarray) -> float:
        log = line[0] + line[1] * known
        return float(np.sum(log + 0.5 * off**2 * np.exp(-2 * log)))

    return optimize.minimize(unlikely, [np.log(off.std()), 0.0]).x.tolist()


def miss(player: Row, model: Row) -> float:
    """The usual miss, in points a week, for a player with his `games` on file."""
    base, slope = model["miss"]
    return float(np.exp(base + slope * np.log1p(player["games"])))


def _known(player: Row) -> list[float]:
    """What is known of a player before his price: his record, the luck in it, and the line he plays in."""
    return [player["record"], player["luck"], *(float(player["pos"] == line) for line in LINES)]


def learn(cases: Sequence[Row], stand_in: float, more: Sequence[Row] = ()) -> Row | None:
    """What to expect of a player from his `record`, his position and his price, and what money buys, from past players
    {record, luck, pos, finish, bid, games}, bought or not. `more` buys {finish, bid} from a draft with no season before
    it still tell what money buys. `stand_in` is a free player's points a week. None with too few buys."""
    bought = [c for c in cases if c["bid"]]
    if len(bought) < MIN_BUYS:
        return None

    def came(buys: Sequence[Row]) -> list[float]:
        return [stand_in + c["finish"] / PAST_WEEKS for c in buys]

    buys = auction_curves.rate([c["bid"] for c in (*bought, *more)], came([*bought, *more]))
    points = np.array(came(cases))
    money = np.array([_money(buys, c["bid"]) for c in cases])
    x = np.column_stack([np.ones(len(cases)), [_known(c) for c in cases], money])
    base, record, luck, *lines, price = np.linalg.lstsq(x, points, rcond=None)[0].tolist()
    price = min(max(price, 0.0), HEARD * buys["gain"])
    off = points - x @ np.array([base, record, luck, *lines, price])
    return {
        "base": base,
        "record": record,
        "luck": luck,
        "lines": {"M": 0.0, **dict(zip(LINES, lines, strict=True))},
        "price": price,
        "miss": _misses(np.array([c["games"] for c in cases], float), off),
        "buys": buys,
    }


def _money(buys: Row, price: float) -> float:
    return float((price / 100) ** buys["bend"])


def expected(player: Row, model: Row, price: float) -> float:
    """The points a week to expect of him, his missed weeks filled, once the room has taken him to `price`."""
    known = model["base"] + model["record"] * player["record"] + model["luck"] * player["luck"]
    return float(known + model["lines"][player["pos"]] + model["price"] * _money(model["buys"], price))


def chance(player: Row, model: Row, price: float) -> float:
    """The chance he gives more than `price` usually buys."""
    return float(
        stats.norm.sf(auction_curves.usually(model["buys"], price), expected(player, model, price), miss(player, model))
    )


def star(player: Row, model: Row) -> float:
    """The chance he gives a star's season, at his fair price."""
    return float(stats.norm.sf(auction_curves.STAR, expected(player, model, player["fair"]), miss(player, model)))


def _worth(player: Row, model: Row, least: float) -> float:
    """The highest price at which his chance of beating it is still `least`."""
    buys = model["buys"]
    spare = expected(player, model, 0.0) + miss(player, model) * float(stats.norm.ppf(1 - least)) - buys["free"]
    return 100 * (spare / max(buys["gain"] - model["price"], 1e-9)) ** (1 / buys["bend"]) if spare > 0 else 0.0


def _steps(tops: Sequence[int]) -> Bands:
    """The levels with a price of their own, the best first, and at your risk past the last."""
    out: Bands = []
    for key, top in zip(LEVELS, tops, strict=False):
        if top >= 1 and top > (out[-1][1] or 0 if out else 0):
            out.append((key, top))
    return [*out, ("risk", None)]


def bands(player: Row, model: Row, limits: Row) -> Bands:
    """His ladder: each level he can have and the highest whole price it holds to, the best first. `limits` are the
    dollars over a fair price that SHARES of past overpays stayed within, by price tier."""
    if player["low"]:
        return [("risk", None)]
    near, far, most = (
        player["fair"] + over for over in limits["over"][auction_going.tier(player["fair"], limits["tiers"])]
    )
    right, doubt, warning = (
        min(_worth(player, model, c), top) for c, top in zip(CHANCES, (near, far, most), strict=True)
    )
    few = player["grade"] == "epic" or star(player, model) >= STAR
    epic = right if few else min(_worth(player, model, GREAT), near)
    tops = np.floor(np.maximum.accumulate([epic, right, doubt, warning])).astype(int).tolist()
    return _steps(tops)


def level(ladder: Bands, price: float) -> str:
    """The colour he has at `price`. The draft room's coach reads the ladder the same way."""
    return next(key for key, top in ladder if top is None or max(round(price), 1) <= top)


def good_to(ladder: Bands) -> int:
    """The most he is worth paying before the odds turn against you: the top of the last good colour, 0 without one."""
    return max((top or 0 for key, top in ladder if key in GOOD), default=0)


def limit(ladder: Bands) -> int:
    """The price past which a buy counts as past his limit: the most he is good for or, for a player with no good
    price, the top of the best colour he has. 0 for one who is at your risk at any price."""
    return good_to(ladder) or ladder[0][1] or 0


def worth(ladder: Bands) -> str:
    """What he is good for, in words. No good price is not the same as worth nothing: his best colour is told."""
    key, top = ladder[0]
    if top is None:
        return "no good price, at your risk at any price"
    good = good_to(ladder)
    return f"good up to ${good}" if good else f"no good price, {LEVELS[key].lower()} up to ${top}"


def _came(key: str, buys: Sequence[Row]) -> Row:
    def average(key: str) -> float:
        return float(np.mean([b[key] for b in buys]))

    return {"key": key, "n": len(buys), "paid": average("bid"), "over": average("over"), "beat": average("beat")}


def _coloured(rows: Sequence[Row], model: Row, limits: Row, stand_in: float) -> list[Row]:
    """The players bought among `rows`, with their colour at the price paid and what they gave over what it buys."""
    out = []
    for r in (r for r in rows if r["bid"]):
        over = stand_in + r["finish"] / PAST_WEEKS - auction_curves.usually(model["buys"], r["bid"])
        out.append(
            {"level": level(bands(r, model, limits), r["bid"]), "bid": r["bid"], "over": over, "beat": over >= 0}
        )
    return out


def _bought(rows: Sequence[Row], others: Sequence[Row], stand_in: float, more: Sequence[Row]) -> list[Row]:
    model = learn(others, stand_in, more)
    if model is None:
        return []
    return _coloured(
        rows, model, auction_going.overs([(r["fair"], r["bid"]) for r in others if r["bid"]], SHARES), stand_in
    )


def tested(before: Mapping[str, Sequence[Row]], stand_in: float, more: Sequence[Row] = ()) -> list[Row]:
    """Every past buy coloured at the price paid by a ladder made from the other drafts only, and what each colour gave.
    `before` is each draft's players as known before it: {record, luck, pos, finish, bid, games, grade, low, fair}."""
    buys = []
    for season, rows in before.items():
        buys += _bought(rows, [r for s, v in before.items() if s != season for r in v], stand_in, more)
    held = {key: [b for b in buys if b["level"] == key] for key in LEVELS}
    return [_came(key, b) for key, b in held.items() if b]
