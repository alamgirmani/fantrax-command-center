"""The grades and warnings (kbp.analytics.auction_grades)."""

from kbp.analytics import auction_grades as ag

FLAT = {"free": 5.0, "gain": 2.0, "bend": 1.0}  # a price of $100 usually buys 7 points a week


def _season(filled, bid=None, share=1.0, season="s"):
    return {"season": season, "points": filled, "share": share, "filled": filled, "bid": bid}


def test_a_grade_says_what_the_seasons_prove():
    cases = {
        "epic": [_season(9, 100), _season(8, 50)], "overpaid": [_season(7, 300), _season(8, 300)],
        "steady": [_season(7.5), _season(8)], "fair": [_season(9), _season(5)], "below": [_season(5), _season(6)],
        "unproven": [_season(12, 5), _season(12, share=0.2)],  # one full season is not proof, however good
    }  # fmt: skip
    assert {name: ag.grade(rows, FLAT) for name, rows in cases.items()} == {name: name for name in ag.GRADES}


def test_a_season_broken_by_injury_does_not_undo_a_player():
    [row] = ag.histories({"s": {"x": (5.0, 0.5)}}, [{"season": "s", "pid": "x", "bid": 90.0}], 6.0)["x"]
    assert row["filled"] == 8.0 and row["bid"] == 90.0
    assert ag.histories({"s": {"gone": (0.0, 0.0)}}, [], 6.0) == {}


STEPS = [[3, 12, 20, 40], [7, 15, 28, 54], [10, 25, 50, 100], [20, 50, 90, 120]]


def _priced(price, fair, last=None, flop=False):
    return {"rung": price, "fair": fair, "last_price": last, "flop": flop}


def test_the_warnings_name_what_is_wrong():
    assert "2 full seasons" in ag._avoid(_priced(60, 60), "unproven", None, STEPS)[0]
    assert ag._avoid(_priced(10, 5), "unproven", None, STEPS) == []  # a cheap unknown is a fair gamble
    assert "1.5 points a week less" in ag._avoid(_priced(10, 60), "overpaid", -1.5, STEPS)[0]
    assert "$100 for a $50 player" in ag._avoid(_priced(100, 50), "steady", None, STEPS)[0]
    assert ag._avoid(_priced(100, 50), "epic", None, STEPS) == []
    assert len(ag._check(_priced(90, 90, last=10, flop=True), "fair", ag.IDLE)) == 3
    assert ag._check(_priced(90, 90, last=80), "steady", 0) == []


def test_the_colour_of_a_price():
    def level(price, grade, avoid=(), check=()):
        return ag.level({"fair": 100.0, "grade": grade, "avoid": avoid, "check": check}, price, STEPS)

    assert [level(p, "epic") for p in (60, 100, 101, 126)] == ["epic", "epic", "right", "warning"]
    assert [level(p, "steady") for p in (60, 100, 101, 126)] == ["value", "right", "right", "warning"]
    assert [level(p, "steady") for p in (110, 111, 126, 201)] == ["right", "doubt", "warning", "risk"]
    assert level(60, "unproven") == "right" and level(60, "unproven", avoid=["x"]) == "warning"
    assert level(60, "epic", check=["x"]) == "doubt" and level(60, "steady", avoid=["x"]) == "value"
    assert level(126, "unproven", avoid=["x"]) == level(151, "fair", check=["x"]) == "risk"  # doubts add up
    cheap, star = ({"fair": f, "grade": "fair", "avoid": [], "check": []} for f in (5.0, 200.0))
    assert [ag.level(cheap, p, STEPS) for p in (8, 15)] == ["right", "doubt"]  # three times his price is no scandal
    assert ag.level(star, 400, STEPS) == "risk"  # twice a star's is


def test_the_colour_says_why():
    why = lambda price, **k: ag.reasons({"fair": 100.0, "avoid": [], "check": [], **k}, price)  # noqa: E731
    assert why(80) == ["$20 under his fair price"] and why(100.2) == ["about his fair price"]
    assert why(120) == ["$20 over his fair price"] and why(120, avoid=["a"], check=["b"]) == ["a", "b"]


def test_the_record_grades_a_draft_from_the_seasons_before_it():
    seasons = {f"s{k}": {f"p{i}": (4.0 + i % 7 + k / 10, 1.0) for i in range(40)} for k in range(3)}
    drafts = [{"season": s, "pid": f"p{i}", "bid": 5.0 + 9 * (i % 7)} for s in seasons for i in range(30)]
    history = ag.histories(seasons, drafts, 6.0)
    known = [{"pid": f"p{i}", **_priced(50.0, 20.0)} for i in range(40)]
    r = ag.record({"s1": known, "s2": known}, history, STEPS)
    assert r["season"] == "s2" and sum(g["n"] for g in r["grades"]) == sum(g["n"] for g in r["levels"]) == 30
    assert ag.record({"s1": known}, history, STEPS) is None  # one season before it proves nothing
