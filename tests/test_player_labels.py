"""Lucky, underrated and steady (kbp.analytics.player_labels), and the test each label is put to."""

import numpy as np
import pytest

from kbp.analytics import player_labels as pl

RULES = {"OF": {"default": {"G": 9, "AT": 6}}, "GK": {"default": {}}}


def _line(pos="M", gp=10, pts=70.0, g=2, sot=10, at=1, kp=10):
    return {"pos": pos, "gp": float(gp), "pts": pts, "G": float(g), "SOT": float(sot), "AT": float(at), "KP": float(kp)}


def test_luck_is_what_goals_and_assists_brought_beyond_the_chances():
    players = {"usual": _line(), "lucky": _line(g=4), "unlucky": _line(g=0), "keeper": _line("G"), "new": _line(gp=2)}
    had = pl.luck(players, RULES, 6)
    assert set(had) == {"usual", "lucky", "unlucky"}  # no keepers, nobody with too few games
    assert had["usual"] == pytest.approx(0) and had["lucky"] == pytest.approx(9 * 2 / 10) == -had["unlucky"]
    assert pl.luck({"a": _line(sot=0, g=0, kp=0, at=0)}, RULES, 6) == {"a": 0.0} and pl.luck({}, RULES, 6) == {}


def test_a_swing_is_read_against_what_is_usual_for_the_points():
    rng = np.random.default_rng(1)
    points = {f"p{i}": list(rng.normal(5 + i, 1 + i / 5, 40)) for i in range(20)}
    points["calm"] = [14.0, 15.0, 16.0] * 10
    calm, _ = pl._ends(pl.swings(points))
    assert "calm" in calm and "p0" not in calm  # p0 swings less in points, but as much as his level does
    assert pl.swings({"a": [1.0, 2.0]}) == {}


def _season(rng, weeks=12, players=60):
    """Everybody of the same worth, some of whom had the goals fall their way in the first half."""
    totals = {f"p{i:02}": _line(gp=0, pts=0.0, g=0, sot=0, at=0, kp=0) for i in range(players)}
    out = []
    for week in range(weeks):
        for i, r in enumerate(totals.values()):
            goal = float(i < 12 and week < weeks // 2)
            r.update(gp=r["gp"] + 1, SOT=r["SOT"] + 1, KP=r["KP"] + 1, G=r["G"] + goal)
            r["pts"] += 6 + 9 * goal + rng.normal(0, 1 + i % 5)
        out.append({p: dict(r) for p, r in totals.items()})
    return out


def test_the_test_finds_luck_that_does_not_last_and_steadiness_that_does():
    told = pl.tested([], "2030-31", _season(np.random.default_rng(3)), RULES)
    [turn] = told["luck"]
    assert turn["name"] == "GW1-6 to GW7-12" and turn["players"] == 60 and turn["lucky"] < turn["everybody"]
    assert turn["lucky"] == pytest.approx(-9, abs=1.5) and abs(turn["unlucky"]) < 1.5
    assert told["steady"] > 0.6


def test_past_seasons_are_tested_against_the_one_after_them():
    weeks = _season(np.random.default_rng(4), weeks=24)
    told = pl.tested([("2028-29", weeks[11]), ("2029-30", weeks[-1])], "2030-31", weeks, RULES)
    assert [t["name"] for t in told["luck"]] == ["2028-29 to 2029-30", "2029-30 to 2030-31", "GW1-12 to GW13-24"]
    few = dict(list(weeks[-1].items())[:10])
    assert pl.tested([], "2030-31", [few, few], RULES) == {"luck": [], "steady": None}


def test_underrated_is_unlucky_worth_having_and_to_be_had():
    weekly = [{f"p{i}": _line(g=0 if i < 4 else 3, pts=10.0 * (3 if i == 3 else 9)) for i in range(20)}]
    players = [
        {"pid": f"p{i}", "pos": "M", "ppg": 3.0 if i == 3 else 9.0, "plays": 1.0, "week": 9.0,
         "owner": "wire" if i == 0 else "Ann"}
        for i in range(5)
    ]  # fmt: skip
    board = {"players": players, "free": {"M": {"week": 6.0}}}
    rows = pl.labelled(board, weekly, {"p1": 25.0, "p2": 26.0, "p3": 1.0}, RULES)
    # free; bought for $25; bought for more; cheap but worth less than a free player; not unlucky
    assert ["underrated" in r["labels"] for r in rows] == [True, True, False, False, False]
    assert all(r["fair"] == pytest.approx(r["ppg"] - r["luck"]) for r in rows)


def test_the_forecast_carries_the_labels_and_nothing_else_changes(board_data):
    pf = board_data["player_forecast"]
    assert pf["cheap"] == pl.CHEAP and set(pf["labels"]) == {"lucky", "underrated", "steady"}
    assert {k for r in pf["players"] for k in r["labels"]} == set(pl.LABELS)
    assert all(r["luck"] is None and "lucky" not in r["labels"] for r in pf["players"] if r["pos"] == "G")
    assert not any({"lucky", "underrated"} <= set(r["labels"]) for r in pf["players"])
    assert pl.board(None, [], [], "2026-27", {}, RULES) is None


def test_a_label_is_tested_on_thirty_players_and_steadiness_on_four():
    before = {f"p{i:02}": _line(gp=12, g=i % 5) for i in range(30)}
    after = {p: _line(gp=6) for p in before}
    assert pl._turn("x", before, after, RULES, (12, 6))["players"] == 30
    for few in (dict(list(before.items())[1:]), {**before, "p00": _line(gp=11)}):
        assert pl._turn("x", few, after, RULES, (12, 6)) is None
    assert pl._turn("x", before, {**after, "p00": _line(gp=5)}, RULES, (12, 6)) is None

    def told(players):
        """Everybody the same points on average, and swinging the more the higher his number, all season."""
        totals = [{f"p{i:02}": _line(gp=w + 1, pts=0.0) for i in range(players)} for w in range(16)]
        for i in range(players):
            so_far = 0.0
            for week in totals:
                so_far += 6 + (1 + i) * (1 if week["p00"]["gp"] % 2 else -1) + 0.001 * i * week["p00"]["gp"]
                week[f"p{i:02}"]["pts"] = so_far
        return pl._still_steady(totals, 8)

    assert told(20) == 1.0 and told(15) is None  # a fifth of twenty is four


def test_points_without_luck_and_a_free_players_bar_decide_who_is_steady_or_underrated():
    weekly = [
        {f"p{i}": _line(gp=w, pts=8.0 * w + (3 * i**0.5 if w % 2 else 0)) for i in range(10)} for w in range(1, 8)
    ]
    row = {"pid": "p0", "pos": "M", "ppg": 8.0, "plays": 1.0, "week": 6.0, "owner": "Ann"}
    for bar, steady in ((6.0, True), (6.1, False)):
        [told] = pl.labelled({"players": [row], "free": {"M": {"week": bar}}}, weekly, {}, RULES)
        assert ("steady" in told["labels"]) is steady
    [free] = pl.labelled({"players": [{**row, "pos": "G"}], "free": {}}, weekly, {"p0": 99.0}, RULES)
    assert "steady" in free["labels"]  # nobody free at his position: any points will do
