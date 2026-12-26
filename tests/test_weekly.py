"""kbp weekly: the ingest entry point. A refactor once broke it silently (it called helpers that had moved);
these run it end to end on a copy of the frozen state so that cannot happen again."""

import json
import shutil
from datetime import datetime

import pytest

from kbp import weekly
from kbp.ingest import fantrax_api, lineup_log, state_io
from kbp.ingest.export_checks import ExportError
from kbp.paths import API_DIR, STATE_PATH


@pytest.fixture
def state_copy(tmp_path):
    p = tmp_path / "state.json"
    shutil.copy(STATE_PATH, p)
    return p


def test_a_run_with_no_new_files_returns_the_computed_pages_and_leaves_state_valid(state_copy):
    state, computed = weekly.run_weekly_update("GW9", state_path=state_copy)
    assert {"wavierPace", "costPointsList", "waiverValueFinder"} <= set(computed)
    assert state_io.load_state(json_path=state_copy)["meta"]["elapsed_gw"] == state["meta"]["elapsed_gw"]


def test_rerunning_is_idempotent(state_copy):
    first, _ = weekly.run_weekly_update("GW9", state_path=state_copy)
    second, _ = weekly.run_weekly_update("GW9", state_path=state_copy)
    assert len(second["claim_pairs"]) == len(first["claim_pairs"])
    assert second["meta"]["weeks_loaded"] == first["meta"]["weeks_loaded"]


def test_api_rosters_become_the_starting_xi_and_a_report_per_manager(state_copy, lg):
    obj = json.loads((API_DIR / "rosters_gw10_2026-11-03.json").read_text(encoding="utf-8"))
    rosters = fantrax_api.parse_api_team_rosters(obj, lg.team_ids)
    state, computed = weekly.run_weekly_update("GW10", weekly.WeekInputs(api_rosters=rosters), state_path=state_copy)
    assert set(computed["startingXiReports"]) == set(rosters)
    assert "GW10" in state["team_rosters"]
    assert "GW10" not in state["meta"]["weeks_loaded"]  # a roster lock alone is not a data week


def test_a_corrupt_state_file_is_refused_rather_than_overwritten(state_copy):
    state_copy.write_text("{}", encoding="utf-8")
    with pytest.raises(Exception):  # noqa: B017 - any StateError/ValidationError is acceptable
        weekly.run_weekly_update("GW9", state_path=state_copy)
    assert state_copy.read_text(encoding="utf-8") == "{}"


# ---- ingesting the raw exports themselves (GW9 files, from an empty state) ----

from kbp.paths import RAW_SEASON  # noqa: E402

GW9 = RAW_SEASON / "gw09"


@pytest.fixture
def ingested(tmp_path):
    path = tmp_path / "fresh.json"
    state, computed = weekly.run_weekly_update(
        "GW9",
        weekly.WeekInputs(
            of_csv=GW9 / "outfield.csv",
            gk_csv=GW9 / "goalkeepers.csv",
            claims_csv=GW9 / "claims_cumulative.csv",
            standings_csv=GW9 / "standings_detailed.csv",
            matchups_csv=GW9 / "standings.csv",
            trades_csv=GW9 / "trades_cumulative.csv",
        ),
        state_path=path,
    )
    return state, computed, path


def test_the_gw9_exports_rebuild_the_stored_week_claims_and_standings(ingested, state):
    fresh, _, _ = ingested
    assert fresh["player_weeks"][-1]["stats"] == state["player_weeks"][-1]["stats"]
    key = lambda p: (p["manager"], p["addPlayer"], p["dropPlayer"], p["gw"])  # noqa: E731
    assert sorted(map(key, fresh["claim_pairs"])) == sorted(map(key, state["claim_pairs"]))
    assert fresh["standings_weeks"][-1]["standings"] == state["standings_weeks"][-1]["standings"]
    assert sorted((f["player"], f["manager"], f["dt"]) for f in fresh["failed_bids"]) == sorted(
        (f["player"], f["manager"], f["dt"]) for f in state["failed_bids"]
    )
    assert len(fresh["trade_events"]) == len(state["trade_events"])


def test_a_data_week_is_recorded_once_and_the_saved_state_validates(ingested):
    fresh, _, path = ingested
    assert fresh["meta"]["weeks_loaded"] == ["GW9"] and fresh["meta"]["elapsed_gw"] == 9
    assert state_io.load_state(json_path=path)["meta"] == fresh["meta"]


def test_matchup_csv_adds_the_gameweeks_it_carries(ingested, state):
    fresh, _, _ = ingested
    for gw in fresh["matchups"]:
        assert [(m["away"], m["home"]) for m in fresh["matchups"][gw]] == [
            (m["away"], m["home"]) for m in state["matchups"][gw]
        ]


def test_reingesting_the_same_gameweek_replaces_rather_than_duplicates(ingested):
    fresh, _, path = ingested
    again, _ = weekly.run_weekly_update(
        "GW9", weekly.WeekInputs(of_csv=GW9 / "outfield.csv", gk_csv=GW9 / "goalkeepers.csv"), state_path=path
    )
    assert [w["label"] for w in again["player_weeks"]] == ["GW9"]
    assert again["meta"]["weeks_loaded"] == ["GW9"]


def test_typed_starting_xi_matches_names_and_reports_the_ones_it_cannot(ingested, caplog):
    fresh, _, path = ingested
    real = next(iter(fresh["player_weeks"][-1]["stats"].values()))["name"]
    state, computed = weekly.run_weekly_update(
        "GW9", weekly.WeekInputs(starting_xi={"Emperors United": [real, "Nobody Atall"]}), state_path=path
    )
    assert state["starting_xi_unmatched"]["GW9"]["Emperors United"] == ["Nobody Atall"]
    assert len(state["starting_xi"]["GW9"]["Emperors United"]) == 1
    assert "couldn't match" in caplog.text
    assert "Emperors United" in computed["startingXiReports"]


def test_team_roster_csv_becomes_the_starting_xi(ingested):
    from tests.test_parsers import ROSTER

    _, _, path = ingested
    roster = path.parent / "roster.csv"
    roster.write_text(ROSTER, encoding="utf-8")
    state, computed = weekly.run_weekly_update(
        "GW9", weekly.WeekInputs(team_roster_paths={"Emperors United": roster}), state_path=path
    )
    assert "Emperors United" in state["team_rosters"]["GW9"] and "Emperors United" in computed["startingXiReports"]


@pytest.mark.parametrize("kind", ["claims", "trades", "standings"])
def test_a_file_that_is_not_its_export_is_refused_and_leaves_the_state_alone(ingested, kind):
    _, _, path = ingested
    before = path.read_bytes()
    bad = path.parent / "bad.csv"
    bad.write_text("<!DOCTYPE html><html><body>Sign in, please</body></html>", encoding="utf-8")
    with pytest.raises(ExportError, match=f"bad.csv is not a .*{kind} export"):
        weekly.run_weekly_update("GW9", weekly.WeekInputs(**{f"{kind}_csv": bad}), state_path=path)
    assert path.read_bytes() == before


def test_a_claims_file_with_nothing_new_is_told_of(ingested, caplog):
    _, _, path = ingested
    again = weekly.WeekInputs(claims_csv=GW9 / "claims_cumulative.csv")
    weekly.run_weekly_update("GW9", again, state_path=path)
    assert "no claim the week before did not" not in caplog.text  # the same week again
    weekly.run_weekly_update("GW10", again, state_path=path)
    assert "GW10: claims_cumulative.csv has no claim the week before did not" in caplog.text


def test_a_restated_earlier_week_never_overwrites_the_one_already_stored(ingested, lg):
    """Fantrax's season-to-date export restates the previous gameweek, sometimes a point off what the standings
    were built on. Only the run's own gameweek is replaced; earlier ones are filled in only when missing."""
    fresh, _, path = ingested
    gws = sorted(fresh["matchups"], key=lambda g: int(g[2:]))
    own, earlier = gws[-1], gws[0]
    fresh["matchups"][earlier][0]["awayFPts"] = 1234.5
    fresh["matchups"][own][0]["awayFPts"] = -1.0
    del fresh["matchups"][gws[1]]
    weekly._ingest_matchups(fresh, own, weekly.WeekInputs(matchups_csv=GW9 / "standings.csv"), lg)
    assert fresh["matchups"][earlier][0]["awayFPts"] == 1234.5  # kept
    assert fresh["matchups"][own][0]["awayFPts"] != -1.0  # replaced
    assert gws[1] in fresh["matchups"]  # filled in


def test_the_coming_gameweeks_zero_zero_block_is_not_stored(ingested, lg, tmp_path):
    """Regression: from GW13 the standings export also lists the next gameweek's fixtures at 0-0. Stored, it read as
    a played week of draws (Next Opponent's "last meeting" showed the coming game as 0-0)."""
    fresh, _, _path = ingested
    text = (GW9 / "standings.csv").read_text(encoding="utf-8")
    coming = '"Gameweek 10"\n"Away","FPts","Home","FPts"\n"Feviquick 11","0","Emperors United","0"\n\n'
    first_block = text.index('"Gameweek ')
    export = tmp_path / "standings.csv"
    export.write_text(text[:first_block] + coming + text[first_block:], encoding="utf-8")
    weekly._ingest_matchups(fresh, "GW9", weekly.WeekInputs(matchups_csv=export), lg)
    assert "GW10" not in fresh["matchups"] and "GW9" in fresh["matchups"]


def test_a_matchup_score_that_disagrees_with_the_standings_is_corrected_and_logged(state_copy, caplog):
    stored = json.loads(state_copy.read_text(encoding="utf-8"))
    stored["matchups"]["GW4"][0]["awayFPts"] += 3
    state_copy.write_text(json.dumps(stored), encoding="utf-8")
    with caplog.at_level("WARNING", logger="kbp.weekly"):
        fixed, _ = weekly.run_weekly_update("GW9", state_path=state_copy)
    assert fixed["matchups"]["GW4"][0]["awayFPts"] == stored["matchups"]["GW4"][0]["awayFPts"] - 3
    assert any("reconciled with standings" in r.getMessage() for r in caplog.records)


def test_bench_watch_is_recounted_from_the_stored_lineups(lg, state):
    import copy

    from kbp.domain import players as dplayers

    fresh = copy.deepcopy(state)
    fresh["bench_watch"] = {"Someone": {"x": {"name": "stale", "pos": "M", "weeksFlagged": 9, "gws": []}}}
    index = dplayers.with_live_players(state_io.build_players_index(lg), fresh["player_weeks"])
    weekly.rebuild_bench_watch(fresh, index)
    assert "Someone" not in fresh["bench_watch"]
    flagged = [e for m in fresh["bench_watch"].values() for e in m.values()]
    assert all(e["weeksFlagged"] == len(e["gws"]) >= 1 for e in flagged)


def test_a_final_lineup_with_its_autosub_batch_undone_beats_the_pre_week_pull(state_copy, lg):
    """Fantrax's lineup after the gameweek has the autosubs in it; the batch's rows in the lineup log take them out,
    and what is left is the XI the manager set, stored with the slot each player filled."""
    obj = json.loads((API_DIR / "rosters_gw10_2026-11-03.json").read_text(encoding="utf-8"))
    rosters = fantrax_api.parse_api_team_rosters(obj, lg.team_ids)
    mgr, items = next(iter(rosters.items()))
    index = state_io.build_players_index(lg)
    out = next(i for i in items if i["status"] == "ACTIVE" and i["playerId"] in index)
    into = next(i for i in items if i["status"] == "RESERVE" and i["playerId"] in index)
    final = {
        **rosters,
        mgr: [{**i, "status": "RESERVE" if i is out else "ACTIVE" if i is into else i["status"]} for i in items],
    }
    at = datetime(2026, 11, 10, 5, 0)
    batch = [
        lineup_log.LogRow(
            mgr,
            index[out["playerId"]]["name"],
            index[out["playerId"]]["team"],
            at,
            10,
            ("Active", None),
            ("Bench", None),
        ),
        lineup_log.LogRow(
            mgr,
            index[into["playerId"]]["name"],
            index[into["playerId"]]["team"],
            at,
            10,
            ("Bench", "M"),
            ("Active", None),
        ),
    ]
    inputs = weekly.WeekInputs(
        api_rosters={mgr: []},  # a pull is there too, and loses
        api_final_rosters=final,
        api_final_rosters_file="final_rosters_gw10.json",
        lineup_batch={mgr: batch},
    )
    state, _ = weekly.run_weekly_update("GW10", inputs, state_path=state_copy)
    xi = set(state["starting_xi"]["GW10"][mgr])
    assert out["playerId"] in xi and into["playerId"] not in xi and len(xi) == 11
    assert state["lineup_slots"]["GW10"][mgr][into["playerId"]] == "M"
    assert state["provenance"]["lineups"]["GW10"][mgr] == {"kind": "api_final", "file": "final_rosters_gw10.json"}


def test_fantraxs_final_record_of_a_week_is_never_overridden(ingested, lg):
    """A final_matchups pull is taken once stat corrections stopped counting, so it is the official score (ADR 0013).
    Neither the export's restated block nor the standings' week-on-week change may replace it: a standings snapshot
    taken before GW3's corrections landed moved up to three points into GW4."""
    fresh, _, _path = ingested
    official = [{**r, "awayFPts": r["awayFPts"] + 1.0} for r in fresh["matchups"]["GW9"]]
    inputs = weekly.WeekInputs(
        api_matchups=official,
        api_matchups_file="final_matchups_gw9.json",
        api_matchups_final=True,
        matchups_csv=GW9 / "standings.csv",
    )
    weekly._ingest_matchups(fresh, "GW9", inputs, lg)
    assert fresh["provenance"]["matchups"]["GW9"]["kind"] == "api_final"
    assert not [n for n in state_io.reconcile_matchups_with_standings(fresh) if n.startswith("GW9 ")]
    assert [r["awayFPts"] for r in fresh["matchups"]["GW9"]] == [r["awayFPts"] for r in official]
