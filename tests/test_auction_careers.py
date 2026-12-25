"""The stage of a player's career (kbp.analytics.auction_careers), and what the manager says of him."""

import pytest

from kbp.analytics import auction_careers as ac
from kbp.analytics import projection
from kbp.league import load_league


def test_a_stage_is_read_from_two_steps_bigger_than_the_usual():
    cases = {"rising": [4, 7, 11], "falling": [12, 9, 5], "holding": [9, 9.4, 8.8], "up and down": [5, 11, 6]}
    assert {k: ac.stage(v, 1.0) for k, v in cases.items()} == {k: k for k in cases}
    assert ac.stage([4, 9], 1.0) is None and ac.stage([4, 4.5, 9], 1.0) == "up and down"


def test_what_the_manager_says_stands_over_what_is_read():
    line = lambda a_game, gp=38: {"gp": gp, "pts": gp * a_game}  # noqa: E731
    lines = [(s, {"up": line(4 + 3 * k), "same": line(8), "hurt": line(20, 3)}, 38) for k, s in enumerate("abc")]
    b = ac.board(lines, [{"pid": "up"}, {"pid": "same"}], {"same": "falling"})
    assert b["players"]["up"] == {"stage": "rising", "a_game": [4, 7, 10], "said": False}
    assert b["players"]["same"]["stage"] == "falling" and b["players"]["same"]["said"] and "hurt" not in b["players"]
    assert b["swing"] == 1.5 and {c["stage"]: c["found"] for c in b["counts"]}["rising"] == 1
    assert ac.board([], [], {})["swing"] == 0.0


def test_the_points_he_expects_move_the_projection(tmp_path):
    path = tmp_path / "overrides.yaml"
    path.write_text("next_season:\n  - {player: A B, points: 9, career: rising}\n", encoding="utf-8")
    known = load_league(overrides_path=path).next_season
    p = {"a": {"name": "A B", "ppg": 6.0, "rate": 6.0, "points": 120.0}}
    out = projection.with_known(p, known)["a"]
    assert (out["ppg"], out["rate"], out["points"], out["career"]) == (9.0, 9.0, 180.0, "rising")
    path.write_text("next_season:\n  - {player: A B, career: retired}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="career for A B"):
        load_league(overrides_path=path)
