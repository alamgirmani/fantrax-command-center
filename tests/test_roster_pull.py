"""Pulling rosters from Fantrax's public endpoint: checked before saving, saved like the hand-saved pulls."""

import json
from datetime import date

from kbp.ingest import roster_pull

TEAMS = {"t1": "Emperors United", "t2": "Grey Wardens"}


def team(name, first, active=11, size=15):
    items = [
        {"id": f"{first}{i}", "position": "M", "status": "ACTIVE" if i < active else "RESERVE"} for i in range(size)
    ]
    return {"teamName": name, "rosterItems": items}


def good():
    return {"period": 14, "rosters": {"t1": team("Emperors United", "a"), "t2": team("Grey Wardens", "b")}}


def test_a_good_pull_is_saved_compact_and_unescaped(tmp_path):
    raw = good()
    raw["rosters"]["t2"]["teamName"] = "Goal Digger’s XI"
    asked = []
    path, found = roster_pull.pull("abc", TEAMS, tmp_path, date(2026, 12, 5), lambda url: asked.append(url) or raw)
    assert found == [] and path is not None and path.name == "rosters_gw14_2026-12-05.json"
    assert asked == ["https://www.fantrax.com/fxea/general/getTeamRosters?leagueId=abc"]
    text = path.read_text(encoding="utf-8")
    assert "’" in text and ", " not in text and json.loads(text) == raw


def test_a_bad_pull_is_reported_and_not_saved(tmp_path):
    raw = good()
    raw["rosters"]["t1"] = team("Emperors United", "a", active=10)
    raw["rosters"]["t2"]["rosterItems"].append({"id": "a0", "position": "M", "status": "RESERVE"})
    path, found = roster_pull.pull("abc", TEAMS, tmp_path, date(2026, 12, 5), lambda url: raw)
    assert path is None and list(tmp_path.iterdir()) == []
    assert found == ["Emperors United has 10 ACTIVE players, not 11", "player a0 is on 2 rosters"]


def test_a_missing_team_or_period_is_reported():
    raw = good()
    del raw["rosters"]["t2"]
    assert roster_pull.problems(raw, TEAMS) == ["Grey Wardens is missing"]
    assert roster_pull.problems({"rosters": {}}, TEAMS) == ["no lineup period in the response"]


def test_a_team_the_league_does_not_know_is_ignored():
    raw = good()
    raw["rosters"]["t9"] = team("Someone Else", "z", active=3)
    assert roster_pull.problems(raw, TEAMS) == []


def fake_fantrax(current=None, finished=None, scores=None):
    """A stand-in for the endpoints: the current lineups, a finished period's lineups, and its matchup scores."""
    current = current if current is not None else good()
    finished = finished if finished is not None else {**good(), "period": 13}
    scores = scores if scores is not None else {"period": 13, "matchups": [{"away": {}, "home": {}}]}
    asked: list[str] = []

    def get(url):
        asked.append(url)
        if "getMatchupScores" in url:
            return scores
        return finished if "&period=" in url else current

    return get, asked


def test_the_days_run_keeps_the_current_lineups_and_the_finished_weeks_record(tmp_path):
    get, asked = fake_fantrax()
    saved, found = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 5), get)
    assert found == []
    assert [p.name for p in saved] == [
        "rosters_gw14_2026-12-05.json",
        "final_rosters_gw13_2026-12-05.json",
        "final_matchups_gw13_2026-12-05.json",
    ]
    assert asked[1:] == [
        "https://www.fantrax.com/fxea/general/getTeamRosters?leagueId=abc&period=13",
        "https://www.fantrax.com/fxea/general/getMatchupScores?leagueId=abc&period=13",
    ]


def test_the_finished_week_is_saved_again_only_when_fantrax_changed_it(tmp_path):
    get, _ = fake_fantrax()
    roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 5), get)
    saved, _ = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 6), get)
    assert [p.name for p in saved] == ["rosters_gw14_2026-12-06.json"]  # the finished week is unchanged
    corrected = {"period": 13, "matchups": [{"away": {"score": 1}, "home": {}}]}  # a late stat correction
    get, _ = fake_fantrax(scores=corrected)
    saved, _ = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 7), get)
    assert [p.name for p in saved] == ["rosters_gw14_2026-12-07.json", "final_matchups_gw13_2026-12-07.json"]


def test_a_bad_finished_week_is_reported_and_does_not_stop_the_current_pull(tmp_path):
    finished = {**good(), "period": 12}  # Fantrax answered for the wrong week
    get, _ = fake_fantrax(finished=finished, scores={"period": 13, "matchups": []})
    saved, found = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 5), get)
    assert [p.name for p in saved] == ["rosters_gw14_2026-12-05.json"]
    assert found == ["GW13 final: asked for GW13's lineups, got period 12", "GW13 final: no matchup scores for GW13"]


def test_a_bad_current_pull_still_pulls_the_finished_week_and_the_first_week_has_none(tmp_path):
    current = good()
    current["rosters"].pop("t2")
    get, _ = fake_fantrax(current=current)
    saved, found = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 5), get)
    assert found == ["Grey Wardens is missing"] and len(saved) == 2
    get, asked = fake_fantrax(current={**good(), "period": 1})
    saved, _ = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 8, 20), get)
    assert len(asked) == 1 and [p.name for p in saved] == ["rosters_gw1_2026-08-20.json"]
