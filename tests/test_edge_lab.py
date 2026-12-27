"""Edge Lab boards: wording flags, golden numbers on the frozen GW9 state, and the form model they lean on."""

import json

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import edge_core, edge_lab


def test_small_helpers():
    # dna view sums shares by verdict
    dna = [
        {"cat": "G", "share": 0.1, "r": 0.05, "verdict": "noise"},
        {"cat": "TkW", "share": 0.3, "r": 0.6, "verdict": "repeats"},
        {"cat": "YC", "share": 0.05, "r": 0.2, "verdict": "partly"},
    ]
    v = edge_lab._dna_view(dna)
    assert v["luck_share"] == pytest.approx(0.1) and v["repeat_share"] == pytest.approx(0.3)
    assert (v["goals_r"], v["yellow_r"]) == (0.05, 0.2)
    assert [r["read"] for r in v["rows"]] == ["mostly luck", "repeats", "partly repeats"]

    # corr needs eight points and some spread
    xs = list(range(10))
    assert edge_core.corr(xs, [2 * v for v in xs]) == pytest.approx(1.0)
    assert edge_core.corr(xs[:7], xs[:7]) is None  # too few points
    assert edge_core.corr(xs, [1] * 10) is None  # no spread

    # to json converts numpy values
    out = json.loads(boards.to_json({"a": np.float64(1.5), "b": np.int64(3), "c": np.arange(2)}))
    assert out == {"a": 1.5, "b": 3, "c": [0, 1]}


def test_the_edge_boards_match_their_goldens(state, golden, board_data):
    # edge board matches golden
    golden("edge_lab_gw9", edge_lab.board(state))

    # edge form board matches golden
    golden("edge_form_gw9", board_data["edge_form"])


def test_the_rate_every_page_uses_beats_what_it_is_compared_with(board_data):
    told = board_data["edge_form"]["windows"]
    misses = {r["label"]: r["all"] for r in told["rows"]}
    used = misses.pop("The player forecast's rate, which every page uses")
    average = misses["Position average (ignore the player)"]
    assert used < min(misses.values()) and told["vsBase"][0] == pytest.approx(average - used, abs=0.1)
