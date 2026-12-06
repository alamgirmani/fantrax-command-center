"""The league across every season: renames followed, luck, head-to-head, records, and the two places it shows."""

import importlib
import json

import pytest

from kbp.analytics import all_time, skill_history

ROUND = [[(0, 1), (2, 3)], [(0, 2), (1, 3)], [(0, 3), (1, 2)]]


def _season(names, weeks, base=(120.0, 100.0, 90.0, 70.0)):
    """Four teams on a fixed three-week cycle, clear skill plus a deterministic wobble."""
    out = {}
    for n in range(1, weeks + 1):
        s = {t: base[i] + 9 * (((n * (i + 3)) % 7) - 3) for i, t in enumerate(names)}
        out[f"GW{n}"] = [
            {"gw": f"GW{n}", "away": names[a], "home": names[b], "awayFPts": s[names[a]], "homeFPts": s[names[b]]}
            for a, b in ROUND[(n - 1) % 3]
        ]
    return out


RENAMES = {"Old A": "A"}
PAST = {
    "2024-25": _season(["Old A", "B", "C", "Gone"], 38),  # A played as Old A; Gone left after this season
    "2025-26": _season(["A", "B", "C", "D"], 38, base=(95.0, 118.0, 92.0, 71.0)),
}
NOW = _season(["A", "B", "C", "D"], 9)


@pytest.fixture(scope="module")
def b():
    return all_time.board("2026-27", NOW, PAST, RENAMES)


def test_a_renamed_team_is_one_manager_and_a_team_that_left_keeps_its_name(b):
    rows = {r["manager"]: r for r in b["table"]}
    assert set(rows) == {"A", "B", "C", "D", "Gone"} and "Old A" not in json.dumps(b["h2h"])
    assert rows["A"]["seasons"] == ["2024-25", "2025-26", "2026-27"] and rows["A"]["weeks"] == 85
    assert rows["Gone"]["seasons"] == ["2024-25"] and rows["D"]["weeks"] == 47
    assert b["renamed"] == [{"was": "Old A", "now": "A"}] and b["active"] == ["A", "B", "C", "D"]
    assert b["complete"] == ["2024-25", "2025-26"] and b["through"] == 9


def test_titles_count_only_finished_seasons_and_points_follow_the_record(b):
    rows = {r["manager"]: r for r in b["table"]}
    assert rows["A"]["titles"] == ["2024-25"] and rows["B"]["titles"] == ["2025-26"]
    assert all(r["pts"] == 3 * r["w"] + r["d"] for r in b["table"])
    assert [r["pts"] for r in b["table"]] == sorted((r["pts"] for r in b["table"]), reverse=True)


def test_luck_is_real_points_against_the_all_play_expectation_and_cancels_out_each_season():
    rows = all_time.season_rows("x", PAST["2025-26"])
    assert sum(r["luck"] for r in rows) == pytest.approx(0, abs=1e-9)  # one manager's gift is another's loss
    week = {"a": 10.0, "b": 5.0, "c": 5.0}
    assert all_time._expected(week, "a") == 3 and all_time._expected(week, "b") == 0.5  # noqa: SLF001


def test_every_head_to_head_is_the_mirror_of_the_other_side(b):
    for m, opponents in b["h2h"].items():
        for o, p in opponents.items():
            q = b["h2h"][o][m]
            assert (p["w"], p["d"], p["l"], p["pf"]) == (q["l"], q["d"], q["w"], q["pa"])
            assert p["games"] == p["w"] + p["d"] + p["l"]
    assert "Gone" not in b["h2h"]["D"]  # never met


def test_a_record_without_a_win_has_no_biggest_win():
    lost = [
        {"season": "s", "gw": "GW1", "mine": 50.0, "theirs": 80.0},
        {"season": "s", "gw": "GW2", "mine": 60.0, "theirs": 61.0},
    ]
    p = all_time.pair(lost)
    assert p["best"] is None and p["worst"]["gw"] == "GW1" and p["last"]["gw"] == "GW2" and (p["w"], p["l"]) == (0, 2)


def test_records_are_the_extremes_of_every_season(b):
    r = b["records"]
    every = [
        x for w in (*PAST.values(), NOW) for rows in w.values() for g in rows for x in (g["awayFPts"], g["homeFPts"])
    ]
    assert r["high"][0]["score"] == max(every) and r["low"][0]["score"] == min(every)
    assert [x["margin"] for x in r["margins"]] == sorted((x["margin"] for x in r["margins"]), reverse=True)
    assert len(r["high"]) == all_time.TOP and all(x["length"] >= 1 for x in r["wins"] + r["losses"])
    assert [x["season"] for x in r["races"]] == ["2024-25", "2025-26"]  # the live season is not a finished race
    assert {x["season"] for x in r["best_season"]} <= {"2024-25", "2025-26"}


def test_runs_count_consecutive_real_results():
    weeks = {
        f"GW{n}": [{"away": "x", "home": "y", "awayFPts": s, "homeFPts": 50.0}]
        for n, s in enumerate([60, 70, 40, 80, 90, 95, 10], 1)
    }
    runs = {r["kind"]: r for r in all_time._streaks("s", weeks) if r["manager"] == "x"}  # noqa: SLF001
    assert (runs["w"]["length"], runs["w"]["from"], runs["w"]["to"]) == (3, "GW4", "GW6")
    assert runs["l"]["length"] == 1


def test_nothing_without_a_past_season():
    assert all_time.board("2026-27", NOW, {}, RENAMES) is None and all_time.board("2026-27", {}, PAST, {}) is None


def test_carry_over_follows_a_renamed_manager():
    past = {"2025-26": _season(["Old A", "B", "C", "D"], 12)}
    now = _season(["A", "B", "C", "D"], 9)
    assert skill_history.board("2026-27", now, past)["carry"][0]["teams"] == 3  # by name, Old A is a stranger
    assert skill_history.board("2026-27", now, past, RENAMES)["carry"][0]["teams"] == 4


def test_the_card_shows_every_view_and_marks_renamed_and_departed_teams(season, board_data, b):
    tab = importlib.import_module("kbp.render.tabs.league_tables")
    bare = tab.build_page(season, board_data)
    assert "The league across every season" in bare and "Nothing to add up yet" in bare and "lta-table" not in bare
    html = tab.build_page(season, {**board_data, "all_time": json.loads(json.dumps(b))})
    assert "The league across every season" in html and all(
        f'id="lta-{v}"' in html for v in ("table", "luck", "h2h", "records")
    )
    assert "(was Old A)" in html and "Gone <span" in html and "(left)" in html
    assert "Title races" in html and "2026-27 (through GW9)" in html


def test_next_opponent_shows_the_all_time_record_against_him(season, board_data, state, lg):
    report = board_data["next_opponent"]
    me, opp = report["me"]["manager"], report["opponent"]["manager"]
    b = all_time.board("2026-27", state["matchups"], {"2025-26": state["matchups"]}, lg.renames)
    page = importlib.import_module("kbp.render.tabs.next_opponent").build_page
    html = page(season, {**board_data, "all_time": json.loads(json.dumps(b))})
    rec = b["h2h"][me][opp]
    assert f"you are {rec['w']}-{rec['d']}-{rec['l']} against him in {rec['games']} meetings" in html
    assert "All-time (2025-26 on)" in html and "All-time" not in page(season, board_data)
