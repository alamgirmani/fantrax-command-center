"""The auction room as a simulation: which players are named, what they go for, and which manager wins each one.

Who wins is a choice among the managers who can still pay. Each has a pull towards a player from what past drafts
showed: his club (drafts, with waiver claims at a lower weight), his position, and having bought him last time; and
from where they stand in this one: the money they could still bid and the places they have left. The weights of those
pulls are fitted on every past sale with a draft before it. Past habits are weak evidence, so each is pulled towards
the league's own share, and `auction_sim` checks on the last draft how far the odds can be trusted.

Which players are sold is drawn from how many past drafts sold of those expected at about the same price; the highest
on the ladder are named first, about as strictly as in past drafts. Each is then priced as he comes up
(kbp.analytics.auction_going): from his rung, how far in the auction is and how many better ones of his position are
still to come, with a past surprise on top. Nobody can pay more than leaves $1 for every other place, so purses and
places cap the price as they run down. The players nobody could price beforehand (`NEW`) fetch what such players did."""

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from typing import Any, Final

import numpy as np
from scipy import stats
from scipy.optimize import minimize

from kbp.analytics import auction_going
from kbp.records import Row

CLAIM: Final = 1 / 3  # what a waiver claim says about a manager's clubs, against a pick at auction
PICKS_PRIOR: Final = 12  # picks of the league's own mix added to a manager's before reading his clubs
MONEY_PRIOR: Final = 500  # dollars of the league's own mix added to a manager's before reading his positions
RIDGE: Final = 0.5  # how hard the fit holds each pull towards nothing
EDGES: Final = (3, 8, 20, 50, 120)  # upper edges of the expected prices whose past surprises are pooled
FLOPS: Final = len(EDGES) + 1  # the pool of players who cost real money last time and were worth nothing
NEW: Final = "new"  # the start of the id of a player nobody could price before the draft

type Lifts = dict[str, dict[str, float]]


def _lift(count: Mapping[str, float], league: Mapping[str, float], prior: float) -> dict[str, float]:
    """How many times the league's share of each key a manager's own is, in logs, steadied by `prior`."""
    total = sum(count.values()) + prior
    return {k: float(np.log((count.get(k, 0.0) + prior * q) / total / q)) for k, q in league.items()}


def _shares(
    rows: Sequence[Row], key: str, weight: Callable[[Row], float]
) -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    """({manager: {key: weight}}, {key: the league's share})."""
    mine: dict[str, dict[str, float]] = {}
    league: dict[str, float] = {}
    for r in rows:
        w = weight(r)
        own = mine.setdefault(r["manager"], {})
        own[r[key]] = own.get(r[key], 0.0) + w
        league[r[key]] = league.get(r[key], 0.0) + w
    total = sum(league.values())
    return mine, {k: v / total for k, v in league.items() if v}


def club(name: str) -> str:
    """The first club of a player who moved in the season: MUN/CHE counts as MUN."""
    return str(name).split("/")[0].strip()


def habits(drafts: Sequence[Row], claims: Sequence[Row], managers: Sequence[str]) -> dict[str, Lifts]:
    """Each manager's pull towards clubs and positions, from the drafts and claims given."""
    picks = [{**d, "club": club(d["club"]), "w": 1.0} for d in drafts]
    moves = [{**c, "club": club(c["club"]), "w": CLAIM} for c in claims]
    clubs, club_mix = _shares([*picks, *moves], "club", lambda r: r["w"])
    spots, pos_mix = _shares(picks, "pos", lambda r: r["bid"])
    return {
        m: {
            "club": _lift(clubs.get(m, {}), club_mix, PICKS_PRIOR),
            "pos": _lift(spots.get(m, {}), pos_mix, MONEY_PRIOR),
        }
        for m in managers
    }


class Table:
    """The managers at the table: what each has spent, bought, and leans towards."""

    def __init__(
        self,
        managers: Sequence[str],
        pulls: Mapping[str, Lifts],
        owners: Mapping[str, str],
        size: int,
        budget: float,
        most_keepers: int,
        middling: float,
    ) -> None:
        self.managers, self.pulls, self.owners = list(managers), pulls, owners
        self.size, self.budget = size, budget
        self.most_keepers, self.middling = most_keepers, middling  # the most keepers a squad has held; the middle bid
        self.spent = np.zeros(len(self.managers))
        self.bought = np.zeros(len(self.managers))
        self.keepers = np.zeros(len(self.managers))

    def most(self) -> list[float]:
        """What each manager can pay for one player and still fill every other place for $1."""
        return np.where(self.bought < self.size, self.budget - self.spent - (self.size - 1 - self.bought), 0.0).tolist()

    def money(self) -> float:
        return float((self.budget - self.spent).sum())

    def places(self) -> int:
        return int(np.maximum(self.size - self.bought, 0).sum())

    def able(self, player: Row, price: float) -> np.ndarray:
        """Who can pay `price` and still fill every other place for $1."""
        room = (self.bought < self.size) & (self.budget - self.spent - (self.size - 1 - self.bought) >= price)
        return room & (self.keepers < self.most_keepers) if player["pos"] == "G" else room

    def features(self, player: Row, price: float) -> np.ndarray:
        """What pulls each manager to him: his club, his position, having owned him, how far the price is within reach,
        places still open, and the money left, which counts for a dear player and against a cheap one."""
        places = self.size - self.bought
        most = np.maximum(self.budget - self.spent - (places - 1), 1.0)
        at, pos = club(player["club"]), player["pos"]
        return np.column_stack(
            [
                [self.pulls[m]["club"].get(at, 0.0) for m in self.managers],
                [self.pulls[m]["pos"].get(pos, 0.0) for m in self.managers],
                [float(self.owners.get(player["pid"]) == m) for m in self.managers],
                np.log(most / max(price, 1.0)) / 3,
                places / self.size,
                np.log(np.maximum(self.budget - self.spent, 1.0) / self.budget)
                * np.log(max(price, 1.0) / self.middling)
                / 3,
            ]
        )

    def sell(self, manager: str, player: Row, price: float) -> None:
        i = self.managers.index(manager)
        self.spent[i] += price
        self.bought[i] += 1
        self.keepers[i] += player["pos"] == "G"


def _last_owners(drafts: Sequence[Row], season: str) -> dict[str, str]:
    return {d["pid"]: d["manager"] for d in drafts if d["season"] == season}


def seated(
    drafts: Sequence[Row], claims: Sequence[Row], season: str, managers: Sequence[str], size: int, budget: float
) -> Table:
    """The table before the auction of `season`: habits from everything before it, owners from the draft before it."""
    past = [d for d in drafts if d["season"] < season]
    pulls = habits(past, [c for c in claims if c["season"] < season], managers)
    keepers = Counter((d["season"], d["manager"]) for d in past if d["pos"] == "G")
    middling = float(np.median([d["bid"] for d in past]))
    return Table(
        managers,
        pulls,
        _last_owners(past, max(d["season"] for d in past)),
        size,
        budget,
        max(keepers.values(), default=1),
        middling,
    )


def choices(
    drafts: Sequence[Row], claims: Sequence[Row], season: str, size: int, budget: float
) -> list[tuple[np.ndarray, int]]:
    """Every sale of a past draft as a choice: (the features of each manager who could pay, which of them won)."""
    picks = sorted((d for d in drafts if d["season"] == season), key=lambda d: d["pick"])
    table = seated(drafts, claims, season, sorted({d["manager"] for d in picks}), size, budget)
    out = []
    for p in picks:
        able, won = table.able(p, p["bid"]), table.managers.index(p["manager"])
        if able[won] and able.sum() > 1:
            out.append((table.features(p, p["bid"])[able], int(able[:won].sum())))
        table.sell(p["manager"], p, p["bid"])
    return out


def learn(sales: Sequence[tuple[np.ndarray, int]]) -> np.ndarray:
    """The weight of each pull: a conditional logit on past sales."""
    width = sales[0][0].shape[1]

    def loss(beta: np.ndarray) -> tuple[float, np.ndarray]:
        total, slope = RIDGE * float(beta @ beta), 2 * RIDGE * beta
        for x, won in sales:
            u = x @ beta
            p = np.exp(u - np.logaddexp.reduce(u))
            total -= float(np.log(p[won]))
            slope = slope - x[won] + p @ x
        return total, slope

    return minimize(loss, np.zeros(width), jac=True, method="BFGS").x


def _tier(player: Row) -> int:
    """Whose past surprises a player shares: those of players expected at about his price, or of past flops."""
    return FLOPS if player["flop"] else int(np.searchsorted(EDGES, player["exp_price"], "left"))


def _sold(rows: Sequence[Row], paid: Collection[Any]) -> float:
    """The share of a tier's players past drafts sold."""
    return sum(r["pid"] in paid for r in rows) / len(rows) if rows else 0.0


def _order(picks: Sequence[Row], worth: Mapping[tuple[str, str], float], seasons: Iterable[str]) -> float:
    """How strictly the highest on the ladder are named first, as a correlation of normal scores: 1 is always."""

    def at(d: Row) -> float:
        return worth.get((d["season"], d["pid"]), d["bid"])

    rho = [stats.spearmanr([(-at(d), d["pick"]) for d in picks if d["season"] == s]).statistic for s in seasons]
    return 2 * float(np.sin(np.pi * np.mean(rho) / 6))


def _unpriced(picks: Sequence[Row], priced: Collection[tuple[str, str]]) -> list[Row]:
    return [{"bid": d["bid"], "pos": d["pos"]} for d in picks if (d["season"], d["pid"]) not in priced]


def surprises(before: Mapping[str, Sequence[Row]], drafts: Sequence[Row], going: Row) -> Row:
    """How past drafts chose whom to sell: the share of each tier sold, the players nobody could price, and how
    strictly the dearest were named first; with the `going`-price model that says what each one fetches."""
    known = [{**r, "pid": (s, r["pid"])} for s, rows in before.items() for r in rows]
    picks = [d for d in drafts if d["season"] in before]
    sold = {(d["season"], d["pid"]) for d in picks}
    rung = {r["pid"]: r["rung"] for r in known}
    new = _unpriced(picks, rung)
    return {
        "sold": [_sold([r for r in known if _tier(r) == t], sold) for t in range(FLOPS + 1)],
        "going": going,
        "new": new,
        "new_a_draft": len(new) / len(before),
        "order": _order(picks, rung, before),
    }


def _lots(rng: np.random.Generator, players: Sequence[Row], market: Row) -> list[Row]:
    """The players one auction sells, highest on the ladder first. One nobody could price stands at a price such a
    player fetched before, and is worth no more to anybody (`bid`)."""
    lots = [p for p in players if rng.random() < market["sold"][_tier(p)]]
    for k in range(int(rng.poisson(market["new_a_draft"]))):
        like = market["new"][int(rng.integers(len(market["new"])))]
        lots.append({"pid": f"{NEW}{k}", "pos": like["pos"], "club": "", "rung": like["bid"], "bid": like["bid"]})
    return sorted(lots, key=lambda p: -p["rung"])


def _named(rng: np.random.Generator, players: Sequence[Row], market: Row, places: int) -> list[Row]:
    """The players of one auction in the order they are named."""
    lots = _lots(rng, players, market)[:places]
    taken = {p["pid"] for p in lots}
    lots += [p for p in players if p["pid"] not in taken][: places - len(lots)]
    rank = stats.norm.ppf((np.arange(len(lots)) + 0.5) / len(lots))
    order = np.argsort(market["order"] * rank + np.sqrt(1 - market["order"] ** 2) * rng.normal(size=len(lots)))
    return [lots[i] for i in order]


def _asked(rng: np.random.Generator, going: Row, player: Row, left: Collection[Row], stage: float, table: Table) -> int:
    """What the room puts on a player at this moment: his going price, and what such players have come to over it."""
    if "bid" in player:
        return max(1, round(player["bid"]))
    rung = player["rung"]
    ahead = auction_going.better(((p["pos"], p["rung"]) for p in left), player["pos"], rung)
    room = {
        "purses": table.most(),
        "gone": 1 - table.money() / (table.budget * len(table.managers)),
        "anew": auction_going.anew(rung, [rung, *(p["rung"] for p in left)], table.money(), table.places()),
    }
    price = auction_going.price(going, rung, stage, ahead, room)
    return max(1, round(min(price * auction_going.surprise(rng, going, rung), going["top"])))


def _winner(
    rng: np.random.Generator, table: Table, player: Row, price: int, beta: np.ndarray
) -> tuple[str, int] | None:
    """Who wins and at what price, which falls until somebody can pay it."""
    while True:
        able = table.able(player, price)
        if able.any():
            u = (table.features(player, price) @ beta)[able]
            p = np.exp(u - u.max())
            return table.managers[int(rng.choice(np.flatnonzero(able), p=p / p.sum()))], price
        if price <= 1:
            return None
        price = max(1, int(price * 0.8))


def auction(rng: np.random.Generator, players: Sequence[Row], market: Row, table: Table, beta: np.ndarray) -> list[Row]:
    """One simulated auction: every sale {pid, pos, manager, bid, pick}."""
    left, out = {p["pid"]: p for p in players}, []
    lots = _named(rng, players, market, len(table.managers) * table.size)
    for n, player in enumerate(lots):
        left.pop(player["pid"], None)
        price = _asked(rng, market["going"], player, left.values(), (n + 1) / len(lots), table)
        if won := _winner(rng, table, player, price, beta):
            table.sell(won[0], player, won[1])
            out.append({"pid": player["pid"], "pos": player["pos"], "manager": won[0], "bid": won[1], "pick": n + 1})
    return out
