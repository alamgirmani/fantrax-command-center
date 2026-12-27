"""The price ladder of every player (kbp.analytics.auction_ladder)."""

import numpy as np
import pytest

from kbp.analytics import auction_ladder as al

LIMITS = {"tiers": [10, 50, 150], "over": [[3, 12, 40], [7, 15, 54], [13, 42, 109], [19, 54, 124]]}


def _cases(n=300, heard=0.6, seed=0):
    """Past players whose points a week follow their record and, by `heard`, something only the room knew."""
    rng, out = np.random.default_rng(seed), []
    for _ in range(n):
        margin, news = rng.normal(60, 90), rng.normal(0, 90)
        bid = float(np.clip(60 + 0.8 * margin + 0.8 * news + rng.normal(0, 25), 1, 500))
        out.append(
            {
                "record": 5.0 + margin / 38,
                "luck": 0.0,
                "pos": "M",
                "finish": 0.6 * margin + heard * news + rng.normal(0, 40),
                "bid": bid,
                "games": 38,
                "grade": "fair",
                "low": False,
                "fair": max(bid * 0.9, 1.0),
            }
        )
    return out


@pytest.fixture(scope="module")
def model():
    return al.learn(_cases(), 5.0)


def _player(margin, fair, grade="fair", games=38):
    known = {"record": 5.0 + margin / 38, "luck": 0.0, "pos": "M", "games": games}
    return {**known, "fair": fair, "grade": grade, "low": False}


def test_a_ladder_goes_from_the_best_colour_to_the_worst_as_the_price_rises(model):
    ladder = al.bands(_player(150, 120.0), model, LIMITS)
    keys, tops = [k for k, _ in ladder], [t for _, t in ladder[:-1]]
    assert keys == [k for k in al.LEVELS if k in keys] and tops == sorted(set(tops)) and ladder[-1] == ("risk", None)
    assert [al.level(ladder, p) for p in (tops[0], tops[0] + 1)] == keys[:2] and al.level(ladder, 999) == "risk"
    assert al.level(ladder, 0.2) == keys[0]  # nothing sells under $1


def test_some_are_worth_a_lot_and_some_not_a_dollar(model):
    good, poor = al.bands(_player(300, 400.0), model, LIMITS), al.bands(_player(-400, 1.0), model, LIMITS)
    assert good[0][0] == "epic" and good[0][1] > 200 and poor == [("risk", None)]
    # the odds alone would let him go further, but players like him cost no more than about his fair price
    assert al.level(al.bands(_player(300, 5.0), model, LIMITS), 60) == "risk"
    # one who has always beaten his price is epic for as long as he is an even bet
    proven = al.bands(_player(100, 100.0, "epic"), model, LIMITS)
    assert proven[0][0] == "epic" and proven[0][1] == al.good_to(al.bands(_player(100, 100.0), model, LIMITS))


def test_no_good_price_is_told_by_the_best_colour_and_never_as_nothing():
    good = [("epic", 20), ("right", 24), ("doubt", 32), ("risk", None)]
    doubt, never = [("doubt", 47), ("warning", 136), ("risk", None)], [("risk", None)]
    assert [al.good_to(x) for x in (good, doubt, never)] == [24, 0, 0]
    assert [al.limit(x) for x in (good, doubt, never)] == [24, 47, 0]
    assert [al.worth(x) for x in (good, doubt, never)] == [
        "good up to $24",
        "no good price, small doubt up to $47",
        "no good price, at your risk at any price",
    ]


def test_what_the_room_pays_is_news_about_the_player(model):
    p = _player(60, 100.0)
    assert model["price"] > 0 and al.expected(p, model, 300) > al.expected(p, model, 10)
    assert al.chance(p, model, 300) < al.chance(p, model, 10)  # and still the more he costs the worse the odds
    assert al.learn(_cases(20), 5.0) is None


def test_the_margin_of_error_grows_with_the_games_on_file_and_everybody_counts():
    rng = np.random.default_rng(3)
    never = [
        {
            "record": 5.0 + m / 38,
            "luck": 0.0,
            "pos": "M",
            "finish": 0.6 * m + rng.normal(0, 4),
            "bid": 0,
            "games": 2,
            "grade": "unproven",
            "low": False,
            "fair": 1.0,
        }
        for m in rng.normal(-60, 20, 200)
    ]
    model = al.learn([*_cases(), *never], 5.0)
    assert al.miss(_player(0, 1.0, games=2), model) < 0.6 < 1.1 < al.miss(_player(0, 1.0), model)
    fringe = _player(-60, 1.0, games=2)

    def sure(p):
        return abs(al.chance(p, model, 1) - 0.5)

    assert sure(fringe) > sure({**fringe, "games": 38})


def test_past_buys_are_coloured_by_the_other_drafts_only():
    told = al.tested({"a": _cases(seed=1), "b": _cases(seed=2)}, 5.0)
    assert sum(r["n"] for r in told) == 600 and told[0]["beat"] > told[-1]["beat"]
    assert al.tested({"a": _cases()}, 5.0) == []


def test_a_player_who_was_low_three_seasons_running_is_red_at_any_price(model):
    ladder = al.bands({**_player(300, 400.0, "epic"), "low": True}, model, LIMITS)
    assert ladder == [("risk", None)] and al.level(ladder, 1) == "risk" and al.good_to(ladder) == 0
    assert al.rules()["low"] == {"points": 6.0, "seasons": 3}
