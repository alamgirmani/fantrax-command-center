"""Replay: rebuild the state from raw exports, stop honestly at gaps, and say what differs from the live state."""

import copy
import csv
import dataclasses
import shutil
from pathlib import Path

import pytest

from kbp import replay, weekly
from kbp.ingest import loaders
from kbp.paths import API_DIR, RAW_SEASON


def _week_on(folder: Path, games: int) -> None:
    """Turn a copy of a week's stats exports into those of a later week: everybody has played `games` more."""
    for name in ("outfield.csv", "goalkeepers.csv"):
        with (folder / name).open(encoding="utf-8", newline="") as f:
            head, *rows = csv.reader(f)
        gp = head.index("GP")
        with (folder / name).open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows([head, *([*r[:gp], str(int(r[gp]) + games), *r[gp + 1 :]] for r in rows)])


@pytest.fixture
def raw(tmp_path):
    """A raw folder whose only week is the fixture's GW9 export, presented as GW1 so the replay can start."""
    d = tmp_path / "raw"
    shutil.copytree(RAW_SEASON / "gw09", d / "gw01")
    return d


def test_week_inputs_uses_the_files_that_exist_and_leaves_the_rest_empty(lg):
    inputs = replay.week_inputs(9, lg)
    assert inputs.of_csv and inputs.gk_csv and inputs.claims_csv and inputs.standings_csv
    assert not inputs.api_rosters and inputs.api_rosters_file is None  # no pull for this week
    assert inputs.matchups_csv.name == "standings.csv"  # the plain export beside the detailed one
    assert replay.week_inputs(99, lg) == weekly.WeekInputs()


def test_week_inputs_names_the_api_pull_it_read(lg):
    inputs = replay.week_inputs(10, lg)
    assert inputs.api_rosters and inputs.api_rosters_file.startswith("rosters_gw10")


def test_a_week_is_replayable_only_with_both_player_stats_exports(raw):
    assert replay.missing_required(1, raw) == []
    (raw / "gw01" / "goalkeepers.csv").unlink()
    assert replay.missing_required(1, raw) == ["goalkeepers.csv"]
    assert replay.available_weeks(raw) == [1]


def test_replay_of_the_real_raw_folder_stops_at_the_first_gap(lg):
    result = replay.replay(lg)  # GW1 and GW2 lack a complete set in the frozen fixture, or some later week does
    assert result.stopped_at is not None and result.reason
    assert result.replayed == [f"GW{n}" for n in range(1, len(result.replayed) + 1)]  # no holes before the stop


def test_replay_folds_a_week_and_is_deterministic(raw, lg):
    first = replay.replay(lg, raw_dir=raw, api_dir=raw / "no_api")
    second = replay.replay(lg, raw_dir=raw, api_dir=raw / "no_api")
    assert first.replayed == ["GW1"] and first.stopped_at is None
    assert first.state["player_weeks"] and first.state["standings_weeks"][0]["label"] == "GW1"
    assert replay.compare(first.state, second.state, first.replayed) == []


def test_a_missing_folder_is_reported_as_the_stopping_point(raw, lg):
    result = replay.replay(lg, raw_dir=raw, api_dir=raw / "no_api", through=3)
    assert result.replayed == ["GW1"] and result.stopped_at == "GW2" and result.reason == "no raw folder"


def test_compare_names_what_differs(state):
    other = copy.deepcopy(state)
    other["player_weeks"][0]["stats"] = {}
    other["claim_pairs"].pop()
    other["matchups"].pop("GW2")
    diffs = replay.compare(state, other, ["GW1", "GW2", "GW9"])
    assert "player_weeks GW1: differs" in diffs
    assert "matchups GW2: differs" in diffs
    assert any(d.startswith("claim_pairs: only in replay") for d in diffs)
    assert replay.compare(state, state, ["GW1", "GW2", "GW9"]) == []


def test_the_newest_pull_of_a_week_is_its_own(tmp_path):
    # latest api prefers the highest dated pull
    for name in ("rosters_gw9_2026-10-25.json", "rosters_gw9_2026-10-29.json", "rosters_gw10_2026-11-03.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert loaders.latest_api(tmp_path, "rosters_gw9*.json").name == "rosters_gw9_2026-10-29.json"
    assert loaders.latest_api(tmp_path, "rosters_gw1*.json").name == "rosters_gw10_2026-11-03.json"

    # a weeks pull is never a later weeks pull
    """Regression: replay looked up GW1's pull as `rosters_gw1*.json`, which also matches GW10-GW19, and took
    GW14's lineup for GW1."""
    for name in (
        "rosters_gw1.json",
        "rosters_gw1_2026-12-04.json",
        "rosters_gw14_2026-12-04.json",
        "rosters_gw10.json",
    ):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert loaders.latest_api_for_week(tmp_path, "rosters", 1).name == "rosters_gw1_2026-12-04.json"
    assert loaders.latest_api_for_week(tmp_path, "rosters", 14).name == "rosters_gw14_2026-12-04.json"
    assert loaders.latest_api_for_week(tmp_path, "rosters", 2) is None


def test_compare_ignores_what_was_only_stamped_when_a_claim_was_stored(state):
    # compare tolerates keys a young state does not have yet
    young = {k: v for k, v in state.items() if k != "matchups"}
    assert "matchups GW2: differs" in replay.compare(young, state, ["GW2"])

    # compare ignores the season total stamped on a claim when it was stored
    other = copy.deepcopy(state)
    other["claim_pairs"][0]["addFPts"] = 999.0
    assert replay.compare(state, other, [f"GW{state['claim_pairs'][0]['gw']}"]) == []
    other["claim_pairs"][0]["bid"] = 123.0
    assert any("differs" in d for d in replay.compare(state, other, [f"GW{state['claim_pairs'][0]['gw']}"]))

    # compare ignores club and nested totals stamped at storage time
    other = copy.deepcopy(state)
    pair = other["claim_pairs"][0]
    pair["addTeam"], pair["dropTeam"] = "ZZZ", "YYY"
    live = copy.deepcopy(other)
    live["trade_events"] = [
        {"dt": "d", "gw": pair["gw"], "teams": ["a", "b"], "assets": [{"player": "x", "fpts": 1.0}]}
    ]
    other["trade_events"] = [
        {"dt": "d", "gw": pair["gw"], "teams": ["a", "b"], "assets": [{"player": "x", "fpts": 9.0}]}
    ]
    labels = [f"GW{pair['gw']}"]
    assert replay.compare(other, live, labels) == []
    other["trade_events"][0]["assets"][0]["player"] = "y"
    assert any("trade_events" in d and "differs" in d for d in replay.compare(other, live, labels))

    # compare ignores player fields the live week predates
    richer = copy.deepcopy(state)
    pid = next(iter(richer["player_weeks"][0]["stats"]))
    richer["player_weeks"][0]["stats"][pid]["posEligible"] = ["M"]
    label = richer["player_weeks"][0]["label"]
    assert replay.compare(richer, state, [label]) == []  # replay richer than live: fine
    assert replay.compare(state, richer, [label]) != []  # replay poorer than live: a real gap
    richer["player_weeks"][0]["stats"][pid]["FPts"] = -5
    assert any("differs" in d for d in replay.compare(richer, state, [label]))

    # compare ignores the position a claim was stored with
    other = copy.deepcopy(state)
    other["claim_pairs"][0]["addPos"] = "ZZ"
    assert replay.compare(state, other, [f"GW{state['claim_pairs'][0]['gw']}"]) == []


def test_roster_exports_are_matched_to_managers_by_their_letters_only_slug(lg, tmp_path):
    for slug in ("goaldiggers", "masters", "pontifex", "redpichu", "suttavadalondon", "trusttheprocess", "nobody"):
        (tmp_path / f"abc123-FantraxTeamRosterKappaBetaPhi{slug}.csv").write_text("", encoding="utf-8")
    (tmp_path / "notes.csv").write_text("", encoding="utf-8")
    found = replay.roster_paths(tmp_path, lg.managers)
    assert set(found) == {
        "Goal Digger's XI",
        "Masters xi",
        "Pontifex ⚜️",
        "Red Pichu1117",
        "Sutta_Vada_London",
        "TrustTheProcessFC",
    }
    assert found["Masters xi"].name.endswith("masters.csv")


def test_week_inputs_passes_the_roster_exports_it_finds(lg, raw):
    folder = raw / "gw01" / "rosters"
    folder.mkdir()
    (folder / "abc-FantraxTeamRosterKappaBetaPhifeviquick.csv").write_text("", encoding="utf-8")
    inputs = replay.week_inputs(1, lg, raw_dir=raw)
    assert set(inputs.team_roster_paths) == {"Feviquick 11"}
    assert not replay.week_inputs(9, lg).team_roster_paths  # no rosters folder


LOG = Path(__file__).parent / "fixtures" / "lineup_log_cumulative.csv"


@pytest.fixture
def with_log(tmp_path, state):
    """A raw folder holding only the lineup log, and a Replay whose state is the frozen live one with every
    stored lineup but GW5's removed for the managers the log should be able to restore."""
    raw = tmp_path / "raw"
    (raw / "gw09").mkdir(parents=True)
    shutil.copy(LOG, raw / "gw09" / "lineup_log_cumulative.csv")
    result = replay.Replay(copy.deepcopy(state), replayed=[f"GW{n}" for n in range(1, 10)])
    return raw, result


def test_the_lineup_log_with_the_most_rows_is_the_one_used(tmp_path):
    (tmp_path / "gw08").mkdir()
    (tmp_path / "gw09").mkdir()
    (tmp_path / "gw08" / "lineup_log_cumulative.csv").write_text("a\nb\n", encoding="utf-8")
    (tmp_path / "gw09" / "lineup_log_cumulativeb.csv").write_text("a\nb\nc\n", encoding="utf-8")
    assert replay.find_lineup_log(tmp_path).name == "lineup_log_cumulativeb.csv"
    assert replay.find_lineup_log(tmp_path / "nowhere") is None


def test_rebuilt_lineups_replace_stored_ones_that_miss_the_official_score(with_log, lg):
    raw, result = with_log
    stored_gw7 = copy.deepcopy(result.state["starting_xi"]["GW7"])
    replay.fill_lineups_from_log(result, lg, raw, replay.API_DIR)
    assert {"GW5", "GW6", "GW7", "GW9"} <= set(result.rebuilt_lineups)  # the stale pulls
    assert "GW8" not in result.rebuilt_lineups  # the end-of-week pull already reproduces the score
    assert result.state["starting_xi"]["GW7"] != stored_gw7
    for label, managers in result.rebuilt_lineups.items():
        for mgr in managers:
            assert len(result.state["starting_xi"][label][mgr]) == 11


def test_a_week_with_no_stored_lineup_is_filled_from_the_log(with_log, lg):
    raw, result = with_log
    del result.state["starting_xi"]["GW3"]
    del result.state["team_rosters"]["GW3"]
    replay.fill_lineups_from_log(result, lg, raw, replay.API_DIR)
    assert len(result.state["starting_xi"]["GW3"]) == len(lg.managers)
    assert result.rebuilt_lineups["GW3"] and "GW3" not in result.lineup_gaps


def test_without_the_log_or_a_pull_nothing_changes(with_log, lg, tmp_path):
    raw, result = with_log
    before = copy.deepcopy(result.state)
    replay.fill_lineups_from_log(result, lg, tmp_path / "empty", replay.API_DIR)
    replay.fill_lineups_from_log(result, lg, raw, tmp_path / "no_api")
    assert result.state == before and not result.rebuilt_lineups


def test_lineup_agreement_counts_the_starters_that_differ(state):
    other = copy.deepcopy(state)
    mgr = next(iter(other["starting_xi"]["GW2"]))
    other["starting_xi"]["GW2"][mgr][0] = "swapped-in"
    assert replay.lineup_agreement(other, state, ["GW2", "GW3"]) == {"GW2": 1, "GW3": 0}
    assert replay.lineup_agreement({}, state, ["GW2"]) == {}


def test_a_week_the_replay_has_no_lineup_for_is_a_difference(state):
    other = copy.deepcopy(state)
    other["starting_xi"].pop("GW4")
    assert "starting_xi GW4: missing in replay" in replay.compare(other, state, ["GW4"])
    other = copy.deepcopy(state)
    other["starting_xi"]["GW4"] = {m: ["x"] for m in other["starting_xi"]["GW4"]}
    assert replay.compare(other, state, ["GW4"]) == []  # lineups differ player for player: measured, not failed


def test_improve_lineups_corrects_a_stored_state_and_reports_the_gap_it_closed(with_log, lg):
    raw, result = with_log
    state = result.state
    fix = replay.improve_lineups(state, lg, raw)
    assert set(fix.adopted) >= {"GW5", "GW7", "GW9"} and "GW8" not in fix.adopted
    for label in ("GW5", "GW7", "GW9"):
        assert fix.after[label] < fix.before[label] / 2  # far closer to the official score
    assert fix.after["GW8"] == fix.before["GW8"]
    assert state["bench_watch"]  # recounted from the corrected lineups


def test_improve_lineups_without_a_log_changes_nothing(with_log, lg, tmp_path):
    _, result = with_log
    before = copy.deepcopy(result.state)
    fix = replay.improve_lineups(result.state, lg, tmp_path / "no_raw")
    assert fix.adopted == {} and fix.before == fix.after and result.state == before


def test_weeks_the_league_declares_never_exported_are_stepped_over(raw, lg):
    """GW1 and then GW4: GW2 and GW3 have no folder because no export of them exists (ADR 0009)."""
    shutil.copytree(raw / "gw01", raw / "gw04")
    _week_on(raw / "gw04", 1)
    declared = dataclasses.replace(lg, skipped_gameweeks=(2, 3))
    result = replay.replay(declared, raw_dir=raw, through=4)
    assert result.replayed == ["GW1", "GW4"] and result.stopped_at is None
    assert result.state["meta"]["elapsed_gw"] == 4


def test_a_missing_week_nobody_declared_still_stops_the_replay(raw, lg):
    shutil.copytree(raw / "gw01", raw / "gw04")
    result = replay.replay(lg, raw_dir=raw, through=4)
    assert result.replayed == ["GW1"] and result.stopped_at == "GW2"


def test_a_final_lineup_pull_comes_with_the_logs_autosub_rows_for_its_week(lg, tmp_path):
    raw_dir, api_dir = tmp_path / "raw", tmp_path / "api"
    shutil.copytree(RAW_SEASON / "gw09", raw_dir / "gw09")
    api_dir.mkdir()
    (api_dir / "final_rosters_gw9_2026-12-04.json").write_text('{"period": 9, "rosters": {}}', encoding="utf-8")
    header = '"Player","Team","Position","Team","From","To","Date (CET)","Gameweek"\n'
    (raw_dir / "gw09" / "lineup_log_cumulative.csv").write_text(
        header
        + '"A","ARS","M","Emperors United","Active","Bench","Tue Nov 3, 2026, 5:22AM","9"\n'
        + '"B","ARS","M","Emperors United","Bench","Active","Sat Oct 31, 2026, 2:55PM","9"\n',
        encoding="utf-8",
    )
    inputs = replay.week_inputs(9, lg, raw_dir, api_dir)
    assert inputs.api_final_rosters_file == "final_rosters_gw9_2026-12-04.json"
    assert [r.player for r in inputs.lineup_batch["Emperors United"]] == ["A"]  # the manager's own edit is not batch
    assert replay.week_inputs(9, lg, raw_dir, tmp_path / "none").lineup_batch == {}  # no final pull, no batch


# ---- checkpoints: a run folds only the weeks whose inputs changed ----


@pytest.fixture
def three_weeks(tmp_path):
    """Three replayable weeks (the fixture's GW9 export as GW1-GW3), with a game more for everybody each week."""
    d = tmp_path / "raw3"
    for n in (1, 2, 3):
        shutil.copytree(RAW_SEASON / "gw09", d / f"gw{n:02d}")
        _week_on(d / f"gw{n:02d}", n)
    return d


def _same(a, b):
    import json

    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def test_a_second_run_resumes_from_the_last_checkpoint_and_matches_a_full_replay(three_weeks, lg, tmp_path):
    cp, api = tmp_path / "cp", three_weeks / "no_api"
    first = replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    assert first.resumed_from is None and first.folded == ["GW1", "GW2", "GW3"] and len(list(cp.iterdir())) == 3
    again = replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    assert again.resumed_from == "GW3" and again.folded == [] and again.replayed == ["GW1", "GW2", "GW3"]
    assert _same(again.state, replay.replay(lg, raw_dir=three_weeks, api_dir=api).state)


def test_a_new_week_folds_only_that_week(three_weeks, lg, tmp_path):
    cp, api = tmp_path / "cp", three_weeks / "no_api"
    replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    shutil.copytree(three_weeks / "gw03", three_weeks / "gw04")
    _week_on(three_weeks / "gw04", 1)
    r = replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    assert r.resumed_from == "GW3" and r.folded == ["GW4"]
    assert _same(r.state, replay.replay(lg, raw_dir=three_weeks, api_dir=api).state)


def test_a_corrected_export_refolds_its_week_and_every_later_one_and_drops_the_old_checkpoints(
    three_weeks, lg, tmp_path
):
    cp, api = tmp_path / "cp", three_weeks / "no_api"
    replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    standings = three_weeks / "gw02" / "standings.csv"
    standings.write_bytes(standings.read_bytes() + b"\n")  # a re-export, byte-different
    r = replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    assert r.resumed_from == "GW1" and r.folded == ["GW2", "GW3"] and len(list(cp.iterdir())) == 3


def test_new_ingest_code_or_fold_files_refold_the_season(three_weeks, lg, tmp_path):
    cp, api = tmp_path / "cp", three_weeks / "no_api"
    replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="s")
    r = replay.replay(lg, raw_dir=three_weeks, api_dir=api, checkpoints=cp, seed="new code")
    assert r.resumed_from is None and r.folded == ["GW1", "GW2", "GW3"] and len(list(cp.iterdir())) == 3


def test_a_weeks_fingerprint_is_its_content_not_its_path(three_weeks, lg):
    shutil.copytree(three_weeks / "gw01", three_weeks / "gw02", dirs_exist_ok=True)
    one, two = (replay.week_inputs(n, lg, three_weeks, three_weeks / "no_api") for n in (1, 2))
    assert one.of_csv != two.of_csv and replay.week_fingerprint(one) == replay.week_fingerprint(two)
    assert replay.week_fingerprint(dataclasses.replace(one, lineup_batch=[{"row": 1}])) != replay.week_fingerprint(one)


def test_a_fold_that_reads_a_file_it_did_not_declare_fails(three_weeks, lg, monkeypatch):
    from kbp import read_guard
    from kbp.paths import ROOT

    real = weekly.run_weekly_update

    def sneaky(*a, **k):
        (ROOT / "data" / "reference" / "manager_profiles_v2.json").read_bytes()
        return real(*a, **k)

    monkeypatch.setattr(weekly, "run_weekly_update", sneaky)
    with pytest.raises(read_guard.UndeclaredRead, match="the GW1 fold read files it does not declare"):
        replay.replay(lg, raw_dir=three_weeks, api_dir=three_weeks / "no_api")


@pytest.mark.parametrize(
    ("name", "final"), [("final_matchups_gw2_2026-12-04.json", True), ("matchups_gw2.json", False)]
)
def test_week_inputs_says_whether_the_matchups_are_fantraxs_final_record(lg, tmp_path, name, final):
    shutil.copy(API_DIR / "getMatchupScores_period2_2026-09-05.json", tmp_path / name)
    inputs = replay.week_inputs(2, lg, api_dir=tmp_path)
    assert inputs.api_matchups and inputs.api_matchups_file == name
    assert inputs.api_matchups_final is final
