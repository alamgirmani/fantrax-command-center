"""The fixed fixture cycle: read from the first round, extended to any gameweek, never guessed."""

import pytest

from kbp.domain import schedule

TEAMS = ["A", "B", "C", "D"]
ROUND = [  # a four-team round robin: three different pairings, then the same three again
    [("A", "B"), ("C", "D")],
    [("A", "C"), ("B", "D")],
    [("A", "D"), ("B", "C")],
]


def _week(gw, pairs):
    return [{"gw": gw, "away": a, "home": b, "awayFPts": 1.0, "homeFPts": 2.0} for a, b in pairs]


def _matchups(weeks):
    return {f"GW{n}": _week(f"GW{n}", ROUND[(n - 1) % 3]) for n in range(1, weeks + 1)}


def test_the_cycle_is_known_after_one_full_round_and_reaches_any_later_week():
    cycle = schedule.fixture_cycle(_matchups(3))
    assert cycle is not None and len(cycle) == 3
    assert schedule.opponent(cycle, 1, "A") == "B" and schedule.opponent(cycle, 4, "A") == "B"
    assert schedule.opponent(cycle, 38, "A") == schedule.opponent(cycle, 2, "A") == "C"  # 38 = 12 rounds + 2
    assert schedule.pairings(cycle, 3) == [("A", "D"), ("B", "C")]


def test_no_cycle_is_guessed():
    # no cycle before the first round is complete or with nothing loaded
    assert schedule.fixture_cycle(_matchups(2)) is None
    assert schedule.fixture_cycle({}) is None
    skipped = {k: v for k, v in _matchups(4).items() if k != "GW2"}
    assert schedule.fixture_cycle(skipped) is None  # GW2 missing: the first round has a hole

    # a week that breaks the pattern means no cycle
    m = _matchups(5)
    m["GW5"] = _week("GW5", [("A", "B"), ("C", "D")])  # GW5 should have repeated GW2 (A-C, B-D)
    assert schedule.fixture_cycle(m) is None

    # a second round that repeats is accepted
    assert schedule.fixture_cycle(_matchups(7)) is not None


def test_the_real_league_repeats_every_nine_weeks_and_next_is_known(state):
    cycle = schedule.fixture_cycle(state["matchups"])
    assert cycle is not None and len(cycle) == 9
    assert all(len(week) == 10 for week in cycle)
    for gw in (10, 20, 38):
        assert schedule.opponent(cycle, gw, "Emperors United") == schedule.opponent(cycle, gw - 9, "Emperors United")
    with pytest.raises(KeyError):
        schedule.opponent(cycle, 5, "Nobody")
