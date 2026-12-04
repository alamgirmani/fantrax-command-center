"""kbp command line: ingest (dry run and refusal), check, and argument handling."""

import pytest

from kbp import cli, replay
from kbp.ingest import loaders
from kbp.ingest.schema import SCHEMA_VERSION
from kbp.paths import API_DIR


def _run(*argv):
    with pytest.raises(SystemExit) as e:
        cli.main(list(argv))
    return e.value.code


def test_check_passes_on_the_frozen_state(capsys):
    assert _run("check") == 0
    out = capsys.readouterr().out
    assert "state OK" in out and "FAIL" not in out


def test_ingest_dry_run_lists_the_files_it_would_use(capsys):
    assert _run("ingest", "GW9", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "GW9: ingesting" in out and "of_csv" in out and "claims_csv" in out


def test_ingest_of_a_gameweek_with_no_raw_folder_explains_what_to_add():
    msg = _run("ingest", "GW99")
    assert isinstance(msg, str) and "gw99" in msg and "outfield.csv" in msg


def test_ingest_accepts_a_bare_number():
    assert _run("ingest", "9", "--dry-run") == 0


def test_a_command_is_required():
    assert _run() == 2


def test_latest_picks_the_highest_numbered_api_file():
    assert "2026-11-03" in loaders.latest_api(API_DIR, "rosters_gw10*.json").name
    assert loaders.latest_api(API_DIR, "nothing_matches_*.json") is None


def test_replay_command_reports_gaps_without_failing(capsys):
    assert _run("replay") == 0
    out = capsys.readouterr().out
    assert "replayed" in out and "difference(s) from the live state" in out


def test_build_and_release_map_success_to_exit_codes(monkeypatch):
    from kbp import build

    seen = {}
    monkeypatch.setattr(build, "run", lambda **kw: seen.update(kw) or True)
    monkeypatch.setattr(build, "release", lambda: False)
    assert _run("build", "--force", "--no-verify", "--no-tests") == 0
    assert seen == {"force": True, "verify_browser": False, "tests": False}
    assert _run("release") == 1


def test_a_non_gameweek_is_rejected_before_anything_is_read():
    assert "not a gameweek" in str(_run("ingest", "banana"))


def test_ingest_folds_the_week_and_reports_where_the_state_now_stands(monkeypatch, capsys):
    from kbp import weekly

    called = {}

    def fake(label, inputs):
        called["label"], called["inputs"] = label, inputs.provided()
        return {"meta": {"weeks_loaded": ["GW9"], "elapsed_gw": 9}}, {}

    monkeypatch.setattr(weekly, "run_weekly_update", fake)
    monkeypatch.setattr(cli, "record_forecast", lambda: called.setdefault("forecast", True))
    assert _run("ingest", "GW9") == 0
    assert called["label"] == "GW9" and "of_csv" in called["inputs"]
    assert called["forecast"], "a week's ingest logs the next week's forecast"
    assert "state now through GW9, elapsed_gw=9" in capsys.readouterr().out


def test_replay_strict_exits_nonzero_when_the_replay_differs(monkeypatch, capsys):
    monkeypatch.setattr(replay, "compare", lambda *a: ["player_weeks GW1: differs"])
    assert _run("replay", "--strict") == 1
    assert "1 difference(s)" in capsys.readouterr().out


def test_check_fails_and_names_the_failing_invariant(monkeypatch, capsys):
    from kbp import invariants

    monkeypatch.setattr(invariants, "run_all", lambda state, lg: {"some_check": ["it broke"], "other": []})
    assert _run("check") == 1
    out = capsys.readouterr().out
    assert "FAIL some_check" in out and "it broke" in out and "ok   other" in out


def test_replay_command_reports_lineups_taken_from_the_log(monkeypatch, capsys):
    fake = replay.Replay({}, replayed=["GW5"], rebuilt_lineups={"GW5": ["a", "b"]}, lineup_gaps=["GW6"])
    monkeypatch.setattr(replay, "replay", lambda *a, **k: fake)
    monkeypatch.setattr(replay, "compare", lambda *a: [])
    assert _run("replay") == 0
    out = capsys.readouterr().out
    assert "GW5 2" in out and "still missing a manager's lineup: GW6" in out


def test_lineups_command_is_a_dry_run_unless_applied(monkeypatch, capsys):
    from kbp.ingest import state_io

    fix = replay.LineupFix({"GW5": ["a"]}, ["GW6"], {"GW5": 8.0}, {"GW5": 1.0})
    monkeypatch.setattr(replay, "improve_lineups", lambda state, lg: fix)
    saved = []
    monkeypatch.setattr(state_io, "save_state", lambda state, path: saved.append(path))
    assert _run("lineups") == 0
    out = capsys.readouterr().out
    assert "8.00 ->  1.00" in out and "dry run" in out and "GW6" in out and not saved
    assert _run("lineups", "--apply") == 0
    assert saved and "saved" in capsys.readouterr().out


def test_lineups_command_with_nothing_to_adopt_says_nothing_about_saving(monkeypatch, capsys):
    fix = replay.LineupFix({}, [], {"GW5": 1.0}, {"GW5": 1.0})
    monkeypatch.setattr(replay, "improve_lineups", lambda state, lg: fix)
    assert _run("lineups", "--apply") == 0
    out = capsys.readouterr().out
    assert "dry run" not in out and "saved" not in out


def _old_state_file(tmp_path, state):
    import copy
    import json

    old = copy.deepcopy(state)
    del old["provenance"]
    old["meta"]["schema_version"] = 1
    path = tmp_path / "live.json"
    path.write_text(json.dumps(old), encoding="utf-8")
    return path


def test_migrate_upgrades_an_old_state_file_and_keeps_the_previous_copy(monkeypatch, capsys, tmp_path, state):
    import json

    path = _old_state_file(tmp_path, state)
    monkeypatch.setattr(cli, "STATE_PATH", path)
    assert _run("migrate") == 0
    assert f"v1 -> v{SCHEMA_VERSION}" in capsys.readouterr().out
    assert json.loads(path.read_text(encoding="utf-8"))["meta"]["schema_version"] == SCHEMA_VERSION
    assert json.loads((tmp_path / "live.json.prev").read_text(encoding="utf-8"))["meta"]["schema_version"] == 1


def test_migrate_leaves_a_current_state_file_alone(monkeypatch, capsys, tmp_path, state):
    import json

    path = tmp_path / "live.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(cli, "STATE_PATH", path)
    assert _run("migrate") == 0
    assert f"already schema v{SCHEMA_VERSION}" in capsys.readouterr().out
    assert not (tmp_path / "live.json.prev").exists()


def test_forecast_logs_the_coming_week_once(monkeypatch, capsys):
    from kbp.ingest import forecast_log

    logged = []

    def fake_record(week):
        logged.append(week)
        return len(logged) == 1

    monkeypatch.setattr(forecast_log, "record", fake_record)
    assert _run("forecast") == 0 and _run("forecast") == 0
    out = capsys.readouterr().out
    assert "logged the GW10 forecast (5 games)" in out and "GW10 forecast already logged" in out
    assert logged[0]["gw"] == "GW10" and logged[0]["made_on"]


def test_forecast_without_a_fixture_cycle_says_what_it_needs(monkeypatch, capsys):
    from kbp.analytics import forecasts

    monkeypatch.setattr(forecasts, "week_forecast", lambda season: None)
    assert cli.record_forecast() is False
    assert "no forecast logged" in capsys.readouterr().out


def test_pull_rosters_saves_a_good_pull_and_refuses_a_bad_one(capsys, monkeypatch, tmp_path):
    import dataclasses

    from kbp import league
    from kbp.ingest import roster_pull

    monkeypatch.setattr(league, "LEAGUE", dataclasses.replace(league.LEAGUE, fantrax_id="abc"))
    saved = tmp_path / "rosters_gw14_2026-12-05.json"
    monkeypatch.setattr(roster_pull, "pull", lambda *a, **k: (saved, []))
    assert _run("pull-rosters") == 0 and "saved rosters_gw14_2026-12-05.json" in capsys.readouterr().out
    monkeypatch.setattr(roster_pull, "pull", lambda *a, **k: (None, ["Masters xi is missing"]))
    assert _run("pull-rosters") == 1
    out = capsys.readouterr().out
    assert "Masters xi is missing" in out and "NOT saved" in out
    monkeypatch.setattr(league, "LEAGUE", dataclasses.replace(league.LEAGUE, fantrax_id=""))
    assert _run("pull-rosters") == 1 and "fantrax_league_id" in capsys.readouterr().out
