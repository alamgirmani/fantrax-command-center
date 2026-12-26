"""Catching up after gameweeks that were never exported (ADR 0009): the guard against undeclared gaps, a skipped
week's matchups worked out from the league table, and the analyses that need one week at a time ignoring the lumped
snapshot that follows the gap."""

import copy
import dataclasses

import pytest

from kbp import league, weekly
from kbp.analytics import edge_core, form_data, form_model, wire_board
from kbp.domain import rules, standings
from kbp.ingest import csv_parsers as csvp
from kbp.ingest import schema, state_io
from kbp.league import LEAGUE


def _lg(skipped=()):
    return dataclasses.replace(league.LEAGUE, skipped_gameweeks=tuple(skipped))


def _row(gw, away, home, af, hf):
    ar, hr = standings.matchup_results(af, hf)
    return {"gw": gw, "away": away, "home": home, "awayFPts": af, "homeFPts": hf, "awayResult": ar, "homeResult": hr}


def _known():
    """GW1 of a four-team league: A beat B and D beat C."""
    return {"GW1": [_row("GW1", "A", "B", 60.0, 50.0), _row("GW1", "C", "D", 40.0, 70.0)]}


def _table(**over):
    """The table after a GW2 nobody exported: A beat C and B beat D (both pairs mirror each other exactly)."""
    t = {
        "A": {"won": 2, "drawn": 0, "lost": 0, "pts_for": 115.0, "pts_against": 95.0},
        "B": {"won": 1, "drawn": 0, "lost": 1, "pts_for": 130.0, "pts_against": 90.0},
        "C": {"won": 0, "drawn": 0, "lost": 2, "pts_for": 85.0, "pts_against": 125.0},
        "D": {"won": 1, "drawn": 0, "lost": 1, "pts_for": 100.0, "pts_against": 120.0},
    }
    t.update(over)
    return t


# ---- deriving the one week no export covers ------------------------------------------------------------------


def test_the_missing_week_is_the_pairing_that_reproduces_the_table():
    rows = standings.derive_missing_matchups("GW2", _table(), _known())
    assert [(r["away"], r["home"], r["awayFPts"], r["homeFPts"]) for r in rows] == [
        ("A", "C", 55.0, 45.0),
        ("B", "D", 80.0, 30.0),
    ]
    assert [r["awayResult"] for r in rows] == ["W", "W"]


def test_a_missing_week_is_never_guessed():
    # a table that no pairing can produce derives nothing
    bad = _table(A={"won": 0, "drawn": 2, "lost": 0, "pts_for": 115.0, "pts_against": 95.0})
    assert standings.derive_missing_matchups("GW2", bad, _known()) is None

    # totals that do not cover the whole league derive nothing
    partial = {k: v for k, v in _table().items() if k != "D"}
    assert standings.derive_missing_matchups("GW2", partial, _known()) is None

    # an ambiguous week is not guessed
    """Every team scored and conceded the same: any pairing that fits the records is as good as any other."""
    known = {"GW1": [_row("GW1", "A", "B", 50.0, 50.0), _row("GW1", "C", "D", 50.0, 50.0)]}
    flat = {m: {"won": 0, "drawn": 2, "lost": 0, "pts_for": 100.0, "pts_against": 100.0} for m in "ABCD"}
    assert standings.derive_missing_matchups("GW2", flat, known) is None

    # a week with scores far from mirroring is refused
    skew = _table(B={"won": 1, "drawn": 0, "lost": 1, "pts_for": 130.0, "pts_against": 120.0})
    assert standings.derive_missing_matchups("GW2", skew, _known()) is None


# ---- reading the table out of the plain standings export -----------------------------------------------------

STANDINGS_CSV = """"Standings"
"Rk","Team","W","D","L","Points","Win%","FPtsF","FPtsA","Streak"
"1","Alpha","8","0","4","24",".667","1,215","994.75","3 (W)"
"2","Beta","7","1","4","22",".583","1,093.25","1,060.25","1 (L)"

"Other section"
"""


def test_the_league_table_is_read_from_the_export():
    # the league table is read with thousands separators
    table = csvp.parse_league_table(STANDINGS_CSV, LEAGUE)
    assert set(table) == {"Alpha", "Beta"}
    assert table["Alpha"] == {"won": 8, "drawn": 0, "lost": 4, "pts_for": 1215.0, "pts_against": 994.75}
    assert table["Beta"]["drawn"] == 1

    # an export without the table reads as empty
    assert csvp.parse_league_table('"Standings"\n"nothing","here"\n', LEAGUE) == {}

    # thousands commas do not read as zero
    assert csvp.to_float("1,215") == 1215.0
    assert csvp.to_float("-1,000.5") == -1000.5
    assert csvp.to_float("12,34") == 0.0  # not a thousands grouping


# ---- the guard against jumping over a week nobody declared skipped -------------------------------------------


def _state_through(*labels):
    st = state_io.build_empty_state()
    st["player_weeks"] = [{"label": x, "stats": {}} for x in labels]
    st["standings_weeks"] = [{"label": x, "standings": {}} for x in labels]
    return st


def test_only_undeclared_gaps_are_refused():
    # a first export may start anywhere
    weekly._check_no_undeclared_gap(state_io.build_empty_state(), "GW9", _lg())

    # the next gameweek is never a gap
    weekly._check_no_undeclared_gap(_state_through("GW8", "GW9"), "GW10", _lg())
    weekly._check_no_undeclared_gap(_state_through("GW9"), "GW9", _lg())  # re-ingesting a loaded week

    # jumping over undeclared weeks is refused and names them
    with pytest.raises(weekly.GapError, match="GW10, GW11"):
        weekly._check_no_undeclared_gap(_state_through("GW9"), "GW12", _lg())

    # declared skipped weeks may be jumped
    weekly._check_no_undeclared_gap(_state_through("GW9"), "GW12", _lg(skipped=(10, 11)))
    with pytest.raises(weekly.GapError, match="GW11"):
        weekly._check_no_undeclared_gap(_state_through("GW9"), "GW12", _lg(skipped=(10,)))


# ---- wiring the derivation into an ingest --------------------------------------------------------------------


def _csv(tmp_path):
    p = tmp_path / "standings.csv"
    p.write_text(
        '"Rk","Team","W","D","L","Points","Win%","FPtsF","FPtsA","Streak"\n'
        + "".join(
            f'"{i}","{m}","{t["won"]}","{t["drawn"]}","{t["lost"]}","0",".5",'
            f'"{t["pts_for"]}","{t["pts_against"]}","1 (W)"\n'
            for i, (m, t) in enumerate(_table().items(), 1)
        ),
        encoding="utf-8",
    )
    return p


def _with_gw1():
    st = state_io.build_empty_state()
    st["matchups"] = _known()
    return st


def test_a_declared_skipped_week_is_derived_and_recorded_as_derived(tmp_path, caplog):
    st = _with_gw1()
    weekly._derive_skipped_matchups(st, "GW2", _csv(tmp_path), _lg(skipped=(2,)))
    assert [r["away"] for r in st["matchups"]["GW2"]] == ["A", "B"]
    assert st["provenance"]["matchups"]["GW2"] == {"kind": "derived", "file": "standings.csv"}
    assert "derived from the league table" in caplog.text


def test_an_undeclared_missing_week_is_not_derived(tmp_path):
    st = _with_gw1()
    weekly._derive_skipped_matchups(st, "GW2", _csv(tmp_path), _lg())
    assert "GW2" not in st["matchups"]


def test_two_missing_weeks_cannot_be_derived(tmp_path, caplog):
    st = _with_gw1()
    weekly._derive_skipped_matchups(st, "GW3", _csv(tmp_path), _lg(skipped=(2, 3)))
    assert set(st["matchups"]) == {"GW1"}
    assert "not derivable" in caplog.text


def test_a_table_that_cannot_settle_the_week_leaves_it_out(tmp_path, caplog):
    st = _with_gw1()
    st["matchups"]["GW1"][0]["awayFPts"] = 1000.0  # the stored weeks no longer add up to the table
    weekly._derive_skipped_matchups(st, "GW2", _csv(tmp_path), _lg(skipped=(2,)))
    assert "GW2" not in st["matchups"]
    assert "could not be derived" in caplog.text


# ---- elapsed_gw follows the latest snapshot, not their count -------------------------------------------------


@pytest.fixture
def caught_up(state):
    """The GW9 fixture with a GW12 snapshot after it: GW10 and GW11 were never exported."""
    st = copy.deepcopy(state)
    pw, sw = copy.deepcopy(st["player_weeks"][-1]), copy.deepcopy(st["standings_weeks"][-1])
    pw["label"] = sw["label"] = "GW12"
    st["player_weeks"].append(pw)
    st["standings_weeks"].append(sw)
    st["meta"]["weeks_loaded"].append("GW12")
    st["meta"]["elapsed_gw"] = 12
    return st


def test_a_week_after_a_gap_is_never_read_as_one_gameweek(caught_up):
    # the form and edge data use only the weeks before the gap
    state = caught_up
    df = form_data.weekly_rows(state)
    assert int(df.gw.max()) == 9
    assert max(r["gw"] for r in edge_core.weekly_rows(state)) == 8  # zero-based index of GW9
    assert max(max(d) for d in edge_core.player_week_table(state).values()) == 8

    # a week covering several gameweeks is not a single week
    state = caught_up
    labels = [w["label"] for w in state["player_weeks"]]
    assert rules.week_span(state["player_weeks"], labels.index("GW12")) == 3
    assert weekly._is_single_week(state, "GW9")
    assert not weekly._is_single_week(state, "GW12")
    assert weekly._is_single_week(state, "GW20")  # not loaded: nothing to refuse

    # the wire board says how far the form model sees
    board = wire_board.compute(caught_up, _lg())
    if board is not None:  # needs the wire snapshot the repo may not carry
        assert board["last"] == 12 and board["form_through"] == 9

    # fixtures take the week just played and the one ahead
    st = caught_up
    st["player_weeks"] = st["player_weeks"][:-1]  # back to GW1-GW9, whose exports name the coming fixture
    wk = st["player_weeks"][-1]
    for d in wk["stats"].values():
        d["raw"] = {"Opponent": "BRF 0<br/>@BHA 2 F" if d["team"] in ("BHA", "BRF") else "@LIV Sat"}
    fx = form_data.fixtures(st)
    assert fx[9]["BHA"] == ("BRF", "H") and fx[9]["BRF"] == ("BHA", "A")  # the result is week 9's match
    assert fx[10].get("BHA") != ("BRF", "H")  # not carried into the next week

    # elapsed gw is the latest standings gameweek
    schema.SeasonStateModel.model_validate(caught_up)  # ten snapshots through GW12: not elapsed_gw == 10
    caught_up["meta"]["elapsed_gw"] = len(caught_up["standings_weeks"])
    with pytest.raises(ValueError, match="latest standings snapshot is GW12"):
        schema.SeasonStateModel.model_validate(caught_up)


# ---- weekly deltas and standings ignore the lumped snapshot --------------------------------------------------


def _snap(label, **fpts):
    return {"label": label, "standings": {m: {"fpts": v} for m, v in fpts.items()}}


def test_a_missing_week_is_scored_only_from_its_matchups():
    # a snapshot after a gap has no single week score
    weeks = [_snap("GW1", A=10.0), _snap("GW2", A=25.0), _snap("GW5", A=70.0)]
    assert [d["label"] for d in standings.weekly_deltas(weeks)] == ["GW1", "GW2"]

    # a missing week is scored from its matchups when no snapshots bracket it
    rows = standings._scores(_known()["GW1"])
    assert rows == {"A": 60.0, "B": 50.0, "C": 40.0, "D": 70.0}

    # a week ingested after a later one lands in gameweek order
    order = weekly._in_gameweek_order
    weeks = [{"label": "GW9"}, {"label": "GW12"}, {"label": "GW10"}, {"label": "GW11"}]
    assert [w["label"] for w in order(weeks, lambda w: w["label"])] == ["GW9", "GW10", "GW11", "GW12"]
    assert order(["GW12", "GW9", "GW10"], str) == ["GW9", "GW10", "GW12"]
    assert order(["pre", "GW2", "GW1"], str) == ["GW1", "GW2", "pre"]  # unnumbered labels last


# ---- analyses that need one week at a time stop at the gap ---------------------------------------------------


# ---- weeks that arrive late land in order ------------------------------------------------------------------------


def test_loading_the_missing_weeks_later_closes_the_gap(caught_up):
    """GW10 and GW11 snapshots slotted in before GW12 turn its three-week change back into a single week."""
    st = caught_up
    for label in ("GW10", "GW11"):
        pw = copy.deepcopy(st["player_weeks"][-2])  # the fixture's GW9 stands in for each
        pw["label"] = label
        st["player_weeks"] = weekly._in_gameweek_order([*st["player_weeks"], pw], lambda w: w["label"])
    labels = [w["label"] for w in st["player_weeks"]]
    assert labels[-4:] == ["GW9", "GW10", "GW11", "GW12"]
    assert [rules.week_span(st["player_weeks"], i) for i in range(len(labels))][-4:] == [1, 1, 1, 1]
    assert len(rules.consecutive_weeks(st["player_weeks"])) == len(labels)


# ---- the two Opponent formats an export can carry -------------------------------------------------------------


def test_an_export_names_the_fixture_before_and_after_a_week():
    # an export before a week names the coming fixture
    assert form_data._fixture("BHA", "@BOU Wed 9:15PM") == (1, "BOU", "A")
    assert form_data._fixture("BHA", "BRF Sun 3:00PM") == (1, "BRF", "H")
    assert form_data._fixture("BHA", None) == (1, None, None)

    # an export after a week shows the result from either side
    result = "BRF 0<br/>@BHA 2 F"  # away side first
    assert form_data._fixture("BHA", result) == (0, "BRF", "H")
    assert form_data._fixture("BRF", result) == (0, "BHA", "A")
    assert form_data._fixture("MCI", result) == (0, None, None)  # a club not in the match


def test_the_forecast_window_grows_with_the_season(state):
    df = form_data.weekly_rows(state)
    assert list(form_model.origins_for(df)) == list(range(3, int(df.gw.max())))
    assert form_model.origins_for(df)[0] == 3
