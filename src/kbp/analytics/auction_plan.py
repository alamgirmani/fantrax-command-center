"""A manager who bids by a plan instead of by habit, and what that plan would have bought in past drafts.

Before every bid the planner works out the best squad still to be had: which players to buy with the money and places
left, at the prices the room is likely to pay, and which eleven of them would start. If the player on the block is in
that squad at the price asked, the bid goes in. It uses only what was known before the draft: each player's average
points above his position's replacement over the seasons he could have (kbp.analytics.auction_fair)."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, hstack, identity, vstack

from kbp.analytics.auction_prices import CAPS, KEEPERS, OUTFIELD
from kbp.records import Row

BENCH: Final = 0.3  # what a bench player's points count for, against a starter's
LOOKED_AT: Final = 90  # the most valuable players left that a plan chooses from
DRIFT: Final = (0.6, 1.6)  # how far the money left may move the prices expected
MARKUPS: Final = (1.0, 1.15, 1.3, 1.5)  # what the planner may think the other players will cost over their price


def eleven(points: Sequence[float], pos: Sequence[str]) -> float:
    """The points of the best legal eleven: a keeper and ten outfielders within the caps."""
    total, used = 0.0, dict.fromkeys(CAPS, 0)
    order = sorted(range(len(points)), key=lambda i: -points[i])
    keeper = next((points[i] for i in order if pos[i] == "G"), 0.0)
    for i in order:
        p = pos[i]
        if p in CAPS and used[p] < CAPS[p] and sum(used.values()) < OUTFIELD:
            used[p] += 1
            total += points[i]
    return total + keeper


class Planner:
    """One manager's squad so far, and whether the plan wants the next player."""

    def __init__(self, size: int, budget: float, markup: float) -> None:
        self.size, self.money, self.markup = size, budget, markup
        self.own: list[Row] = []

    def _squad(self, price: np.ndarray, value: np.ndarray, pos: np.ndarray) -> np.ndarray:
        """How much of each player still for sale the best squad buys (0 to 1), the last of them owned already."""
        n, own = len(value), len(self.own)
        sale, none = (np.arange(n) < n - own) * 1.0, np.zeros(n)
        rules = [np.append((price - 1) * sale, none), np.append(sale, none), np.append(pos == "G", none)]
        limits = [self.money - (self.size - own), self.size - own, max(KEEPERS, int((pos[n - own :] == "G").sum()))]
        for start, most in ((pos == "G", 1), (pos != "G", OUTFIELD), *((pos == p, cap) for p, cap in CAPS.items())):
            rules.append(np.append(none, start))
            limits.append(most)
        only_bought = hstack([-identity(n), identity(n)])
        low = np.append(1 - sale, none)
        res = linprog(
            np.append(-BENCH * value, -(1 - BENCH) * value),
            A_ub=vstack([csr_matrix(np.array(rules, float)), only_bought]).tocsr(), b_ub=np.append(limits, none),
            bounds=np.column_stack([low, np.ones(2 * n)]), method="highs",
        )  # fmt: skip
        return res.x[:n] if res.status == 0 else none

    def _could(self, player: Row, price: float) -> bool:
        """Whether he is any use at this price, there is a place for him, and $1 is left for every other place."""
        full = player["pos"] == "G" and sum(p["pos"] == "G" for p in self.own) >= KEEPERS
        useful = player.get("value", 0) > 1 and price <= player.get("cap", self.money)
        return not full and useful and self.money - price >= self.size - len(self.own) - 1

    def wants(self, player: Row, price: float, rest: Sequence[Row], room: float, sales: int) -> bool:
        """Whether to take `player` at `price`, and if so to own him. `rest` are the others still to come, `room` the
        money everybody has left and `sales` the players still to be sold."""
        if not self._could(player, price):
            return False
        due = sorted((p["exp_price"] for p in rest), reverse=True)[:sales]
        drift = float(np.clip(room / max(sum(due), 1.0), *DRIFT)) * self.markup
        near = sorted(rest, key=lambda p: -p["value"])[:LOOKED_AT]
        row = [player, *near, *self.own]
        cost = np.array([price, *(max(1.0, p["exp_price"] * drift) for p in near), *(0.0 for _ in self.own)])
        take = self._squad(cost, np.array([p["value"] for p in row]), np.array([p["pos"] for p in row]))
        if take[0] < 0.5:
            return False
        self.own.append({**player, "paid": price})
        self.money -= price
        return True


def replay(picks: Sequence[Row], known: Sequence[Row], manager: str, size: int, budget: float, markup: float) -> list[Row]:  # fmt: skip
    """What the plan would have bought in a past draft in `manager`'s place: the players came up in the same order and
    everybody else bid the same, so a player costs $1 more than he went for, or the price `manager` paid."""
    plan, left = Planner(size, budget, markup), {p["pid"]: p for p in known}
    room = budget * len({d["manager"] for d in picks})
    order = sorted(picks, key=lambda d: d["pick"])
    for n, d in enumerate(order):
        player = left.pop(d["pid"], None)
        if player and len(plan.own) < size:
            ask = d["bid"] + (d["manager"] != manager)
            plan.wants({**player, "name": d["name"]}, ask, list(left.values()), room, len(order) - n)
        room -= d["bid"]
    return plan.own


def squad_points(squad: Sequence[Row], weekly: Mapping[str, float]) -> float:
    """The points a week of a squad's best eleven over the season it had."""
    return eleven([weekly.get(p["pid"], 0.0) for p in squad], [p["pos"] for p in squad])
