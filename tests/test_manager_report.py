"""The manager report: each measure on hand-made cases, then the card on the frozen GW9 season."""

import importlib

import pytest

from kbp.analytics import manager_report as mr
from kbp.analytics.season import Season
from tests.page_text import flowing


def test_luck_is_read_from_the_tail_of_what_could_happen():
    # weekly scores are read against the league and a random opponent
    scores = {"GW1": {"A": 100.0, "B": 80.0, "C": 80.0, "D": 60.0}}
    assert mr.above_league(scores) == {"A": [20.0], "B": [0.0], "C": [0.0], "D": [-20.0]}
    assert mr.beat_shares(scores) == {"A": [1.0], "B": [0.5], "C": [0.5], "D": [0.0]}

    # win odds count every way to win
    assert mr.win_odds([]) == [1.0]
    assert mr.win_odds([0.5, 0.5]) == [0.25, 0.5, 0.25]
    assert mr.win_odds([1.0, 0.0]) == [0.0, 1.0, 0.0]

    # fixture luck reads the tail on its own side
    kind, cruel = mr.fixtures([0.5] * 4, 4), mr.fixtures([0.5] * 4, 1)
    assert (kind["expected"], kind["luck"], kind["chance"]) == (2.0, 2.0, 1 / 16)
    assert (cruel["luck"], cruel["chance"]) == (-1.0, 5 / 16)


def _season(means):
    return {f"GW{g}": {m: v + g for m, v in means.items()} for g in (1, 2)}


def test_a_lasting_record_is_kept_as_far_as_it_repeats():
    # a record that repeats is kept and one that does not is pulled to zero
    level = {"A": 110.0, "B": 100.0, "C": 90.0}
    same = mr.lasting({"one": _season(level), "two": _season(level)})
    assert same["A"] == {"seasons": 2, "raw": 10.0, "skill": pytest.approx(10.0)}
    flipped = mr.lasting({"one": _season(level), "two": _season({"A": 90.0, "B": 100.0, "C": 110.0})})
    assert flipped["C"]["skill"] == 0.0

    # a partly repeated record is partly kept and newcomers less
    one = _season({"A": 110.0, "B": 100.0, "C": 90.0})
    two = _season({"A": 106.0, "B": 94.0, "C": 88.0, "New": 112.0})
    r = mr.lasting({"one": one, "two": two})
    assert 0 < r["A"]["skill"] < r["A"]["raw"]
    assert r["New"]["seasons"] == 1
    assert r["New"]["skill"] / r["New"]["raw"] < r["A"]["skill"] / r["A"]["raw"]

    # no lasting record without two shared seasons
    assert mr.lasting({}) == {}
    assert mr.lasting({"one": _season({"A": 1.0, "B": 2.0, "C": 3.0})}) == {}
    assert mr.lasting({"one": _season({"A": 1.0, "B": 2.0}), "two": _season({"A": 1.0, "B": 2.0})}) == {}


def test_sources_and_the_bench_are_measured():
    # sources split points by who was drafted
    got = mr.sources({"A": [{"p": 30.0, "q": 10.0}, {"q": 20.0}], "B": [{"p": 0.0}]}, {("A", "p")})
    assert got == {"A": {"added": 15.0, "share": 0.5}, "B": {"added": 0.0, "share": None}}

    # against rest finds the manager who differs
    r = mr.against_rest({"A": [30.0, 31.0, 32.0, 29.0], "B": [10.0, 11.0, 12.0, 9.0], "C": [10.0, 12.0, 11.0, 9.0]})
    assert r["A"]["above"] and r["A"]["p"] < 0.01
    assert not r["B"]["above"]
    assert mr.against_rest({"A": [5.0]})["A"] == {"mean": 5.0, "above": False, "p": 1.0}


def _row(**kw):
    quiet = {
        "fixtures": {"luck": 0.4, "chance": 0.1},
        "lasting": {"skill": 1.0},
        "bench": {"mean": 20.0, "above": True, "p": 0.3},
    }
    return {**quiet, **kw}


def test_only_what_luck_cannot_explain_is_told():
    # nothing is told that luck could explain
    assert mr.tells(_row()) == []
    assert mr.tells(_row(lasting=None, bench=None)) == []

    # everything clear of luck is told with its side
    loud = _row(
        fixtures={"luck": -2.4, "chance": 0.1},
        lasting={"skill": -4.0},
        bench={"mean": 30.0, "above": True, "p": 0.001},
    )
    told = {t["kind"]: t["good"] for t in mr.tells(loud)}
    assert told == {
        "fixtures": False,
        "record": False,
        "bench": False,
    }


def test_what_everybody_gains_is_told_once_for_the_league():
    alpha = {"alpha": 1.8, "lo": 1.3, "hi": 2.3, "apart": 0.7, "managers": []}
    swaps = {"league": {"mean": 1.0, "lo": 0.1, "hi": 1.9, "apart": None, "n": 40}, "managers": []}
    assert mr._everybody(alpha, swaps) == {
        "claims": {"mean": 1.8, "lo": 1.3, "apart": 0.7},
        "swaps": {"mean": 1.0, "lo": 0.1, "apart": None},
    }
    assert mr._everybody(None, None) == {"claims": None, "swaps": None}


def test_the_gw9_report(board_data, golden):
    report = board_data["manager_report"]
    golden("manager_report_gw9", report)
    assert sum(r["fixtures"]["luck"] for r in report["managers"]) == pytest.approx(0.0, abs=1e-9)


def test_the_report_waits_for_enough_weeks(season, mutable_state):
    mutable_state["matchups"] = {"GW1": mutable_state["matchups"]["GW1"]}
    early = Season(season.state_path, season.league)
    early.state = mutable_state
    assert mr.board(early, {}, []) is None


def _page(season, board_data, report):
    page = importlib.import_module("kbp.render.tabs.behaviour")
    return flowing(page.build_page(season, {**board_data, "manager_report": report}))


def test_the_card_words_every_tell_and_the_empty_season(season, board_data):
    report = board_data["manager_report"]
    kinds = ("fixtures", "record", "bench")
    loud = [{"kind": k, "good": g, "value": 2.0} for k in kinds for g in (True, False)]
    first = {**report["managers"][0], "tells": loud, "lasting": None}
    second = {**report["managers"][1], "tells": []}
    all_alike = {"claims": {"mean": 1.8, "lo": 1.3, "apart": 0.7}, "swaps": {"mean": 1.0, "lo": 0.1, "apart": 0.01}}
    told = {**report, "managers": [first, second], "gap_chance": 0.001, "everybody": all_alike}
    html = _page(season, board_data, told)
    assert (
        "gives +1.8 a week over free agents like him, and a lineup swap gains +1.0. Managers differ in swaps." in html
    )
    alike = {**all_alike, "swaps": {**all_alike["swaps"], "apart": 0.8}}
    assert "clearly better at either." in _page(season, board_data, {**told, "everybody": alike})
    assert "What goes for everybody" not in _page(
        season, board_data, {**told, "everybody": {"claims": None, "swaps": None}}
    )
    for words in (
        "kind fixtures",
        "cruel fixtures",
        "strong record",
        "leaves little",
        "nothing yet",
        "chance under 1%",
    ):
        assert words in html
    assert "Not enough weeks played" in _page(season, board_data, None)
