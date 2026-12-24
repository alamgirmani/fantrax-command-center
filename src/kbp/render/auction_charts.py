"""The shapes of the Auction tab's charts: where each buy, curve and grid line goes. The numbers come from the
`auction_prices` board (kbp.analytics.auction_curves); templates/auction_curves.html.j2 draws them."""

import math
from collections.abc import Mapping, Sequence
from typing import Any, Final

from kbp.analytics.auction_curves import earned, price_at

type Box = tuple[float, float, float, float]  # left, right, top, bottom of the plot inside its drawing

FALL: Final[Box] = (40, 372, 12, 214)
COMPARE: Final[Box] = (44, 640, 14, 236)
MAP: Final[Box] = (48, 884, 16, 480)
STEP: Final = 100  # dollars between the grid lines of the falling charts
TICKS: Final = (1, 5, 25, 75, 200, 500)
PICKS: Final = (1, 30, 60, 90, 120, 150, 180)


def _buy(b: Mapping[str, Any], x: float, y: float) -> dict[str, Any]:
    tip = f"{b['name']} ({b['pos']}), {b['season']}: pick {b['pick']}, {b['manager']} paid ${b['bid']:.0f}, returned ${b['value']:.0f}"
    return {"x": round(x, 1), "y": round(y, 1), "paid": earned(b["bid"], b["value"]), "tip": tip}


def _across(v: float, high: float, box: Box) -> float:
    return box[0] + v / high * (box[1] - box[0])


def _up(v: float, high: float, box: Box) -> float:
    return box[3] - v / high * (box[3] - box[2])


def _line(curve: Mapping[str, Any], picks: float, top: float, box: Box) -> str:
    ns = range(1, curve["last"] + 1)
    return " ".join(f"{_across(n, picks, box):.1f},{_up(p, top, box):.1f}" for n, p in zip(ns, price_at(curve, ns), strict=True))  # fmt: skip


def _frame(picks: float, top: float, box: Box) -> dict[str, Any]:
    return {
        "box": box,
        "rows": [{"y": round(_up(v, top, box), 1), "label": v} for v in range(0, int(top) + 1, STEP)],
        "columns": [{"x": round(_across(n, picks, box), 1), "label": n} for n in PICKS if n <= picks],
    }


def falls(board: Mapping[str, Any]) -> dict[str, Any]:
    """Each draft's bids with its curve, all on one scale, and the curves alone on one chart."""
    picks = max(c["last"] for c in board["curves"])
    top = math.ceil(max(b["bid"] for b in board["buys"]) / STEP) * STEP
    each = []
    for c in board["curves"]:
        dots = [_buy(b, _across(b["pick"], picks, FALL), _up(b["bid"], top, FALL)) for b in board["buys"] if b["season"] == c["season"]]  # fmt: skip
        each.append({"season": c["season"], "dots": dots, "line": _line(c, picks, top, FALL)})
    lines = [{"season": c["season"], "line": _line(c, picks, top, COMPARE)} for c in board["curves"]]
    return {
        "frame": _frame(picks, top, FALL),
        "each": each,
        "all": {"frame": _frame(picks, top, COMPARE), "lines": lines},
    }


def _log(v: float, low: float, high: float, start: float, end: float) -> float:
    return start + math.log(v / low) / math.log(high / low) * (end - start)


def value_map(board: Mapping[str, Any]) -> dict[str, Any]:
    """Every buy by what it cost (across) and what it returned (up), on doubling scales so $3 and $300 both show. On
    the diagonal a buy returned its price."""
    left, right, top, bottom = MAP
    high = max(max(b["bid"], b["value"]) for b in board["buys"]) * 1.25
    x = lambda v: round(_log(v, 0.8, high, left, right), 1)  # noqa: E731
    y = lambda v: round(_log(v, 0.8, high, bottom, top), 1)  # noqa: E731
    return {
        "box": MAP, "dots": [_buy(b, x(max(b["bid"], 1)), y(b["value"])) for b in board["buys"]],
        "ticks": [{"x": x(t), "y": y(t), "label": t} for t in TICKS if t < high],
        "cheap": x(board["cheap"]), "dear": x(board["dear"]), "even": {"x": x(high), "y": y(high)},
        "zones": _zones({g["key"]: g for g in board["groups"]}, (left + 8, x(board["cheap"]) + 8, x(board["dear"]) + 8)),
    }  # fmt: skip


def _zones(groups: Mapping[str, Any], starts: Sequence[float]) -> list[dict[str, Any]]:
    """The names written on the map: each cost band's best group at the top and its worst at the bottom."""
    top, bottom = MAP[2] + 14, MAP[3] - 42
    places = (("low_epic", 0, top), ("fair_good", 1, top), ("dear_paid", 2, top),
              ("low_none", 0, bottom), ("fair_poor", 1, bottom), ("dear_poor", 2, bottom))  # fmt: skip
    return [
        {
            "x": starts[band],
            "y": y,
            "cost": groups[k]["label"].split(", ")[0],
            "came": groups[k]["label"].split(", ")[1],
            "n": groups[k]["n"],
        }
        for k, band, y in places
    ]
