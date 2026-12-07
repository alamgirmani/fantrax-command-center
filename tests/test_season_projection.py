"""The end-of-season projection: odds that add up, a level pulled toward the league, nothing without a schedule."""

import numpy as np
import pytest

from kbp.analytics import luck_tables, table_backtest, table_board
from kbp.analytics import season_projection as sp

TEAMS = ["A", "B", "C", "D"]
ROUND = [[("A", "B"), ("C", "D")], [("A", "C"), ("B", "D")], [("A", "D"), ("B", "C")]]


def _week(gw, pairs, scores):
    return [
        {
            "gw": gw,
            "away": a,
            "home": b,
            "awayFPts": scores[a],
            "homeFPts": scores[b],
            "awayResult": "W",
            "homeResult": "L",
        }
        for a, b in pairs
    ]


def _league(weeks, base=(120.0, 100.0, 90.0, 70.0)):
    """A four-team league where A is clearly best and D worst, with a little deterministic wobble."""
    out = {}
    for n in range(1, weeks + 1):
        scores = {t: base[i] + ((n * (i + 3)) % 7) - 3 for i, t in enumerate(TEAMS)}
        out[f"GW{n}"] = _week(f"GW{n}", ROUND[(n - 1) % 3], scores)
    return out


REAL_SIMS = sp.SIMS


@pytest.fixture(autouse=True)
def _small(monkeypatch):
    monkeypatch.setattr(sp, "SIMS", 300)


def test_the_odds_of_each_place_add_up_across_managers_and_within_a_manager():
    proj = sp.project(_league(8))
    assert proj is not None and proj["weeks_left"] == 30
    for table in proj["tables"].values():
        places = np.array([r["places"] for r in table])
        assert np.allclose(places.sum(axis=0), 1, atol=0.01) and np.allclose(places.sum(axis=1), 1, atol=0.01)
        assert all(r["expected"] >= r["now"] and r["low"] <= r["expected"] <= r["high"] for r in table)


def test_the_best_team_is_projected_first_and_the_worst_last():
    proj = sp.project(_league(8))
    for table in proj["tables"].values():
        assert table[0]["manager"] == "A" and table[-1]["manager"] == "D"
        assert table[0]["p_first"] > 0.5 and table[-1]["p_bottom3"] >= table[-1]["p_first"]


def test_levels_are_pulled_toward_the_league_but_keep_their_order():
    matrix = np.array([[120.0, 118.0, 122.0], [80.0, 82.0, 78.0], [100.0, 99.0, 101.0]])
    level = sp.shrink(matrix, 0.5)
    assert sp.shrink(matrix, 0.0) == pytest.approx([100.0] * 3)  # no skill shown: everyone at the league's level
    assert level.mean() == pytest.approx(matrix.mean())  # the league's level is unchanged
    raw = matrix.mean(axis=1)
    assert list(np.argsort(level)) == list(np.argsort(raw)) and np.all(
        np.abs(level - raw.mean()) <= np.abs(raw - raw.mean())
    )


def test_the_projection_is_repeatable():
    assert sp.project(_league(8)) == sp.project(_league(8))


def test_no_projection_without_the_cycle_or_enough_weeks_or_after_the_season():
    assert sp.project(_league(8)) is not None
    assert sp.project(_league(2)) is None  # the first round is incomplete
    assert sp.project(_league(4)) is None  # a cycle, but fewer weeks than the noise needs
    assert sp.project({}) is None
    assert sp.project(_league(38)) is None  # nothing left to play


def test_the_gw9_projection_matches_its_golden(state, golden, monkeypatch):
    monkeypatch.setattr(sp, "SIMS", REAL_SIMS)  # the golden uses the real simulation size
    golden("season_projection_gw9", sp.project(state["matchups"]))


def test_the_table_board_carries_the_projection_and_is_none_without_matchups(state):
    board = table_board.board(state["matchups"])
    assert board["projection"]["weeks_left"] == 29 and board["weeks"] == 9
    assert table_board.board({}) is None


# ---- the projection tested on the weeks already played --------------------------------------------------------


def test_points_gained_count_only_the_weeks_asked_for():
    league = _league(9)
    got = table_backtest.gained(league, ["GW8", "GW9"])
    assert set(got) == set(luck_tables.TABLES)
    assert got["h2h"]["A"] == 6 and got["h2h"]["D"] == 0  # A wins both weeks, D loses both
    assert sum(got["h2h"].values()) == 2 * 2 * 3  # two games a week, three points each, no draws


def test_a_league_with_real_skill_is_best_projected_from_its_averages():
    b = table_backtest.board(_league(12))
    assert b["origins"] == [f"GW{n}" for n in range(table_backtest.FIRST_ORIGIN, 12)] and b["through"] == "GW12"
    err = {v["variant"]: v["rmse"] for v in b["variants"]}
    assert set(err) == set(table_backtest.VARIANTS)
    assert err["measured"] < err["even"] and err["averages"] < err["even"]  # the gaps are skill: trusting them pays
    assert all(w["weight"] > 0.9 for w in b["weights"])  # and the measurement sees it


def test_nothing_to_test_without_a_cycle_or_a_week_after_the_first_origin():
    assert table_backtest.board(_league(2)) is None  # no full round: no fixture cycle
    assert table_backtest.board(_league(table_backtest.FIRST_ORIGIN)) is None  # no week after the first origin
