"""The price ladder of every player (kbp.analytics.auction_ladder)."""

import pytest

from kbp.analytics import auction_ladder as al

TIER = al.tiers([10.0, 20.0, 30.0, 40.0, 60.0, 80.0, 100.0, 200.0])


def _player(price, low=False, epic=False):
    return {"price": price, "low": low, "epic": epic}


def test_a_ladder_steps_past_the_rational_price_in_dollars_by_tier():
    assert TIER["splits"] == [28.0, 50.0, 85.0] and TIER["middle"] == [15.0, 35.0, 70.0, 150.0]
    dear, cheap = al.bands(_player(100.5), TIER), al.bands(_player(12.0), TIER)
    assert dear == [("steal", 25), ("right", 100), ("doubt", 175), ("warning", 325), ("risk", None)]
    assert cheap == [("steal", 4), ("right", 12), ("doubt", 19), ("warning", 34), ("risk", None)]
    assert al.bands(_player(1.0), TIER)[0] == ("right", 1)  # nobody is a steal under a dollar
    assert [al.level(dear, p) for p in (0.2, 25, 26, 100, 101, 999)] == [
        "steal", "steal", "right", "right", "doubt", "risk"]  # fmt: skip


def test_three_low_seasons_are_red_and_an_epic_player_never_is():
    low, epic = al.bands(_player(100.0, low=True), TIER), al.bands(_player(100.0, epic=True), TIER)
    assert low == [("risk", None)] and epic == [("steal", 25), ("right", None)]
    assert {al.level(epic, p) for p in range(1, 1000, 7)} == {"steal", "right"}
    assert al.bands(_player(100.0, low=True, epic=True), TIER) == low  # what he did stands over the label


def test_what_he_is_good_for_is_told_in_words():
    ladders = [al.bands(p, TIER) for p in (_player(24.0), _player(24.0, low=True), _player(24.0, epic=True))]
    assert [al.good_to(x) for x in ladders] == [24, 0, 16]
    assert [al.past(x, 30.0) for x in ladders] == [6.0, 29.0, 0.0] and al.past(ladders[1], 1.0) == 0
    assert [al.worth(x, 24.4) for x in ladders] == [
        "good up to $24",
        "at your risk at any price",
        "good at any price, worth $24",
    ]


def test_a_dollar_gives_a_dollar_back_on_average():
    bought = [
        {"pid": "a", "bid": 10.0, "finish": 30.0},
        {"pid": "b", "bid": 70.0, "finish": 10.0},
        {"pid": "c", "bid": 20.0, "finish": -5.0},
    ]
    ladders = {"a": al.bands(_player(30.0), TIER), "b": al.bands(_player(30.0), TIER)}
    [steal, warning] = al.tested([bought], [ladders])
    assert (steal["key"], steal["back"], steal["flop"]) == ("steal", pytest.approx(7.5), 0.0)
    assert (warning["key"], warning["back"]) == ("warning", pytest.approx(25 / 70))  # nobody without a ladder counts
