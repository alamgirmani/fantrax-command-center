"""Next season's auction prices: what each player is worth, what this league will likely pay for him, the walk-away
bid, and the best squad the purse buys. Rebuilt on every pull from the live projection (kbp.analytics.projection).

What a player is worth is kbp.analytics.auction_worth and what the room pays kbp.analytics.auction_market. For the
season to come the walk-away bid is the fair price of kbp.analytics.auction_fair, which counts how far past projections
missed: paying more buys fewer points than the same dollars buy elsewhere. The inputs are put together in
kbp.analytics.auction_base.

Why it pays (docs/research/scripts/auction_value.py): in each of 2024-25, 2025-26 and this season so far, bought
players returned their price in worth by tier and position in the same order: $6-25 buys about 2.2-3.6 times the
season's average return, $151+ buys about 0.3-0.8 times; defenders 1.6-2.3 times, forwards 0.6-0.9 times. Of this
season's picks, the quarter the pre-season projection rated worst value returned 0.40 of their price in worth over
GW1-13, against the league's 0.77."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp import season_name
from kbp.analytics import (
    auction_base,
    auction_careers,
    auction_curves,
    auction_facts,
    auction_going,
    auction_grades,
    auction_held,
    auction_ladder,
    auction_sales,
    auction_stages,
    auction_type,
    auction_worth,
)
from kbp.analytics.auction_given import Given
from kbp.records import Row

MOMENT: Final = ("beta", "crowd", "phases", "top", "caps", "named_at", "still", "spent")  # for the simulator


def going(base: auction_base.Base, drafts: Sequence[Row], purse: float | None = None) -> Row | None:
    """The going-price model (kbp.analytics.auction_going) learned from every past draft, and how it did on each one it
    had not seen. None without a past draft to learn from."""
    days = base.days
    if not days:
        return None
    sales = {
        s: auction_sales.moments(drafts, s, rows, purse, auction_sales.fresh_buys(drafts, days, s))
        for s, rows in days.items()
    }
    model = auction_going.learn(base.sales(drafts, purse=purse))
    return {
        "model": model,
        "fresh": auction_sales.fresh_buys(drafts, days),
        "tested": auction_going.tested(sales, {s: base.sales(drafts, s, purse) for s in days}),
    }


def _at_the_start(rows: Sequence[Row], learned: Row, sold: int, spends: Row) -> dict[str, Row]:
    """{pid: how the room stands for him before the first sale}, as auction_going.price takes it."""
    purses, rungs = [spends["purse"] - (sold / spends["teams"] - 1)] * spends["teams"], [r["rung"] for r in rows]

    def anew(r: Row) -> Row:
        return auction_going.anew(r["rung"], rungs, spends["purse"] * spends["teams"], sold, learned["fresh"])

    return {r["pid"]: {"purses": purses, "gone": 0.0, "anew": anew(r)} for r in rows}


def _goes(rows: Sequence[Row], learned: Row | None, sold: int, spends: Row) -> tuple[dict[str, float], dict[str, str]]:
    """({pid: what he should go for at his likeliest moment}, {pid: the phase the room should be in then}), the highest
    placed being named first, so that those who are sold cost what the room `spends` ({money, purse, teams}) less what
    players without a record take of it (auction_going.coming). His rung alone without a past draft to learn the moments
    from."""
    if learned is None:
        return {r["pid"]: r["rung"] for r in rows}, {}
    model, over = learned["model"], auction_going.above((r["pid"], r["pos"], r["rung"]) for r in rows)
    stands, (new, each) = _at_the_start(rows, learned, sold, spends), learned["fresh"]
    latest = {r["pid"]: auction_going.latest(model["named_at"], r["rung"]) for r in rows}

    def prices(at: Mapping[str, float]) -> dict[str, float]:
        return {
            p: auction_going.named(model, r["rung"], over[p], min(at[p], latest[p]), stands[p])
            for r in rows
            for p in [r["pid"]]
        }

    def total(at: Mapping[str, float]) -> float:
        return sum(sorted(prices(at).values(), reverse=True)[: max(auction_going.whole(sold - new), 1)])

    at = auction_going.coming({r["pid"]: r["place"] / sold for r in rows}, total, spends["money"] - new * each)
    gone = {p: float(np.interp(min(x, latest[p]), *model["spent"])) for p, x in at.items()}
    return prices(at), {p: auction_stages.phase(x) for p, x in gone.items()}


def _told(
    careers: Mapping[str, Row], grades: Mapping[str, Row], ladders: Mapping[str, auction_ladder.Bands]
) -> dict[str, Row]:
    """{pid: his grade, what to know of him, his seasons, his career and his price ladder}."""
    return {
        p: {
            **{k: g[k] for k in ("grade", "avoid", "weak", "check", "out", "seasons")},
            "bands": ladders[p],
            "career": careers.get(p),
        }
        for p, g in grades.items()
        if p in ladders
    }


def coach(rows: Sequence[Row], teams: int, size: int, budget: float, learned: Row | None, facts: Row) -> Row:
    """What the simulator's live coach needs: the auction's size, every player's prices, how prices move as it goes, and
    the `facts` of past auctions it tells."""
    model = learned and {
        **{k: learned["model"][k] for k in MOMENT},
        "parts": auction_going.middles(),
        "fresh": learned["fresh"],
        "anew": auction_going.ANEW,
        "restart": auction_going.RESTART,
        "stars": auction_going.STARS,
        "late": auction_going.LATE,
        "unspent": learned["unspent"],
    }
    return {
        "total": teams * size,
        "size": size,
        "xi": auction_worth.OUTFIELD + 1,
        "budget": budget,
        "going": model,
        "tiers": learned["model"]["tiers"] if learned else [],
        "players": {
            r["pid"]: {
                "exp": r["exp_price"],
                "rung": r["rung"],
                "pos": r["pos"],
                "type": facts["types"][r["pid"]],
                "games": facts["games"].get(r["pid"], []),
                **facts["values"].get(r["pid"], {}),
            }
            for r in rows
        },
        "star": auction_curves.STAR,
        "steady": auction_grades.STEADY,
        "big": auction_curves.BIG,
        **{k: v for k, v in facts.items() if k not in ("types", "values", "games")},
    }


def _by_edge(
    rows: Sequence[Row],
    ladders: Mapping[str, auction_ladder.Bands],
    facts: Row,
    keepers: bool,
) -> list[Row]:
    """The `keepers`, or everybody else, with a record: their ladder, their cost with the phase they should come up in,
    and the colour they have there. The largest edge, worth over cost, comes first; those with no good price come last,
    the dearest first."""
    told = []
    for r in (r for r in rows if r["pid"] in ladders and (r["pos"] == "G") is keepers):
        ladder, goes = ladders[r["pid"]], r["goes"]
        good = auction_ladder.good_to(ladder)
        told.append(
            {
                **r,
                "type": facts["types"][r["pid"]],
                "last_phase": next((b["phase"] for b in facts["bought"].get(r["pid"], [])), None),
                "flop": facts["values"][r["pid"]]["flop"],
                "bands": ladder,
                "worth": int(facts["values"][r["pid"]]["price"]),
                "level": auction_ladder.level(ladder, goes),
                "good": good,
                "edge": good - goes if good else None,
            }
        )
    return sorted(told, key=lambda r: (not r["good"], -r["edge"] if r["good"] else -r["goes"]))


def _careers(given: Given) -> Row:
    """The stage of every career (auction_careers), with what the manager has said of a player."""
    said = {pid: p["career"] for pid, p in given.projected.items() if p.get("career")}
    return auction_careers.board(given.lines, given.drafts, said)


def _facts(base: auction_base.Base, given: Given, budget: float, upcoming: str, colours: Row) -> Row:
    """What the past auctions say that the pages tell, and what is said of each player for the `upcoming` one."""
    drafts, positions = given.drafts, {r["pid"]: r["pos"] for r in base.rows}
    epic = auction_base.epics(base, drafts, upcoming)
    return {
        "bought": auction_facts.bought(drafts, colours, base.histories),
        "last_big": auction_facts.last_big(drafts),
        "keepers": auction_facts.keepers_bought(drafts, base.histories),
        "unknown": auction_facts.unknown_buys(drafts, base.histories),
        "newcomer": auction_base.newcomers(base, drafts),
        "values": base.values[upcoming],
        "games": auction_facts.games(base.played),
        "stages": auction_stages.board(drafts, base.days, budget),
        "types": auction_type.types(positions, epic, base.played, given.defends),
    }


def board(given: Given, budget: float, idle: Mapping[str, int]) -> Row | None:
    """The auction price board for next season, or None when there is nothing to price it on (`priced`). `idle` is the
    gameweeks since each player last had a game."""
    base = auction_base.priced(given)
    if base is None:
        return None
    drafts, teams, rows, size = given.drafts, given.teams, base.rows, base.size
    names = {pid: p["name"] for pid, p in given.projected.items()}
    learned = going(base, drafts, budget)
    grades = auction_grades.graded(rows, base.histories, idle)
    ladders, coloured = auction_base.bands(base, drafts)
    upcoming = season_name.after(given.season)
    usual = auction_base.usual_spent(drafts)
    learned = learned and {**learned, "unspent": teams * budget - usual}
    costs, comes = _goes(rows, learned, teams * size, {"money": usual, "purse": budget, "teams": teams})
    careers, colours = _careers(given), auction_base.coloured(base, drafts)
    facts = _facts(base, given, budget, upcoming, colours)
    listed = [{**r, "goes": costs[r["pid"]], "phase": comes.get(r["pid"])} for r in rows]
    return {
        "curves": auction_curves.board(drafts, base.weekly, names, colours, auction_ladder.LEVELS),
        "coach": coach(rows, teams, size, budget, learned, facts),
        "grades": {"players": _told(careers["players"], grades, ladders)} if ladders else None,
        "coloured": coloured,
        "held": auction_held.board(base, drafts),
        "low": auction_ladder.rules()["low"],
        "careers": {k: careers[k] for k in ("counts", "swing")},
        "going": learned,
        "weights": base.weights,
        "season": upcoming,
        "season_now": given.season,
        "through_gw": given.weeks_played,
        "teams": teams,
        "budget": budget,
        "size": size,
        "money": round(base.money),
        "replacement": {p: round(v) for p, v in base.repl.items()},
        "market": {k: base.fit[k] for k in ("examples", "typical_miss", "rank_corr")},
        "players": _by_edge(listed, ladders, facts, keepers=False),
        "keepers": _by_edge(listed, ladders, facts, keepers=True),
        "model": base.model,
    }
