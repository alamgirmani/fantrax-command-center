"""Edge Lab boards: wording flags, golden numbers on the frozen GW9 state, and the form model they lean on."""

import json

import numpy as np
import pytest

from kbp import boards
from kbp.analytics import edge_core, edge_form, edge_lab


def test_small_helpers():
    # dna view sums shares by verdict
    dna = [
        {"cat": "G", "share": 0.1, "r": 0.05, "verdict": "noise", "costs": False},
        {"cat": "TkW", "share": 0.3, "r": 0.6, "verdict": "repeats", "costs": False},
        {"cat": "YC", "share": 0.05, "r": 0.2, "verdict": "partly", "costs": True},
        {"cat": "GAD", "share": 0.2, "r": 0.7, "verdict": "repeats", "costs": True},
    ]
    v = edge_lab._dna_view(dna)
    assert v["luck_share"] == pytest.approx(0.25) and v["repeat_share"] == pytest.approx(0.75)  # of what earns points
    assert [r["read"] for r in v["rows"]] == ["mostly luck", "repeats", "partly repeats", "repeats"]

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


def test_what_is_said_of_a_way_to_tell_the_next_game_follows_its_miss(board_data):
    """The page once said for good that a season average is worse than ignoring the player, after it no longer was."""
    base = 6.8
    assert [edge_form._against(m, base) for m in (6.5, 6.75, 6.85, 7.1)] == [
        "better than",
        "about as well as",
        "about as well as",
        "worse than",
    ]
    told = board_data["edge_form"]["windows"]
    misses = {r["label"]: r for r in told["rows"]}
    average, raw = misses["Position average (ignore the player)"], misses["Season average, raw"]
    assert told["raw"] == {"miss": raw["all"], "read": edge_form._against(raw["all"], average["all"])}
    assert told["used"] == min(r["all"] for r in told["rows"]) and told["last3"] == misses["Last 3 games, raw"]["all"]


def test_what_takes_points_away_is_marked(state):
    """That goals against repeat is no reason to want them."""
    costs = {r["cat"]: r["costs"] for r in edge_lab.board(state)["dna"]["rows"]}
    assert costs["GAD"] and costs["DIS"] and not costs["KP"] and not costs["G"]
