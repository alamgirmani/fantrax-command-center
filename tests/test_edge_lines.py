"""Edge Lab line and same-club tests: which line carries the margin, and who fields a keeper-defender pair."""

import pytest

from kbp.analytics import edge_lines, flips
from kbp.domain.rules import week_points


def test_line_gaps_add_up_to_each_official_margin(state):
    # verified lineups reproduce the official score
    index = {w["label"]: i for i, w in enumerate(state["player_weeks"])}
    official = {
        (gw, m[side]): m[f"{side}FPts"] for gw, ms in state["matchups"].items() for m in ms for side in ("home", "away")
    }
    checked = 0
    for gw, lineups in flips.verified_lineups(state).items():
        for mgr, xi in lineups.items():
            total = sum(week_points(state["player_weeks"], index[gw], p) or 0.0 for p in xi)
            assert abs(total - official[(gw, mgr)]) <= flips.VERIFY_TOL
            checked += 1
    assert checked > 0

    # line shares add up to about the whole margin
    board = edge_lines.line_decider(state)
    assert board is not None and board["games"] >= edge_lines.MIN_GAMES
    assert [r["line"] for r in board["lines"]] == list(edge_lines.LINES)
    assert sum(r["share"] for r in board["lines"]) == pytest.approx(1.0, abs=0.1)
    for r in board["lines"]:
        assert r["lo"] <= r["share"] <= r["hi"]
    assert board["top"] == max(board["lines"], key=lambda r: r["share"])["line"]

    # each game line gaps sum to its margin within the verify tolerance
    for gaps, margin in edge_lines.line_gaps(state):
        assert abs(sum(gaps.values()) - margin) <= 2 * flips.VERIFY_TOL


def test_line_decider_waits_for_enough_games(state, monkeypatch):
    monkeypatch.setattr(edge_lines, "MIN_GAMES", 10_000)
    assert edge_lines.line_decider(state) is None


def _row(name, pos, team):
    return {"name": name, "pos": pos, "team": team}


def test_stacks_are_keepers_and_defenders_of_one_club():
    # stacks group keepers and defenders of one club only
    stats = {
        "k": _row("Keeper", "G", "ARS"),
        "d1": _row("Def One", "D", "ARS"),
        "d2": _row("Def Two", "D", "LIV"),
        "m": _row("Mid", "M", "LIV"),
        "d3": _row("Def Three", "D", "ARS"),
    }
    assert edge_lines._stacks(stats, ["k", "d1", "d2", "m", "d3"]) == [
        {"club": "ARS", "players": ["Keeper", "Def One", "Def Three"]}
    ]
    assert edge_lines._stacks(stats, ["d2", "m"]) == []  # a defender and a midfielder are not a stack

    # club stacks reads the latest gameweek by number not by name
    stats = {"k": _row("Keeper", "G", "ARS"), "d": _row("Def", "D", "ARS")}
    state = {
        "player_weeks": [{"label": "GW10", "stats": stats}],
        "starting_xi": {"GW9": {"A": []}, "GW10": {"A": ["k", "d"]}},
        "matchups": {},
    }
    out = edge_lines.club_stacks(state)
    assert out["gw"] == "GW10" and out["holders"] == 1
    assert out["spread_gain"] is None  # no scores yet, so no spread to illustrate with

    # club stacks is none before any xi is stored
    assert edge_lines.club_stacks({"player_weeks": [], "starting_xi": {}}) is None

    # spread gain is small and positive for the weaker side
    gain = edge_lines.spread_gain(20.0, gap=5)
    assert 0 < gain < 0.05
    assert edge_lines.spread_gain(20.0, gap=0) == pytest.approx(0.0)  # level sides gain nothing
    assert edge_lines.spread_gain(0.0) == 0.0
