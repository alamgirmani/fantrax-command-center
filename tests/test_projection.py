"""Next-season projection (kbp.analytics.projection) and the simulator pool it re-projects (render.tabs.draft_room)."""

import json

import pytest

from kbp.analytics import projection as pj
from kbp.ingest import loaders
from kbp.render.tabs import draft_room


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

    # movers need a pre season projection and run both ways
    projected = {p: {"points": v} for p, v in {"up": 300.0, "down": 50.0, "new": 200.0, "flat": 100.0}.items()}
    m = pj.movers(projected, {"up": 100.0, "down": 250.0, "new": 0.0, "flat": 100.0}, n=1)
    assert [r["pid"] for r in m["up"]] == ["up"] and m["up"][0]["change"] == 200.0
    assert [r["pid"] for r in m["down"]] == ["down"] and m["down"][0]["change"] == -200.0


def test_the_board_projects_the_live_universe_less_the_departed(state, lg):
    some = next(iter(state["player_weeks"][-1]["stats"].values()))["name"]
    b = pj.board(state, [loaders.load_season_lines("2526")], {}, lg.season_gws, departed={some})
    assert b["through_gw"] == state["meta"]["elapsed_gw"] and b["season_gws"] == lg.season_gws
    assert b["players"] and some not in {p["name"] for p in b["players"].values()}
    assert all(0 <= p["avail"] <= 1 and p["points"] >= 0 for p in b["players"].values())
    assert pj.board({**state, "player_weeks": []}, [], {}, 38) is None


def test_past_season_lines_come_from_both_exports_and_are_empty_without_them(tmp_path):
    (tmp_path / "outfield_2526.csv").write_text(
        '"ID","Position","FPts","GP"\n"*a1*","M,F","1,204.5","30"\n', encoding="utf-8"
    )
    (tmp_path / "gk_2526.csv").write_text('"ID","Position","FPts","GP"\n"*g1*","G","99","10"\n', encoding="utf-8")
    lines = loaders.load_season_lines("2526", tmp_path)
    assert lines == {"a1": {"pts": 1204.5, "gp": 30.0, "pos": "M"}, "g1": {"pts": 99.0, "gp": 10.0, "pos": "G"}}
    assert loaders.load_season_lines("1999", tmp_path) == {}


# ---- the simulator's pool ------------------------------------------------------------------------------------


OLD = [
    {"id": "kept", "player": "Kept", "team": "OLD", "pos": "M", "proj_points": 100.0, "anchor_price": 1.0,
     "history": [{"season": "2025-26", "bid": 50, "fpts": 200.0}], "traits": [{"label": "t"}]},
    {"id": "gone", "player": "Gone", "team": "OLD", "pos": "F", "proj_points": 400.0, "history": [], "traits": []},
]  # fmt: skip
LIVE = {
    "kept": {"name": "Kept", "team": "NEW", "pos": "M", "points": 300.0},
    "fresh": {"name": "Fresh </script>", "team": "PRO", "pos": "D", "points": 120.0},
    "unused": {"name": "Never Played", "team": "PRO", "pos": "G", "points": 0.0},
}


def test_the_simulator_gets_the_new_pool_and_nothing_else_changes():
    # the pool follows the live projection
    pool = {p["id"]: p for p in draft_room.reproject(OLD, LIVE)}
    assert set(pool) == {"kept", "fresh"}  # gone left the league; fresh joined it; unused has never played
    kept = pool["kept"]
    assert (kept["proj_points"], kept["team"], kept["traits"]) == (300.0, "NEW", [{"label": "t"}])
    assert kept["anchor_price"] == 75.0  # $50 bought 200 points; 300 projected is 1.5x
    assert pool["fresh"]["anchor_price"] is None and pool["fresh"]["history"] == []
    assert [p["id"] for p in draft_room.reproject(OLD, LIVE)] == ["kept", "fresh"]  # highest projection first

    # the anchor is clamped and weights the last two priced seasons
    two = [{"bid": 10, "fpts": 100.0}, {"bid": 20, "fpts": 200.0}]
    assert draft_room._anchor(two, 170.0) == 20.0  # base 0.7*200 + 0.3*100 = 170
    assert draft_room._anchor(two, 1000.0) == 36.0 and draft_room._anchor(two, 1.0) == 12.0  # 1.8x and 0.6x caps
    assert draft_room._anchor([{"bid": 10, "fpts": 5.0}], 100.0) is None  # a near-empty season prices nothing

    # the page gets the new pool and nothing else changes
    data = {"players": OLD, "manager_profiles": {"A": 1}}
    html = "<script>const DATA = " + json.dumps(data) + ";\nconst X = 1;</script>"
    out = draft_room.with_projection(html, LIVE)
    start = out.index(draft_room.DATA_START) + len(draft_room.DATA_START)
    got, end = json.JSONDecoder().raw_decode(out, start)
    assert got["manager_profiles"] == {"A": 1} and {p["id"] for p in got["players"]} == {"kept", "fresh"}
    assert out[end:] == ";\nconst X = 1;</script>" and out.count("</script>") == 1  # a name cannot end the script
    assert draft_room.with_projection("<p>no data</p>", LIVE) == "<p>no data</p>"
