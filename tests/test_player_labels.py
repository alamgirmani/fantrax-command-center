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


def test_underrated_is_unlucky_worth_having_and_to_be_had():
    frame = pd.DataFrame([{"pid": "p0", "gw": 1, "pos": "M", "played": 1, "fp": 9.0}])
    told = {f"p{i}": {"less": [], "word": "unlucky" if i < 4 else None, "luck": -1.0} for i in range(5)}
    told["p5"] = {"less": ["luck", "level"], "word": "less", "luck": 3.0}
    players = [
        {"pid": f"p{i}", "pos": "M", "ppg": 3.0 if i == 3 else 9.0, "plays": 1.0, "week": 9.0,
         "owner": "wire" if i == 0 else "Ann"}
        for i in range(6)
    ]  # fmt: skip
    board = {"players": players, "free": {"M": {"week": 6.0}}}
    rows = pl.labelled(board, Weeks(frame), told, {"p1": 25.0, "p2": 26.0, "p3": 1.0})
    # free; bought for $25; bought for more; cheap but worth less than a free player; not unlucky; one to expect less of
    assert ["underrated" in r["labels"] for r in rows] == [True, True, False, False, False, False]
    assert rows[5]["labels"] == ["less"] and rows[5]["why"] == [
        "lucky with goals and assists",
        "far above his own level",
    ]


def test_the_forecast_carries_the_labels(board_data):
    pf = board_data["player_forecast"]
    assert pf["cheap"] == pl.CHEAP and set(pf["labels"]) == set(pl.LABELS)
    assert not any(r["labels"] for r in pf["players"] if r["pos"] == "G")
    assert all(("less" in r["labels"]) == (len(r["why"]) >= 2) for r in pf["players"])
    assert {r["pid"] for r in pf["players"] if "less" in r["labels"]} <= set(pf["less"])
