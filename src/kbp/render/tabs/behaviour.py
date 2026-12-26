"""Managers tab: everything the boards say about each manager, in one place. The results and tells come from
`manager_report`, the buying habits from `auction_habits`, what they kept from `auction_kept`, the wire from
`behaviour`, the money from `efficiency`, the lineups from `edge_lab` and `player_science`, the drafts from the auction
boards; the markup is templates/behaviour.html.j2. This page only puts each manager's rows side by side. Nothing here
computes."""

from collections.abc import Mapping, Sequence
from typing import Any

from kbp.analytics.season import Season
from kbp.records import Row
from kbp.render.jinja_env import ENV


def _by(rows: Sequence[Row] | None) -> dict[str, Row]:
    return {r["manager"]: r for r in rows or []}


def together(boards: Mapping[str, Any]) -> list[Row]:
    """One row per manager, in the report's order, holding his row from every board that has one."""
    b, edge, report = boards["behaviour"], boards["edge_lab"], boards["manager_report"]
    curves = (boards.get("auction_prices") or {}).get("curves") or {}
    parts = {
        "report": _by(report["managers"] if report else None),
        "chase": _by(b["hot_hand"]["managers"]),
        "moves": _by(b["moves"]["managers"]),
        "market": _by(b["market"]["managers"]),
        "lost": _by(b["bid_loss"]),
        "habits": _by(b["traits"]["managers"]),
        "money": _by(boards["efficiency"]["teams"]),
        "rescue": _by((edge["rescue"] or {}).get("managers")),
        "stacks": _by((edge["stacks"] or {}).get("managers")),
        "slots": _by(boards["player_science"]["slot_edge"]["misslots"]),
        "buys": _by(curves.get("managers")),
    }
    names = list(parts["report"]) or sorted(parts["chase"])
    return [{"manager": m, **{key: rows.get(m) for key, rows in parts.items()}} for m in names]


def build_page(season: Season, boards: Mapping[str, Any]) -> str:
    prices, sim = boards.get("auction_prices"), boards.get("auction_sim")
    return ENV.get_template("behaviour.html.j2").render(
        b=boards["behaviour"],
        report=boards["manager_report"],
        habits=boards["auction_habits"],
        kept=boards["auction_kept"],
        rows=together(boards),
        edge=boards["edge_lab"],
        curves=prices["curves"] if prices else None,
        sim=sim,
        user=season.league.user_team,
    )
