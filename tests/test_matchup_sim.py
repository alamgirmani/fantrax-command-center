"""One gameweek between two squads, simulated, and the lineup that wins it most often."""

import numpy as np
import pandas as pd
import pytest

from kbp.analytics import matchup_sim as ms


def P(pos, mean, sd, p=1.0, name=None):
    return {"pos": pos, "mean": mean, "sd": sd, "p_play": p, "name": name or f"{pos}{mean}"}


def _squad(extra=()):
    return (
        [P("G", 5, 1, name="K")]
        + [P("D", 5, 1, name=f"D{i}") for i in range(5)]
        + [P("M", 5, 1, name=f"M{i}") for i in range(5)]
        + list(extra)
    )


def _rival(level):
    return [P("G", level, 1)] + [P("D", level, 1)] * 5 + [P("M", level, 1)] * 3 + [P("F", level, 1)] * 2


def test_a_week_is_drawn_from_what_players_do():
    # spreads blend a players own games with his positions
    weekly = pd.DataFrame(
        {
            "pid": ["a"] * 4 + ["b"] * 4 + ["c"],
            "pos": ["D"] * 8 + ["M"],
            "fp": [2.0, 4.0, 6.0, 8.0, 5.0, 5.0, 5.0, 5.0, 9.0],
            "played": [1] * 9,
        }
    )
    by_pos = ms.position_spread(weekly)
    assert set(by_pos) == {"D"}  # a position with one appearance has no spread
    sd = ms.spreads(weekly, by_pos)
    assert sd["a"] > sd["b"]  # a steady player is pulled below the position's spread, a swingy one above
    assert sd["b"] < by_pos["D"] < sd["a"] and "c" not in sd

    # draws respect the chance of playing and the level
    rng = np.random.default_rng(0)
    never = ms.draw_points([P("D", 9, 1, p=0.0)], 500, rng)
    assert (never == 0).all()
    always = ms.draw_points([P("D", 9, 1, p=1.0)], 20000, rng)
    assert always.shape == (20000, 1) and always.mean() == pytest.approx(9, abs=0.05)
    half = ms.draw_points([P("D", 9, 0.0001, p=0.5)], 20000, rng)
    assert half.mean() == pytest.approx(4.5, abs=0.15)

    # candidate lineups respect the position caps and need a keeper and ten
    squad = _squad([P("F", 4, 1, name="F0"), P("F", 4, 1, name="F1")])  # 12 outfielders... 5D 5M 2F
    lineups = ms.candidate_lineups(squad)
    assert lineups and all(len(x) == 11 and squad[x[0]]["pos"] == "G" for x in lineups)
    for x in lineups:
        counts = [sum(squad[i]["pos"] == pos for i in x) for pos in "DMF"]
        assert counts[0] <= 5 and counts[1] <= 5 and counts[2] <= 3
    assert ms.candidate_lineups(_squad()[:8]) == []  # not enough outfielders
    assert ms.best_xi_indices(_squad()[:8]) is None

    # no lineup when there is no legal xi
    assert ms.lineup_choice(_squad()[:8], _rival(5)) is None


def test_the_best_lineup_depends_on_the_opponent():
    # the best xi by expected points leaves out the weakest and the unlikely
    squad = _squad([P("F", 9, 1, name="Star"), P("F", 1, 1, name="Dud"), P("F", 9, 1, p=0.1, name="Doubt")])
    xi = ms.best_xi_indices(squad)
    names = {squad[i]["name"] for i in xi}
    assert "Star" in names and "Dud" not in names and "Doubt" not in names

    # a clear favourite is told to play its best xi
    choice = ms.lineup_choice(_squad([P("F", 6, 1, name="Ace")]), _rival(3))
    assert choice["p_expected"] > 0.95 and not choice["meaningful"] and choice["win_xi"] == choice["expected_xi"]

    # an underdog gains by taking the high variance player
    squad = _squad([P("F", 4, 12, name="Wild"), P("F", 5.5, 1, name="Steady"), P("F", 5.2, 1, name="Steady2")])
    choice = ms.lineup_choice(squad, _rival(5.6))
    assert choice["meaningful"] and choice["gain"] >= ms.MIN_GAIN
    assert "Wild" in {squad[i]["name"] for i in choice["win_xi"]}
    assert "Wild" not in {squad[i]["name"] for i in choice["expected_xi"]}
    assert choice["p_win_xi"] > choice["p_expected"]
