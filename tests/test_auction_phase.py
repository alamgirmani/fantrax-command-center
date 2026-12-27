"""Epic, middle or value (kbp.analytics.auction_phase)."""

from kbp.analytics import auction_phase as ap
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
    assert ap.epics(SEASONS, DRAFTS) == {"star"}
    assert ap.epics(SEASONS[:2], DRAFTS) == {"star", "faded"}  # what he was before he faded
    assert ap.epics(SEASONS, DRAFTS[:1]) == set() == ap.epics([], DRAFTS)


def test_a_few_games_make_no_season():
    few = Played("2035", {"star": {"pts": 200.0, "gp": 9}}, 38)
    assert ap.epics([few, few], DRAFTS) == set()


def test_a_missed_week_does_not_count_against_an_epic_player():
    hurt = Played("2035", {"star": {"pts": 120.0, "gp": 10}, "faded": {"pts": 99.0, "gp": 10}}, 38)
    out = Played("2036", {}, 38)
    assert ap.epics([*SEASONS[:2], hurt, out], DRAFTS) == {"star"}  # twelve a game in the ten he played


def test_the_label_goes_by_what_the_room_should_pay_and_not_by_the_moment():
    told = ap.phases({f"p{i}": 100.0 - i for i in range(80)}, {"p70"})
    assert [told[p] for p in ("p0", "p59", "p60", "p70")] == ["middle", "middle", "value", "epic"]
    assert set(told.values()) == set(ap.PHASES) == set(ap.says())
