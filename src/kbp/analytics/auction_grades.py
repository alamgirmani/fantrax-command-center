"""What a player has proved over the seasons, and what to be careful about.

Every season is read in points a week with the weeks he missed filled by a stand-in (the best player left free), since
that is what a missed week costs his manager. Set against what his price usually buys
(kbp.analytics.auction_curves.rate), the seasons give a grade:

  epic      bought at least twice, never short of his price, and EPIC points a week over it on average
  steady    STEADY points a week or more in every full season, two at least
  fair      FAIR points a week or more on average over two full seasons or more
  below     two full seasons or more, and less than that
  overpaid  SHORT points a week or more short of his price on average, and short in most drafts
  unproven  fewer than two full seasons in the league

A full season is one he played FULL of the weeks or more. His `level` at a price is a colour: his doubts are added up, so
that one alone never makes him a risk, unless it is a price far beyond his fair one. All prices are going prices (kbp.analytics.auction_going), which add up to the
money the room has. `record` grades the last draft's buys from the seasons
before it only, and says what each grade went on to give."""

from collections.abc import Mapping, Sequence
from typing import Final

import numpy as np

from kbp.analytics import auction_curves, auction_going
from kbp.records import Row

EPIC: Final = 1.0
STEADY: Final = 7.0
FAIR: Final = 6.5
FULL: Final = 1 / 3
SEASONS: Final = 2  # full seasons, or drafts bought in, that prove anything
IDLE: Final = 4  # gameweeks without a game that call for a look at the injury news
FLOP: Final = 3.0  # points a week under which a buy has flopped
GRADES: Final = ("epic", "steady", "fair", "below", "overpaid", "unproven")
PROVEN: Final = ("epic", "steady", "fair")
SHARES: Final = (
    25,
    50,
    75,
    90,
)  # a doubt for each passed: of past overpays, the % that stayed within it (auction_going.overs)
UNEARNED: Final = 2  # doubts a warning counts for when he has not proved himself
MANY: Final = 2  # doubts that make a warning
MOST: Final = 4  # and a risk
LEVELS: Final = {  # what a player is at a price, and the word each colour goes with, the best first
    "epic": "Epic find", "value": "Value find", "right": "Right price", "doubt": "Small doubt", "warning": "Warning", "risk": "At your risk",
}  # fmt: skip

type Steps = Sequence[Sequence[float]]  # for each price tier, the dollars over his fair price that each bring a doubt
type Season = Mapping[str, tuple[float, float]]  # pid -> (points a week, share of the weeks played)


def filled(points: float, share: float, stand_in: float) -> float:
    """Points a week with the missed weeks played by a stand-in."""
    return points + max(1 - share, 0.0) * stand_in


def histories(seasons: Mapping[str, Season], drafts: Sequence[Row], stand_in: float) -> dict[str, list[Row]]:
    """{pid: his seasons, oldest first}: {season, points, share, filled, bid} (`bid` None when he was not bought)."""
    paid = {(d["season"], d["pid"]): d["bid"] for d in drafts}
    out: dict[str, list[Row]] = {}
    for season in sorted(seasons):
        for pid, (points, share) in seasons[season].items():
            bid = paid.get((season, pid))
            if share or bid is not None:
                row = {"season": season, "points": points, "share": share, "filled": filled(points, share, stand_in), "bid": bid}  # fmt: skip
                out.setdefault(pid, []).append(row)
    return out


def usual_buys(history: Mapping[str, Sequence[Row]]) -> Row:
    """What a price usually buys, missed weeks filled, over every buy in the histories."""
    buys = [(r["bid"], r["filled"]) for rows in history.values() for r in rows if r["bid"] is not None]
    return auction_curves.rate([b for b, _ in buys], [p for _, p in buys])


def _shorts(rows: Sequence[Row], model: Row) -> list[float]:
    """How far each buy came out over (or, below zero, under) what its price usually buys."""
    return [r["filled"] - auction_curves.usually(model, r["bid"]) for r in rows if r["bid"] is not None]


def _by_price(over: Sequence[float]) -> str | None:
    """The grade his prices give him, if he was bought often enough for one."""
    if len(over) < SEASONS:
        return None
    if min(over) >= 0 and np.mean(over) >= EPIC:
        return "epic"
    under = sum(o < 0 for o in over)
    return "overpaid" if np.mean(over) <= -auction_curves.SHORT and under > len(over) / 2 else None


def grade(rows: Sequence[Row], model: Row) -> str:
    """One of GRADES, from a player's history."""
    full = [r["filled"] for r in rows if r["share"] >= FULL]
    if len(full) < SEASONS:
        return "unproven"
    if by_price := _by_price(_shorts(rows, model)):
        return by_price
    return "steady" if min(full) >= STEADY else "fair" if np.mean(full) >= FAIR else "below"


def _dear(player: Row, price: float, steps: Steps) -> int:
    """How many of his tier's limits `price` is over."""
    return sum(price - player["fair"] > limit for limit in steps[auction_going.tier(player["fair"])])


def _avoid(player: Row, given: str, over: float | None, steps: Steps) -> list[str]:
    """What to be careful about: what his seasons say, and a price the room will push past what he is worth."""
    price, fair = player["rung"], max(player["fair"], 1.0)
    dear, known = price >= auction_curves.CHEAP, given != "epic"
    told = {
        "overpaid": f"gave {-(over or 0):.1f} points a week less than his price buys, on average",
        "unproven": f"fewer than {SEASONS} full seasons in the league, and the room will want about ${price:.0f}",
        "below": "has not given a starter's points over his seasons",
    }
    out = [told[given]] if given in told and (dear or given == "overpaid") else []
    trap = known and not out and _dear(player, price, steps) >= MANY
    return [*out, f"the room is likely to pay about ${price:.0f} for a ${fair:.0f} player"] if trap else out


def _check(player: Row, given: str, idle: int) -> list[str]:
    """What to look up before bidding."""
    rise = player["rung"] - (player["last_price"] or player["rung"])
    out = [f"no game for {idle} gameweeks: check the injury news"] if idle >= IDLE else []
    if given != "epic" and rise >= auction_curves.JUMP:
        out.append(f"his price is up about ${rise:.0f} on one good season, and such players usually fall back")
    if player["flop"] and given not in ("epic", "steady"):
        out.append("cost real money last time and did not beat a stand-in")
    return out


def _doubts(player: Row, price: float, steps: Steps) -> int:
    """What speaks against buying him at `price`: how far it is over his fair one, what to check, and any warning."""
    warned = player["avoid"] and player["grade"] not in PROVEN
    return _dear(player, price, steps) + len(player["check"]) + (UNEARNED if warned else 0)


def level(player: Row, price: float, steps: Steps) -> str:
    """One of LEVELS: what buying him at `price` would be. The draft room's coach works it out the same way."""
    if doubts := _doubts(player, price, steps):
        return "risk" if doubts >= MOST else "warning" if doubts >= MANY else "doubt"
    if player["grade"] == "epic" and price <= player["fair"]:
        return "epic"
    return "value" if player["grade"] in PROVEN and price < player["fair"] else "right"


def reasons(player: Row, price: float) -> list[str]:
    """Why he has that level at `price`: what to be careful about and to check, and how the price stands to his fair one."""
    told, over = [*player["avoid"], *player["check"]], round(price) - round(player["fair"])
    if over > 0 and not told:
        return [f"${over} over his fair price"]
    return told or [f"${-over} under his fair price" if over < 0 else "about his fair price"]


def graded(rows: Sequence[Row], history: Mapping[str, Sequence[Row]], idle: Mapping[str, int], steps: Steps) -> dict[str, Row]:  # fmt: skip
    """{pid: {grade, over, seasons, avoid, check}} for every priced player."""
    model, out = usual_buys(history), {}
    for r in rows:
        mine = history.get(r["pid"], [])
        shorts = _shorts(mine, model)
        over = float(np.mean(shorts)) if shorts else None
        given = grade(mine, model)
        out[r["pid"]] = {
            "grade": given, "over": over, "avoid": _avoid(r, given, over, steps), "check": _check(r, given, idle.get(r["pid"], 0)),
            "seasons": list(mine),
        }  # fmt: skip
    return out


def _gave(name: str, buys: Sequence[Row]) -> Row:
    average = lambda key: float(np.mean([b[key] for b in buys]))  # noqa: E731
    return {
        "name": name, "n": len(buys), "paid": average("bid"), "points": average("points"), "over": average("over"),
        "flops": sum(b["points"] < FLOP for b in buys),
    }  # fmt: skip


def until(history: Mapping[str, Sequence[Row]], season: str) -> dict[str, list[Row]]:
    """The histories as they stood before `season`."""
    return {p: kept for p, rows in history.items() if (kept := [r for r in rows if r["season"] < season])}


def _outcomes(known: Sequence[Row], history: Mapping[str, Sequence[Row]], season: str, steps: Steps) -> list[Row]:  # fmt: skip
    """Every buy of a draft with the grade he had before it and what he gave against his price."""
    earlier = until(history, season)
    given, model, out = graded(known, earlier, {}, steps), usual_buys(earlier), []
    priced = {r["pid"]: r for r in known}
    for pid in given:
        now = [r for r in history.get(pid, []) if r["season"] == season and r["bid"] is not None]
        said = level({**priced[pid], **given[pid]}, priced[pid]["rung"], steps)
        out += [
            {**r, **given[pid], "level": said, "over": r["filled"] - auction_curves.usually(model, r["bid"])}
            for r in now
        ]
    return out


def _named(buys: Sequence[Row]) -> list[tuple[str, list[Row]]]:
    """The buys by grade, best first."""
    return [(g, [b for b in buys if b["grade"] == g]) for g in GRADES]


def record(before: Mapping[str, Sequence[Row]], history: Mapping[str, Sequence[Row]], steps: Steps) -> Row | None:
    """The last draft's buys graded from the seasons before it only, and what each grade gave, then what each colour gave
    at the price they were expected to go for. None before two seasons have passed."""
    last = max(before, default="")
    if len({r["season"] for rows in until(history, last).values() for r in rows}) < SEASONS:
        return None
    buys = _outcomes(before[last], history, last, steps)
    coloured = [(name, [b for b in buys if b["level"] == key]) for key, name in LEVELS.items()]
    told = lambda named: [_gave(name, side) for name, side in named if side]  # noqa: E731
    return {"season": last, "grades": told(_named(buys)), "levels": told(coloured)}
