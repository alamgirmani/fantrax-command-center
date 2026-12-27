"""What kind of player he is (kbp.analytics.auction_type)."""

import pytest

from kbp.analytics import auction_type as at
from kbp.analytics.auction_given import Played


def _season(year, **a_game):
    return Played(str(year), {p: {"pts": v * 30, "gp": 30} for p, v in a_game.items()}, 38)


SEASONS = [
    _season(2031, star=12.0, cheap=12.0, faded=12.0),
    _season(2032, star=13.0, cheap=13.0, faded=13.0),
    _season(2033, star=5.0, cheap=12.0, faded=8.0),
    _season(2034, star=12.0, cheap=12.0, faded=8.0),
]
DRAFTS = [
    {"pid": p, "bid": b}
    for p, bids in {"star": (300, 250), "cheap": (300, 200), "faded": (300, 250)}.items()
    for b in bids
]


def test_an_epic_player_delivers_and_costs_every_time():
    assert at.epics(SEASONS, DRAFTS) == {"star"}
    assert at.epics(SEASONS[:2], DRAFTS) == {"star", "faded"}  # what he was before he faded
    assert at.epics(SEASONS, DRAFTS[:1]) == set() == at.epics([], DRAFTS)


def test_a_few_games_make_no_season():
    few = Played("2035", {"star": {"pts": 200.0, "gp": 9}}, 38)
    assert at.epics([few, few], DRAFTS) == set()


def test_a_missed_week_does_not_count_against_an_epic_player():
    hurt = Played("2035", {"star": {"pts": 120.0, "gp": 10}, "faded": {"pts": 99.0, "gp": 10}}, 38)
    out = Played("2036", {}, 38)
    assert at.epics([*SEASONS[:2], hurt, out], DRAFTS) == {"star"}  # twelve a game in the ten he played


def _type(*seasons, pos="M", epic=(), defends=0.0):
    """The type of a player who gave so many points a game in so many games of each season of 40 weeks, oldest first."""
    played = [
        Played(str(2031 + i), {"he": {"pts": a * n, "gp": n}} if n else {}, 40) for i, (a, n) in enumerate(seasons)
    ]
    return at.types({"he": pos}, set(epic), played, {"he": defends})["he"]


@pytest.mark.parametrize(
    ("kind", "seasons"),
    [
        ("star", [(10.0, 24)]),
        ("solid", [(9.9, 24)]),
        ("solid", [(7.0, 24)]),
        ("fragile", [(7.0, 23)]),
        ("fragile", [(12.0, 23)]),  # before star
        ("regular", [(6.9, 40)]),
        ("regular", [(5.5, 14)]),
        ("filler", [(5.4, 40)]),
        ("filler", [(12.0, 13)]),  # hardly played, and nothing before
        ("comeback", [(7.0, 20), (12.0, 13)]),
        ("comeback", [(7.0, 20), (0.0, 0)]),
        ("filler", [(6.9, 20), (12.0, 13)]),
        ("comeback", [(9.0, 10), (4.0, 10), (6.0, 40)]),
        ("regular", [(8.9, 8), (6.0, 40)]),
        ("regular", [(12.0, 7), (6.0, 40)]),  # too few games to be a season
        ("solid", [(12.0, 30), (8.0, 40)]),  # last season was good: it says enough
        ("unknown", [(12.0, 4)]),
        ("comeback", [(12.0, 4), (12.0, 1)]),
        ("unknown", [(0.0, 0)]),
    ],
)
def test_each_rule_holds_from_its_line_on_and_the_first_that_fits_counts(kind, seasons):
    assert _type(*seasons) == kind


def test_a_good_season_made_by_defending_is_an_anchors_but_a_star_is_a_star():
    assert _type((8.0, 30), defends=0.5) == "anchor" and _type((8.0, 30), defends=0.49) == "solid"
    assert _type((10.0, 30), defends=0.9) == "star" and _type((8.0, 20), defends=0.9) == "fragile"


def test_keeper_comes_first_and_epic_before_all_the_rest():
    assert _type((12.0, 40), pos="G", epic={"he"}) == "keeper"
    assert _type((12.0, 2), epic={"he"}) == "epic"
    assert set(at.TYPES) == set(at.says())


def test_what_cost_him_points_does_not_count_towards_the_share_from_defending():
    rules = {"OF": {"default": {"G": 9, "TkW": 1, "CS": 4, "DIS": -1, "YC": -2}, "M": {"CS": 1}}}
    line = {"G": 1.0, "TkW": 6.0, "CS": 3.0, "DIS": 5.0, "YC": 5.0}
    told = at.defending({"m": {"pos": "M", **line}, "d": {"pos": "D", **line}, "idle": {"pos": "F"}}, rules)
    assert told == {"m": 0.5, "d": 18 / 27, "idle": 0.0}
