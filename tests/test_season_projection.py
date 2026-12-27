"""The end-of-season projection: odds that add up, a level pulled toward the league, nothing without a schedule."""

import numpy as np
import pytest

from kbp.analytics import luck_tables, table_backtest, table_board
from kbp.analytics import season_projection as sp
from kbp.domain import schedule
from kbp.render.tabs import league_tables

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


def test_the_odds_add_up_and_favour_the_best():
    # the odds of each place add up across managers and within a manager
    proj = sp.project(_league(8))
    assert proj is not None and proj["weeks_left"] == 30
    for table in proj["tables"].values():
        places = np.array([r["places"] for r in table])
        assert np.allclose(places.sum(axis=0), 1, atol=0.01) and np.allclose(places.sum(axis=1), 1, atol=0.01)
        assert all(r["expected"] >= r["now"] and r["low"] <= r["expected"] <= r["high"] for r in table)

    # the best team is projected first and the worst last
    proj = sp.project(_league(8))
    for table in proj["tables"].values():
        assert table[0]["manager"] == "A" and table[-1]["manager"] == "D"
        assert table[0]["p_first"] > 0.5 and table[-1]["p_bottom3"] >= table[-1]["p_first"]

    # levels are pulled toward the league but keep their order
    matrix = np.array([[120.0, 118.0, 122.0], [80.0, 82.0, 78.0], [100.0, 99.0, 101.0]])
    level = sp.shrink(matrix, 0.5)
    assert sp.shrink(matrix, 0.0) == pytest.approx([100.0] * 3)  # no skill shown: everyone at the league's level
    assert level.mean() == pytest.approx(matrix.mean())  # the league's level is unchanged
    raw = matrix.mean(axis=1)
    assert list(np.argsort(level)) == list(np.argsort(raw)) and np.all(
        np.abs(level - raw.mean()) <= np.abs(raw - raw.mean())
    )

    # the projection is repeatable
    assert sp.project(_league(8)) == sp.project(_league(8))

    # no projection without the cycle or enough weeks or after the season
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


def test_the_method_is_tested_on_played_weeks():
    # points gained count only the weeks asked for
    league = _league(9)
    got = table_backtest.gained(league, ["GW8", "GW9"])
    assert set(got) == set(luck_tables.TABLES)
    assert got["h2h"]["A"] == 6 and got["h2h"]["D"] == 0  # A wins both weeks, D loses both
    assert sum(got["h2h"].values()) == 2 * 2 * 3  # two games a week, three points each, no draws

    # a league with real skill is best projected from its averages
    b = table_backtest.board(_league(12))
    assert b["origins"] == [f"GW{n}" for n in range(table_backtest.FIRST_ORIGIN, 12)] and b["through"] == "GW12"
    err = {v["variant"]: v["rmse"] for v in b["variants"]}
    assert set(err) == set(table_backtest.VARIANTS)
    assert err["measured"] < err["even"] and err["averages"] < err["even"]  # the gaps are skill: trusting them pays
    assert all(w["weight"] > 0.9 for w in b["weights"])  # and the measurement sees it

    # nothing to test without a cycle or a week after the first origin
    assert table_backtest.board(_league(2)) is None  # no full round: no fixture cycle
    assert table_backtest.board(_league(table_backtest.FIRST_ORIGIN)) is None  # no week after the first origin


def test_finished_seasons_are_tested_to_their_end_and_tell_the_miss_at_this_stage():
    past = {"2025-26": _league(12), "2024-25": _league(10), "2023-24": _league(2)}  # the last has no fixture cycle
    h = table_backtest.history(past)
    assert [s["season"] for s in h["seasons"]] == ["2024-25", "2025-26"]
    first, second = h["seasons"]
    assert second["variants"] == table_backtest.board(_league(12))["variants"]  # tested as the live season is
    assert list(first["missed"]) == [f"GW{n}" for n in range(table_backtest.FIRST_ORIGIN, 10)]
    cycle = schedule.fixture_cycle(_league(10))
    errors, _kept = table_backtest.origin_errors(_league(10), 7, 10, cycle)
    real_table = errors["measured"][: len(TEAMS)]
    assert first["missed"]["GW7"] == round(float(np.sqrt(np.mean(np.square(real_table)))), 1)
    assert table_backtest.history({}) is None

    now = {"by_week": [{"gw": "GW6"}, {"gw": "GW11"}]}
    assert league_tables._past_misses(now, h) == [{"season": "2025-26", "miss": second["missed"]["GW11"]}]
    assert league_tables._past_misses(now, None) == []


def test_a_projection_from_a_past_week_never_sees_the_weeks_after_it():
    """Turn the table upside down after the origin: what was expected from it must not move, only what was gained."""
    origin, last = 7, 10
    league = _league(last)
    upset = {
        **league,
        **{g: w for g, w in _league(last, base=(70.0, 90.0, 100.0, 120.0)).items() if int(g[2:]) > origin},
    }
    cycle = schedule.fixture_cycle(league)

    def expected(played):
        errors, kept = table_backtest.origin_errors(played, origin, last, cycle)
        won = table_backtest.gained(played, [f"GW{n}" for n in range(origin + 1, last + 1)])
        actual = [won[t][m] for t in luck_tables.TABLES for m in TEAMS]
        return kept, {v: [e + a for e, a in zip(es, actual, strict=True)] for v, es in errors.items()}, actual

    kept, told, actual = expected(league)
    kept_again, told_again, actual_again = expected(upset)
    assert actual != actual_again  # the upset did reach the results
    assert kept_again == kept
    for variant, points in told.items():
        assert told_again[variant] == pytest.approx(points), variant
