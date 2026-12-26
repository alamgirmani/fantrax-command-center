"""The manager report: each measure on hand-made cases, then the card on the frozen GW9 season."""

import importlib

import numpy as np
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


def _picks(gain):
    bids = [1, 5, 20, 80, 200] * 4
    picks = [{"manager": "AB"[i % 2], "pid": str(i), "bid": float(b)} for i, b in enumerate(bids)]
    return picks, {p["pid"]: 50 + 20 * np.log(p["bid"]) + (gain if p["manager"] == "A" else -gain) for p in picks}


def test_drafts_sources_and_form_are_measured():
    # draft value is points above the price
    d = mr.draft_value(*_picks(10.0))
    assert d["managers"]["A"]["over"] == pytest.approx(100.0) and d["managers"]["B"]["over"] == pytest.approx(-100.0)
    assert d["chance"] < 0.01 and 0 < d["fit"] < 1

    # draft value needs a range of prices and points
    assert mr.draft_value([], {}) is None
    flat = mr.draft_value(_picks(0.0)[0], {})
    assert flat["fit"] == 0.0 and flat["managers"]["A"]["over"] == pytest.approx(0.0)

    # sources split points by who was drafted
    got = mr.sources({"A": [{"p": 30.0, "q": 10.0}, {"q": 20.0}], "B": [{"p": 0.0}]}, {("A", "p")})
    assert got == {"A": {"added": 15.0, "share": 0.5}, "B": {"added": 0.0, "share": None}}

    # against rest finds the manager who differs
    r = mr.against_rest({"A": [30.0, 31.0, 32.0, 29.0], "B": [10.0, 11.0, 12.0, 9.0], "C": [10.0, 12.0, 11.0, 9.0]})
    assert r["A"]["above"] and r["A"]["p"] < 0.01
    assert not r["B"]["above"]
    assert mr.against_rest({"A": [5.0]})["A"] == {"mean": 5.0, "above": False, "p": 1.0}

    # form is the second half against the first
    r = mr.form([0.0, 1.0, -1.0, 10.0, 11.0, 9.0])
    assert r["change"] == 10.0 and r["p"] < 0.01


def _row(**kw):
    quiet = {
        "fixtures": {"luck": 0.4, "chance": 0.1},
        "lasting": {"skill": 1.0},
        "form": {"change": 5.0, "p": 0.5},
        "draft": {"over": 50.0, "z": 0.5},
        "bench": {"mean": 20.0, "above": True, "p": 0.3},
        "swaps": {"mean": 1.0, "read": "unclear"},
        "claims": None,
    }
    return {**quiet, **kw}


def test_only_what_luck_cannot_explain_is_told():
    # nothing is told that luck could explain
    assert mr.tells(_row()) == []
    assert mr.tells(_row(lasting=None, draft=None, bench=None)) == []

    # everything clear of luck is told with its side
    loud = _row(
        fixtures={"luck": -2.4, "chance": 0.1},
        lasting={"skill": -4.0},
        form={"change": 12.0, "p": 0.05},
        draft={"over": -400.0, "z": -2.0},
        bench={"mean": 30.0, "above": True, "p": 0.001},
        swaps={"mean": 3.0, "read": "gains"},
        claims={"mean": -2.0, "read": "trails"},
    )
    told = {t["kind"]: t["good"] for t in mr.tells(loud)}
    assert told == {
        "fixtures": False,
        "record": False,
        "form": True,
        "draft": False,
        "bench": False,
        "swaps": True,
        "claims": False,
    }

    # claims are read from their interval
    def row(m, n, lo, hi):
        return {"mgr": m, "n": n, "alpha": 1.0, "lo": lo, "hi": hi}

    rows = [row("A", 9, 0.1, 2.0), row("B", 9, -2.0, -0.1), row("C", 9, -1.0, 1.0), row("D", 2, 0.5, 1.0)]
    assert {m: r["read"] for m, r in mr._claim_reads({"managers": rows}).items()} == {
        "A": "beats",
        "B": "trails",
        "C": "unclear",
        "D": "few",
    }
    assert mr._claim_reads(None) == {}


def test_the_gw9_report(board_data, golden):
    report = board_data["manager_report"]
    golden("manager_report_gw9", report)
    assert sum(r["fixtures"]["luck"] for r in report["managers"]) == pytest.approx(0.0, abs=1e-9)
    assert sum(r["draft"]["over"] for r in report["managers"]) == pytest.approx(0.0, abs=1e-6)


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
    kinds = ("fixtures", "record", "form", "draft", "bench", "swaps", "claims")
    loud = [{"kind": k, "good": g, "value": 2.0} for k in kinds for g in (True, False)]
    first = {**report["managers"][0], "tells": loud, "draft": None, "lasting": None}
    second = {**report["managers"][1], "tells": []}
    html = _page(season, board_data, {**report, "managers": [first, second], "gap_chance": 0.001, "draft_chance": 0.01})
    for words in (
        "kind fixtures",
        "cruel fixtures",
        "strong record",
        "fading",
        "drafted well below",
        "leaves little",
        "swaps cost points",
        "pickups beat",
        "nothing yet",
        "chance under 1%",
        "more than luck",
    ):
        assert words in html
    assert "Not enough weeks played" in _page(season, board_data, None)
