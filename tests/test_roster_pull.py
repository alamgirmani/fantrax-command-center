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
