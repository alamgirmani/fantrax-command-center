"""The grades and warnings (kbp.analytics.auction_grades)."""

from kbp.analytics import auction_grades as ag

FLAT = {"free": 5.0, "gain": 2.0, "bend": 1.0}  # a price of $100 usually buys 7 points a week


def _season(filled, bid=None, share=1.0, season="s"):
    return {"season": season, "points": filled, "share": share, "filled": filled, "bid": bid}


def test_a_grade_says_what_the_seasons_prove():
    cases = {
        "proven": [_season(9, 100), _season(8, 50)],
        "overpaid": [_season(7, 300), _season(8, 300)],
        "steady": [_season(7.5), _season(8)],
        "fair": [_season(9), _season(5)],
        "below": [_season(5), _season(6)],
        "unproven": [_season(12, 5), _season(12, share=0.2)],  # one full season is not proof, however good
    }
    assert {name: ag.grade(rows, FLAT) for name, rows in cases.items()} == {name: name for name in ag.GRADES}


def test_a_season_broken_by_injury_does_not_undo_a_player():
    [row] = ag.histories({"s": {"x": (5.0, 0.5)}}, [{"season": "s", "pid": "x", "bid": 90.0}], 6.0)["x"]
    assert row["filled"] == 8.0 and row["bid"] == 90.0
    assert ag.histories({"s": {"gone": (0.0, 0.0)}}, [], 6.0) == {}


def _priced(price, fair, last=None, flop=False):
    return {"rung": price, "fair": fair, "last_price": last, "flop": flop}


def test_the_warnings_name_what_is_wrong():
    assert "2 full seasons" in ag._avoid(_priced(60, 60), "unproven", None, False)[0]
    assert ag._avoid(_priced(10, 5), "unproven", None, False) == []  # a cheap unknown is a fair gamble
    assert "1.5 points a week less" in ag._avoid(_priced(10, 60), "overpaid", -1.5, False)[0]
    assert (
        ag._avoid(_priced(100, 50), "steady", None, False) == ag._avoid(_priced(100, 50), "proven", None, False) == []
    )
    assert len(ag._check(_priced(90, 90, last=10, flop=True), "fair", ag.IDLE)) == 3
    assert ag._check(_priced(90, 90, last=80), "steady", 0) == []


def test_three_seasons_under_six_a_game_are_a_fact_and_not_a_doubt():
    under = [_season(5.9), _season(2.9, share=0.5), _season(4)]
    assert ag.low(under) and "under 6 points a game" in ag._avoid(_priced(1, 1), "below", None, ag.low(under))[0]
    assert not ag.low([*under[:2], _season(3, share=0.5)])  # 6 a game, in the games he played
    assert not ag.low(under[:2]) and not ag.low(
        [*under[:2], _season(0, 5, share=0.0)]
    )  # a season he sat out says nothing
    assert ag.low([_season(9), *under]) and not ag.low([*under, _season(9)])  # his last three are what counts
