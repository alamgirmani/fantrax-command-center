"""kbp command line: ingest (dry run and refusal), check, and argument handling."""

import pytest

from kbp import cli, replay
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
    assert "2026-11-03" in replay.latest_api(API_DIR, "rosters_gw10*.json").name
    assert replay.latest_api(API_DIR, "nothing_matches_*.json") is None


def test_replay_command_reports_gaps_without_failing(capsys):
    assert _run("replay") == 0
    out = capsys.readouterr().out
    assert "replayed" in out and "difference(s) from the live state" in out
