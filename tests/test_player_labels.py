"""The words on the player forecast (kbp.analytics.player_labels)."""

import numpy as np
import pandas as pd

from kbp.analytics import outlook
from kbp.analytics import player_labels as pl
from kbp.analytics.player_rates import Weeks


def test_a_swing_is_read_against_what_is_usual_for_the_points():
    rng = np.random.default_rng(1)
    points = {f"p{i}": list(rng.normal(5 + i, 1 + i / 5, 40)) for i in range(20)}
    points["calm"] = [14.0, 15.0, 16.0] * 10
    calm, _ = outlook.ends(pl.swings(points))
    assert "calm" in calm and "p0" not in calm  # p0 swings less in points, but as much as his level does
    assert pl.swings({"a": [1.0, 2.0]}) == {}


def test_steady_players_are_followed_from_the_middle_of_the_season():
    rng = np.random.default_rng(3)
    rows = [
        {"pid": f"p{i:02}", "gw": gw, "pos": "M", "played": 1, "fp": 6 + rng.normal(0, 1 + i % 5)}
        for i in range(60)
        for gw in range(1, 13)
    ]
    assert pl.still_steady(Weeks(pd.DataFrame(rows))) > 0.6
    assert pl.still_steady(Weeks(pd.DataFrame(rows[:36]))) is None  # three players tell nothing


def test_a_label_says_why():
    frame = pd.DataFrame([{"pid": "p0", "gw": 1, "pos": "M", "played": 1, "fp": 9.0}])
    told = {"p0": {"less": ["luck", "level"], "word": "less"}, "p1": {"less": ["luck"], "word": None}}
    board = {"players": [{"pid": f"p{i}", "pos": "M", "week": 9.0} for i in range(3)], "free": {"M": {"week": 6.0}}}
    rows = pl.labelled(board, Weeks(frame), told)
    assert [r["labels"] for r in rows] == [["less"], [], []]
    assert [r["why"] for r in rows] == [
        ["lucky with goals and assists", "far above his own level"], ["lucky with goals and assists"], [],
    ]  # fmt: skip


def test_the_forecast_carries_the_labels(board_data):
    pf = board_data["player_forecast"]
    assert set(pf["labels"]) == set(pl.LABELS)
    assert not any(r["labels"] for r in pf["players"] if r["pos"] == "G")
    assert all(("less" in r["labels"]) == (len(r["why"]) >= 2) for r in pf["players"])
    assert {r["pid"] for r in pf["players"] if "less" in r["labels"]} <= set(pf["less"])
