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
DRAFTS = [
    {"season": "2025-26", "manager": "m0", "pid": "a", "bid": 90.0},
    {"season": "2025-26", "manager": "m1", "pid": "c", "bid": 10.0},
]


def test_every_point_and_dollar_is_counted_once():
    board = sp.board(DRAFTS, {"2025-26": SCORED}, {"2025-26": 38}, 100)
    [s], now = board["seasons"], board["now"]
    assert (s["points"], s["sold"], s["left"], s["unspent"]) == (600.0, 2, 260.0, 100.0)
    assert s["bought"] == pytest.approx(340 / 600)
    for parts in (now["positions"], now["clubs"]):
        assert sum(p["points"] for p in parts) == pytest.approx(1) and sum(p["money"] for p in parts) == pytest.approx(
            1
        )
    leeds = now["clubs"][0]
    assert (leeds["name"], leeds["n"], leeds["money"]) == ("LEE", 1, 0.1) and leeds["bought"] == pytest.approx(40 / 320)
    assert [p["name"] for p in now["unbought"]] == ["LEE D", "ARS G"] and s["steady"] == 1  # 280 over 38 weeks is 7.4


def test_the_card_tells_the_latest_season_in_full_and_has_an_empty_state(season):
    board = boards.BOARDS["auction_split"].compute(season)
    assert [s["season"] for s in board["seasons"]] == ["2026-27", "2025-26", "2024-25"]
    page = ENV.get_template("auction_split.html.j2").render(split=board)
    assert page.count("The best nobody bought") == 1 and "2026-27 by position and club" in page and "None" not in page
    assert sp.board([], {}, {}, 100) is None and "on file yet" in ENV.get_template("auction_split.html.j2").render(
        split=None
    )


def test_a_lean_is_told_only_when_every_auction_had_it():
    def season(**gaps):
        parts = [{"name": n, "money": 0.2 + gap, "points": 0.2} for n, gap in gaps.items()]
        return {
            "clubs": [p for p in parts if p["name"].isupper()],
            "positions": [p for p in parts if p["name"] == "Def"],
        }

    one = season(ARS=0.09, CHE=0.02, NEW=0.08, Def=-0.16)
    told = sp._leans([one, season(ARS=0.11, CHE=0.06, Def=-0.24)])  # NEW was not in the league the other time
    assert [(r["name"], r["club"]) for r in told] == [("ARS", True), ("Def", False)]
    assert (told[0]["low"], told[0]["high"]) == pytest.approx((0.09, 0.11))
    assert sp._leans([one]) == []
