"""The shapes of the Auction tab's charts: where each buy, curve and grid line goes. The numbers come from the
`auction_prices` board (kbp.analytics.auction_curves); templates/auction_curves.html.j2 draws them."""

import math
from collections.abc import Mapping, Sequence
from typing import Any, Final

from kbp.analytics.auction_curves import price_at, usually

type Box = tuple[float, float, float, float]  # left, right, top, bottom of the plot inside its drawing

FALL: Final[Box] = (40, 372, 12, 184)
MAP: Final[Box] = (48, 884, 30, 480)
LADDER: Final[Box] = (44, 740, 12, 250)
MONEY_STEP: Final = 100  # dollars between grid lines
POINT_STEP: Final = 3  # points a week between grid lines: two of them fall on the group limits
TICKS: Final = (1, 5, 25, 75, 200, 500)
PICKS: Final = (1, 30, 60, 90, 120, 150, 180)
STEPS: Final = 60  # points the usual-return curve is drawn through


def _across(v: float, high: float, box: Box) -> float:
    return round(box[0] + v / high * (box[1] - box[0]), 1)


def _up(v: float, high: float, box: Box) -> float:
    return round(box[3] - v / high * (box[3] - box[2]), 1)


def _dot(b: Mapping[str, Any], x: float, y: float) -> dict[str, Any]:
    tip = (
        f"{b['name']} ({b['pos']}), {b['season']}: pick {b['pick']}, {b['manager']} paid ${b['bid']:.0f} for "
        f"{b['points']:.1f} points a week; that price usually buys {b['points'] - b['over']:.1f}"
    )
    return {"x": x, "y": y, "level": b["group"].split("_")[1], "tip": tip}


def _top(values: Sequence[float], step: int) -> int:
    return math.ceil(max(values) / step) * step


def _frame(picks: int, top: int, step: int, unit: str, box: Box = FALL) -> dict[str, Any]:
    return {
        "box": box,
        "rows": [{"y": _up(v, top, box), "label": f"{unit}{v}"} for v in range(0, top + 1, step)],
        "columns": [{"x": _across(n, picks, box), "label": n} for n in PICKS if n <= picks],
    }


def _path(points: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def _panel(
    curve: Mapping[str, Any], buys: Sequence[Mapping[str, Any]], picks: int, money: int, points: int
) -> dict[str, Any]:
    """One draft's two drawings: `paid` with the average price of the stars and of the rest as it went, `gave` with the
    average points of each run of picks."""
    last, mine = curve["last"], [(b, _across(b["pick"], picks, FALL)) for b in buys if b["season"] == curve["season"]]

    def line(who: str) -> str:
        return _path([(_across(n, picks, FALL), _up(p, money, FALL)) for n, p in curve["split"][who]["line"]])

    def middle(r: Mapping[str, Any]) -> float:
        return min((r["from"] + r["to"]) / 2, last)

    gave = [(_across(middle(r), picks, FALL), _up(r["points"], points, FALL)) for r in curve["runs"]]
    return {
        "season": curve["season"],
        "stars": line("stars"),
        "rest": line("rest"),
        "points": _path(gave),
        "paid": [_dot(b, x, _up(b["bid"], money, FALL)) for b, x in mine],
        "gave": [_dot(b, x, _up(b["points"], points, FALL)) for b, x in mine],
    }


def falls(board: Mapping[str, Any]) -> dict[str, Any]:
    """By pick, on the same scales for every draft: what was paid, and the points a week it bought."""
    buys, picks = board["buys"], max(c["last"] for c in board["curves"])
    money, points = _top([b["bid"] for b in buys], MONEY_STEP), _top([b["points"] for b in buys], POINT_STEP)
    return {
        "money": _frame(picks, money, MONEY_STEP, "$"),
        "points": _frame(picks, points, POINT_STEP, ""),
        "each": [_panel(c, buys, picks, money, points) for c in board["curves"]],
    }


def ladder(ladders: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Every draft lined up from the dearest down, on one scale: the prices paid, and the curve through each."""
    longest, top = max(len(r["bids"]) for r in ladders), _top([b for r in ladders for b in r["bids"]], MONEY_STEP)

    def at(n: float, v: float) -> tuple[float, float]:
        return (_across(n, longest, LADDER), _up(v, top, LADDER))

    each = [
        {
            "season": r["season"],
            "dots": [at(n, b) for n, b in enumerate(r["bids"], 1)],
            "line": _path([at(n, v) for n, v in enumerate(price_at(r["curve"], range(1, len(r["bids"]) + 1)), 1)]),
        }
        for r in ladders
    ]
    return {"frame": _frame(longest, top, MONEY_STEP, "$", LADDER), "each": each}


def value_map(board: Mapping[str, Any]) -> dict[str, Any]:
    """Every buy by what it cost (across, on a doubling scale so $3 and $300 both show) and the points a week it gave
    (up), with the line of what each price usually buys."""
    left, right, _, bottom = MAP
    high, top = max(b["bid"] for b in board["buys"]) * 1.25, _top([b["points"] for b in board["buys"]], POINT_STEP)
    span = math.log(high / 0.8)

    def x(v: float) -> float:
        return round(left + math.log(max(v, 1) / 0.8) / span * (right - left), 1)

    def y(v: float) -> float:
        return _up(v, top, MAP)

    prices = [high ** (k / STEPS) for k in range(STEPS + 1)]
    lines = {
        "cheap": x(board["cheap"]),
        "dear": x(board["dear"]),
        "star": y(board["star"]),
        "starter": y(board["starter"]),
    }
    return {
        "box": MAP,
        **lines,
        "dots": [_dot(b, x(b["bid"]), y(b["points"])) for b in board["buys"]],
        "columns": [{"x": x(t), "label": t} for t in TICKS if t < high],
        "rows": [{"y": y(v), "label": v} for v in range(0, top + 1, POINT_STEP)],
        "usual": _path([(x(p), y(usually(board["rate"], p))) for p in prices]),
        "zones": _zones(board["groups"], (left, lines["cheap"], lines["dear"]), (MAP[2], lines["star"], bottom - 40)),
    }


def _zones(groups: Sequence[Mapping[str, Any]], across: Sequence[float], down: Sequence[float]) -> list[dict[str, Any]]:
    """The name and count written in the corner of each group's part of the map."""
    column, row = (
        dict(zip(("low", "mid", "dear"), across, strict=True)),
        dict(zip(("star", "fair", "poor"), down, strict=True)),
    )
    out = []
    for g in groups:
        cost, gave = g["key"].split("_")
        out.append({"x": column[cost] + 8, "y": row[gave] + 17, "label": g["label"].split(", ")[1], "n": g["n"]})
    return out
