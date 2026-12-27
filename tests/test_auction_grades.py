"""The grades and warnings (kbp.analytics.auction_grades)."""

from kbp.analytics import auction_grades as ag


def _season(filled, bid=None, share=1.0, season="s"):
    return {"season": season, "points": filled, "share": share, "filled": filled, "bid": bid}


def test_a_grade_says_what_the_seasons_gave_whatever_he_cost():
    cases = {
        "steady": [_season(7.5, 400), _season(8, 1)],
        "fair": [_season(9), _season(5)],
        "below": [_season(5), _season(6)],
        "unproven": [_season(12, 5), _season(12, share=0.2)],  # one full season is not proof, however good
    }
    assert {name: ag.grade(rows) for name, rows in cases.items()} == {name: name for name in ag.GRADES}


def test_a_season_broken_by_injury_does_not_undo_a_player():
    [row] = ag.histories({"s": {"x": (5.0, 0.5)}}, [{"season": "s", "pid": "x", "bid": 90.0}], 6.0)["x"]
    assert row["filled"] == 8.0 and row["bid"] == 90.0
    assert ag.histories({"s": {"gone": (0.0, 0.0)}}, [], 6.0) == {}


def _priced(price, fair, last=None, flop=False):
    return {"rung": price, "fair": fair, "last_price": last, "flop": flop}


def test_the_warnings_name_what_is_wrong():
    assert "2 full seasons" in ag._weak("unproven") and ag._weak("steady") is ag._weak("fair") is None
    assert "starter" in ag._weak("below")
    rows = [{"pid": p, **_priced(90, 90, flop=p == "dear")} for p in ("dear", "fit")]
    told = ag.graded(rows, {}, {"dear": ag.IDLE, "fit": ag.IDLE - 1})
    assert [(told[p]["out"], len(told[p]["check"])) for p in ("dear", "fit")] == [(ag.IDLE, 1), (None, 0)]


def test_three_seasons_under_six_a_game_are_a_fact_and_not_a_doubt():
    under = [_season(5.9), _season(2.9, share=0.5), _season(4)]
    [him] = ag.graded([{"pid": "x", **_priced(1, 1)}], {"x": under}, {}).values()
    assert him["low"] and "under 6 points a game" in him["avoid"][0] and him["weak"] is None  # told once
    assert not ag.low([*under[:2], _season(3, share=0.5)])  # 6 a game, in the games he played
    assert not ag.low(under[:2]) and not ag.low(
        [*under[:2], _season(0, 5, share=0.0)]
    )  # a season he sat out says nothing
    assert ag.low([_season(9), *under]) and not ag.low([*under, _season(9)])  # his last three are what counts
