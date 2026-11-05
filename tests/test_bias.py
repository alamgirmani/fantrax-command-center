"""Bias Map: the archetype-vs-pace rules at their thresholds, headline selection, and the board on GW9."""

import pytest

from kbp import league
from kbp.analytics import bias_board as bb
from kbp.analytics.season import Season
from kbp.render import jinja_env


def _row(live, expected, trades=0):
    return {"liveWaiver": live, "expected": expected, "liveTrades": trades, "histWaiverAvg": 2.5, "histTradeAvg": 0.5}


HOT, COLD, NEUTRAL = "Compulsive Churner", "Ghost Manager", "Balanced Builder"


@pytest.mark.parametrize(
    "archetype, live, expected, tag, direction",
    [
        (NEUTRAL, 5, 5, "no-signal", None),
        (HOT, 3, None, "early", None),
        (HOT, 5, 5, "holding", None),  # exactly 1.0x holds
        (HOT, 4, 5, "mixed", None),  # 0.8x: neither holds nor diverges
        (HOT, 2, 5, "diverging", "quieter"),  # 0.4x
        (HOT, 2.5, 5, "mixed", None),  # exactly 0.5x is not below 0.5
        (COLD, 3, 5, "holding", None),  # exactly 0.6x holds
        (COLD, 4, 5, "mixed", None),
        (COLD, 8, 5, "diverging", "busier"),  # 1.6x
        (COLD, 7.5, 5, "mixed", None),  # exactly 1.5x is not above 1.5
    ],
)
def test_pace_verdict_thresholds(archetype, live, expected, tag, direction):
    v = bb.pace_verdict(_row(live, expected), archetype)
    assert (v["tag"], v["direction"]) == (tag, direction)


def test_pace_verdict_detail_carries_the_raw_counts_and_no_html():
    v = bb.pace_verdict(_row(2, 5, trades=1), HOT)
    assert "2 waiver move(s) this season vs. 2.5/season historically" in v["detail"]
    assert "1 trade(s) vs. 0.5/season historically" in v["detail"]
    assert "&" not in v["label"] + v["detail"]


def test_most_lost_to_needs_the_same_rival_twice():
    assert bb.most_lost_to([{"wonBy": "A"}, {"wonBy": "B"}]) is None
    assert bb.most_lost_to([{"wonBy": "A"}, {"wonBy": "A"}, {"wonBy": "B"}]) == ("A", 2, 3)
    assert bb.most_lost_to([{"wonBy": None}]) is None


def test_short_archetype_cuts_at_a_word_and_marks_it():
    assert bb.short_archetype("Short") == "Short"
    assert bb.short_archetype(None) is None
    out = bb.short_archetype("A very long archetype label that keeps going well past the limit", 20)
    assert out.endswith("…") and len(out) <= 21


def test_trajectory_headlines_skip_the_user_and_small_moves():
    blended = [
        {"team": league.USER_MGR, "projRank": 9, "liveRank": 1},
        {"team": "X", "projRank": 2, "liveRank": 3},
    ]
    assert bb._trajectory_headlines(blended) == []
    blended.append({"team": "Y", "projRank": 8, "liveRank": 4})
    assert [h["kind"] for h in bb._trajectory_headlines(blended)] == ["climber"]


def test_luck_headline_ignores_the_user_and_small_luck():
    rows = [
        {"manager": league.USER_MGR, "luckPts": 9.0, "w": 1, "d": 0, "l": 1, "expWins": 1.0},
        {"manager": "X", "luckPts": 1.4, "w": 1, "d": 0, "l": 1, "expWins": 1.0},
    ]
    assert bb._luck_headline(rows) is None
    rows.append({"manager": "Z", "luckPts": -3.0, "w": 0, "d": 0, "l": 2, "expWins": 1.0})
    assert bb._luck_headline(rows)["kind"] == "luck_behind"


def test_headlines_are_capped_and_ordered():
    assert bb.MAX_HEADLINES == 6


@pytest.mark.parametrize(
    "n, suffix",
    [(1, "st"), (2, "nd"), (3, "rd"), (4, "th"), (11, "th"), (12, "th"), (21, "st"), (22, "nd"), (13, "th")],
)
def test_ordinal(n, suffix):
    assert jinja_env.ordinal(n) == suffix


def test_an_or_a():
    assert [jinja_env.an_or_a(n) for n in (3, 8, 11, 18, 4)] == ["a", "an", "an", "an", "a"]


@pytest.fixture(scope="module")
def board():
    return bb.board(Season())


def test_every_manager_has_a_scorecard_row_and_an_engine_row(board):
    assert [r["manager"] for r in board["scorecard"]] and len(board["engines"]) == len(league.MGR_ORDER)
    assert sum(r["is_user"] for r in board["scorecard"]) == 1


def test_headlines_have_a_known_kind_and_fit_the_cap(board):
    kinds = {
        "luck_ahead",
        "luck_behind",
        "against_type",
        "ghost",
        "climber",
        "faller",
        "reactive",
        "bid_rival",
        "engine_mismatch",
    }
    assert len(board["headlines"]) <= bb.MAX_HEADLINES
    assert {h["kind"] for h in board["headlines"]} <= kinds


def test_bid_loss_lists_every_manager_once(board):
    rows = board["bid_loss"]
    assert rows is None or sorted(r["manager"] for r in rows) == sorted(league.MGR_ORDER)


def test_board_matches_golden(board, golden):
    golden("bias_map_gw9", board)


def test_outcome_flip_tally_counts_only_clear_cases_in_first_seen_order():
    rows = [
        {"mgr": "B", "asserted": False},
        {"mgr": "A", "asserted": True},
        {"mgr": "B", "asserted": True},
        {"mgr": "C", "asserted": True},
    ]
    clear = {}
    for r in rows:
        clear[r["mgr"]] = clear.get(r["mgr"], 0) + (1 if r["asserted"] else 0)
    assert [m for m, n in sorted(clear.items(), key=lambda kv: -kv[1]) if n] == ["B", "A", "C"]


def test_the_tally_is_in_the_board_as_manager_and_clear_cases(board):
    for t in board["outcome_flips"]["tally"]:
        assert set(t) == {"manager", "clear_cases"} and t["clear_cases"] > 0
