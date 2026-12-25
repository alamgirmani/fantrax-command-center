"""Where the points are and where the auction's money goes (kbp.analytics.auction_split)."""

import pytest

from kbp import boards
from kbp.analytics import auction_split as sp
from kbp.render.jinja_env import ENV


def _man(club, pos, pts):
    return {"name": f"{club} {pos}", "club": club, "pos": pos, "pts": pts}


SCORED = {
    "a": _man("ARS", "M", 300.0),
    "b": _man("LEE", "D", 280.0),
    "c": _man("LEE", "D", 40.0),
    "d": _man("ARS", "G", -20.0),
}
DRAFTS = [{"season": "2025-26", "manager": "m0", "pid": "a", "bid": 90.0}, {"season": "2025-26", "manager": "m1", "pid": "c", "bid": 10.0}]  # fmt: skip


def test_every_point_and_dollar_is_counted_once():
    [s] = sp.board(DRAFTS, {"2025-26": SCORED}, {"2025-26": 38}, 100)["seasons"]
    assert (s["points"], s["sold"], s["left"], s["unspent"]) == (600.0, 2, 260.0, 100.0)
    assert s["bought"] == pytest.approx(340 / 600)
    for parts in (s["positions"], s["clubs"]):
        assert sum(p["points"] for p in parts) == pytest.approx(1) and sum(p["money"] for p in parts) == pytest.approx(
            1
        )
    leeds = s["clubs"][0]
    assert (leeds["name"], leeds["n"], leeds["money"]) == ("LEE", 1, 0.1) and leeds["bought"] == pytest.approx(40 / 320)
    assert [p["name"] for p in s["unbought"]] == ["LEE D", "ARS G"] and s["steady"] == 1  # 280 over 38 weeks is 7.4


def test_the_card_has_a_panel_a_season_and_an_empty_state(season):
    board = boards.BOARDS["auction_split"].compute(season)
    assert [s["season"] for s in board["seasons"]] == ["2026-27", "2025-26", "2024-25"]
    page = ENV.get_template("auction_split.html.j2").render(split=board)
    assert page.count("data-panel=") == 3 and page.count(" hidden") == 2 and "None" not in page
    assert sp.board([], {}, {}, 100) is None and "on file yet" in ENV.get_template("auction_split.html.j2").render(
        split=None
    )
