"""kbp command line: ingest (dry run and refusal), check, and argument handling."""

import pytest

from kbp import cli, replay
from kbp.ingest import loaders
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
    assert "GW9: ingesting" in out and "of_csv_path" in out and "claims_csv_path" in out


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

    def fake(label, **kw):
        called["label"], called["inputs"] = label, sorted(kw)
        return {"meta": {"weeks_loaded": ["GW9"], "elapsed_gw": 9}}, {}

    monkeypatch.setattr(weekly, "run_weekly_update", fake)
    assert _run("ingest", "GW9") == 0
    assert called["label"] == "GW9" and "of_csv_path" in called["inputs"]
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
