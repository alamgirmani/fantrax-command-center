"""Next-season projection (kbp.analytics.projection)."""

import pytest

from kbp.analytics import projection as pj
from kbp.ingest import loaders
from kbp.league import load_league


def _line(pts, gp, pos="M", **kw):
    return {"pts": pts, "gp": gp, "pos": pos, "name": kw.get("name", "x"), "team": kw.get("team", "AAA")}


def test_rates_and_availability_lean_on_the_latest_season():
    # points per game pools the seasons by recency and steadies a short record
    current = {"a": _line(40.0, 4), "b": _line(0.0, 0)}
    last = {"a": _line(200.0, 20), "z": _line(100.0, 20)}
    out = pj.project(current, [last], weeks_so_far=4, season_gws=38)
    mean = (40 + 200 + 100) / (4 + 20 + 20)  # every M player-season pooled
    expected = (40 + pj.DECAY * 200 + pj.SHRINK_GAMES * mean) / (4 + pj.DECAY * 20 + pj.SHRINK_GAMES)
    assert out["a"]["ppg"] == pytest.approx(expected, abs=0.005)
    assert out["b"]["ppg"] == pytest.approx(mean, abs=0.005)  # no games anywhere: the position average
    assert out["b"]["avail"] == 0 and out["b"]["points"] == 0  # and no reason to expect him to play
    assert "z" not in out  # not in this season's universe: left the league

    # availability leans on the latest season and never exceeds every week
    current = {"a": _line(30.0, 2), "b": _line(50.0, 9)}
    last = {"a": _line(380.0, 38), "b": _line(0.0, 0)}
    out = pj.project(current, [last], weeks_so_far=4, season_gws=38)
    a = (2 + pj.AVAIL_DECAY * 38) / (4 + pj.AVAIL_DECAY * 38)
    assert out["a"]["avail"] == pytest.approx(a, abs=0.001)
    assert out["b"]["avail"] == 1.0  # nine games in four weeks (a data quirk) is still every week
    assert out["a"]["points"] == pytest.approx(
        out["a"]["ppg"] * out["a"]["avail"] * 38, abs=0.5
    )  # the stored ppg and avail are rounded


def test_the_board_projects_the_live_universe_less_the_departed(state, lg):
    some = next(iter(state["player_weeks"][-1]["stats"].values()))["name"]
    b = pj.board(state, [loaders.load_season_lines("2526")], lg.season_gws, departed={some})
    assert b["through_gw"] == state["meta"]["elapsed_gw"] and b["season_gws"] == lg.season_gws
    assert b["players"] and some not in {p["name"] for p in b["players"].values()}
    assert all(0 <= p["avail"] <= 1 and p["points"] >= 0 for p in b["players"].values())
    assert pj.board({**state, "player_weeks": []}, [], 38) is None


def test_past_season_lines_come_from_both_exports_and_are_empty_without_them(tmp_path):
    (tmp_path / "outfield_2526.csv").write_text(
        '"ID","Position","FPts","GP"\n"*a1*","M,F","1,204.5","30"\n', encoding="utf-8"
    )
    (tmp_path / "gk_2526.csv").write_text('"ID","Position","FPts","GP"\n"*g1*","G","99","10"\n', encoding="utf-8")
    lines = loaders.load_season_lines("2526", tmp_path)
    assert lines == {"a1": {"pts": 1204.5, "gp": 30.0, "pos": "M"}, "g1": {"pts": 99.0, "gp": 10.0, "pos": "G"}}
    assert loaders.load_season_lines("1999", tmp_path) == {}


def test_the_points_the_manager_expects_move_the_projection(tmp_path):
    path = tmp_path / "overrides.yaml"
    path.write_text("next_season:\n  - {player: A B, points: 9, career: rising}\n", encoding="utf-8")
    known = load_league(overrides_path=path).next_season
    p = {"a": {"name": "A B", "ppg": 6.0, "rate": 6.0, "points": 120.0}}
    out = pj.with_known(p, known)["a"]
    assert (out["ppg"], out["rate"], out["points"], out["career"]) == (9.0, 9.0, 180.0, "rising")
    path.write_text("next_season:\n  - {player: A B, career: retired}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="career for A B"):
        load_league(overrides_path=path)
