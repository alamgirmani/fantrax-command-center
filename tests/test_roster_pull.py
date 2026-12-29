"""Pulling rosters from Fantrax's public endpoint: checked before saving, saved like the hand-saved pulls."""

import json
import re
from datetime import UTC, date, datetime

import pytest

from kbp.ingest import loaders, roster_pull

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


INFO = {"name": "KBP", "playerInfo": {"p1": {"status": "WW"}, "p2": {"status": "FA"}, "p3": {"status": "T"}}}


def fake_fantrax(current=None, finished=None, scores=None, info=None):
    """A stand-in for the endpoints: the current lineups, a finished period's lineups, and its matchup scores."""
    current = current if current is not None else good()
    finished = finished if finished is not None else {**good(), "period": 13}
    scores = scores if scores is not None else {"period": 13, "matchups": [{"away": {}, "home": {}}]}
    asked: list[str] = []

    def get(url):
        asked.append(url)
        if "getMatchupScores" in url:
            return scores
        if "getLeagueInfo" in url:
            return info if info is not None else INFO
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
        "wire_status_2026-12-05.json",
        "league_info_2026-12-05.json",
    ]
    assert asked[1:] == [
        "https://www.fantrax.com/fxea/general/getTeamRosters?leagueId=abc&period=13",
        "https://www.fantrax.com/fxea/general/getMatchupScores?leagueId=abc&period=13",
        "https://www.fantrax.com/fxea/general/getLeagueInfo?leagueId=abc",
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
    assert [p.name for p in saved] == [
        "rosters_gw14_2026-12-05.json",
        "wire_status_2026-12-05.json",
        "league_info_2026-12-05.json",
    ]
    assert found == ["GW13 final: asked for GW13's lineups, got period 12", "GW13 final: no matchup scores for GW13"]


@pytest.mark.parametrize(
    ("down", "saved_kinds", "problem"),
    [
        ("getMatchupScores", ["rosters", "wire_status", "league_info"], "GW13 final: getMatchupScores failed"),
        ("&period=13", ["rosters", "wire_status", "league_info"], "GW13 final: getTeamRosters failed"),
        ("getLeagueInfo", ["rosters", "final_rosters", "final_matchups"], "getLeagueInfo failed"),
        ("getTeamRosters", ["wire_status", "league_info"], "getTeamRosters failed"),
    ],
)
def test_a_failed_call_is_reported_and_the_other_parts_still_run(tmp_path, down, saved_kinds, problem):
    answer, _ = fake_fantrax()

    def get(url):
        if down in url:
            raise roster_pull.FantraxRequestError(problem.removeprefix("GW13 final: "))
        return answer(url)

    saved, found = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 5), get)
    assert found == [problem]
    assert [re.sub(r"(_gw\d+)?_2026-12-05\.json$", "", p.name) for p in saved] == saved_kinds
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(p.name for p in saved)


def test_a_bad_current_pull_still_pulls_the_finished_week_and_the_first_week_has_none(tmp_path):
    current = good()
    current["rosters"].pop("t2")
    get, _ = fake_fantrax(current=current)
    saved, found = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 12, 5), get)
    assert found == ["Grey Wardens is missing"] and len(saved) == 4
    get, asked = fake_fantrax(current={**good(), "period": 1})
    saved, _ = roster_pull.daily("abc", TEAMS, tmp_path, date(2026, 8, 20), get)
    assert len(asked) == 2 and [p.name for p in saved] == ["rosters_gw1_2026-08-20.json"]


def test_the_wire_is_saved_when_a_status_changes_and_the_league_info_only_when_its_settings_do(tmp_path):
    day = date(2026, 12, 5)
    get, _ = fake_fantrax()
    saved, _ = roster_pull.pull_wire("abc", tmp_path, day, get)
    wire = json.loads(saved[0].read_text(encoding="utf-8"))
    assert wire["ww"] == ["p1"] and wire["counts"] == {"FA": 1, "WW": 1, "owned": 1} and wire["pulled"] == "2026-12-05"
    claimed = {**INFO, "playerInfo": {**INFO["playerInfo"], "p1": {"status": "T"}}}
    get, _ = fake_fantrax(info=claimed)
    saved, _ = roster_pull.pull_wire("abc", tmp_path, date(2026, 12, 6), get)
    assert [p.name for p in saved] == ["wire_status_2026-12-06.json"]  # a claim, not a settings change
    get, _ = fake_fantrax(info={**claimed, "name": "KBP 2"})
    saved, _ = roster_pull.pull_wire("abc", tmp_path, date(2026, 12, 7), get)
    assert [p.name for p in saved] == ["league_info_2026-12-07.json"]


def test_league_info_without_player_statuses_is_a_problem_and_saves_nothing(tmp_path):
    get, _ = fake_fantrax(info={"name": "KBP"})
    assert roster_pull.pull_wire("abc", tmp_path, date(2026, 12, 5), get) == (
        [],
        ["no player statuses in getLeagueInfo"],
    )


def test_the_key_is_added_to_the_query_string():
    request = roster_pull._request("https://www.fantrax.com/fxea/general/getMatchupScores?leagueId=abc&period=13", "k1")
    assert request.full_url.endswith("getMatchupScores?leagueId=abc&period=13&apiKey=k1")
    assert request.get_method() == "GET" and request.get_header("User-agent") == "kbp-client"
    assert (
        roster_pull._request("https://x.test/getLeagueSeasons", "k1").full_url
        == "https://x.test/getLeagueSeasons?apiKey=k1"
    )


def test_a_failed_call_never_shows_the_key(monkeypatch):
    from urllib.error import HTTPError

    def refuse(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", {}, None)

    monkeypatch.setenv("FANTRAX_API_KEY", "secret-k1")
    monkeypatch.setattr(roster_pull, "urlopen", refuse)
    with pytest.raises(roster_pull.FantraxRequestError) as raised:
        roster_pull.fetch(roster_pull.URL.format(league="abc"))
    assert str(raised.value) == "getTeamRosters failed: HTTPError 403" and raised.value.__cause__ is None


def test_fantraxs_refusal_is_reported_in_its_own_words(tmp_path):
    refused = {"error": {"code": "WARNING", "message": "This API requires an API key."}}
    assert roster_pull.problems(refused, TEAMS) == ["Fantrax refused the call: This API requires an API key."]
    get, _ = fake_fantrax(info=refused)
    assert roster_pull.pull_wire("abc", tmp_path, date(2026, 12, 5), get) == (
        [],
        ["Fantrax refused the call: This API requires an API key."],
    )


def test_a_missing_key_stops_before_any_request(monkeypatch):
    monkeypatch.delenv("FANTRAX_API_KEY", raising=False)
    monkeypatch.setattr(roster_pull, "urlopen", lambda *a, **k: pytest.fail("no request without a key"))
    with pytest.raises(roster_pull.MissingApiKeyError):
        roster_pull.fetch(roster_pull.URL.format(league="abc"))


def test_draft_positions_are_kept_with_the_day_and_only_when_they_moved(tmp_path):
    ann, bob = {"id": "a", "name": "Ann", "pos": "M", "ADP": 1.5}, {"id": "b", "name": "Bob", "pos": "F", "ADP": 7.0}
    asked = []

    def pull(day, answer):
        return roster_pull.pull_drafted(tmp_path, date(2026, 12, day), lambda url: asked.append(url) or answer)

    [path], found = pull(5, [ann, bob])
    assert found == [] and path.name == "draft_positions_2026-12-05.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {"saved": "2026-12-05", "positions": {"a": 1.5, "b": 7.0}}
    assert pull(6, [ann, bob]) == ([], []) and len(pull(7, [ann, {**bob, "ADP": 6.0}])[0]) == 1
    assert asked[0] == "https://www.fantrax.com/fxea/general/getAdp?sport=EPL"
    assert [day for day, _ in loaders.load_draft_positions(tmp_path)] == ["2026-12-05", "2026-12-07"]
    refused = {"error": {"code": "WARNING", "message": "This API key does not cover this call"}}
    assert pull(8, refused) == ([], ["Fantrax refused the call: This API key does not cover this call"])
    assert pull(8, []) == ([], ["no draft positions in getAdp"]) and len(list(tmp_path.iterdir())) == 2


def test_the_gameweek_being_played_is_kept_with_the_moment_it_was_pulled(tmp_path):
    def scores(points):
        away, home = {"teamId": "t1", "score": points, "gamesPlayed": 3}, {"teamId": "t2"}
        return {"period": 13, "matchups": [{"away": away, "home": home}]}

    def pull(hour, points):
        get, asked = fake_fantrax(scores=scores(points))
        now = datetime(2026, 12, 5, hour, 30, tzinfo=UTC)
        saved, found = roster_pull.pull_live("abc", TEAMS, tmp_path, now, 13, get)
        assert found == [] and all(url.endswith("&period=13") for url in asked)
        return [p.name for p in saved]

    assert pull(15, 20.5) == ["rosters_gw13_2026-12-05.json", "live_scores_gw13_2026-12-05.json"]
    assert loaders.load_live_scores(13, tmp_path) == {
        "pulled": "2026-12-05T15:30+00:00",
        "scores": {"t1": [20.5, 3], "t2": [0.0, 0]},
    }
    assert pull(16, 20.5) == [] and pull(17, 31.0) == ["live_scores_gw13_2026-12-05.json"]
    assert loaders.load_live_scores(13, tmp_path)["scores"]["t1"] == [31.0, 3]
    assert loaders.load_live_scores(12, tmp_path) is None and loaders.load_lineups(12, tmp_path) is None
    assert loaders.load_lineups(13, tmp_path)["rosters_file"] == "rosters_gw13_2026-12-05.json"
    get, _ = fake_fantrax(scores={"period": 13, "matchups": []})
    now = datetime(2026, 12, 5, 18, tzinfo=UTC)
    assert roster_pull.pull_live("abc", TEAMS, tmp_path, now, 13, get) == ([], ["no live scores for GW13"])


def test_a_day_falls_in_the_gameweek_that_started_last(tmp_path):
    periods = [{"number": 1, "startDate": "2026-08-14T15:00"}, {"number": 2, "startDate": "2026-08-21T15:00"}]
    (tmp_path / "league_info_2026-08-01.json").write_text(json.dumps({"scoringPeriods": periods}), encoding="utf-8")
    days = [date(2026, 8, 1), date(2026, 8, 14), date(2026, 8, 20), date(2026, 8, 23)]
    assert [loaders.gameweek_on(d, tmp_path) for d in days] == [None, 1, 1, 2]
