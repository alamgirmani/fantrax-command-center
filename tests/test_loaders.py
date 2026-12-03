"""The reference and API readers analytics rely on: absent files read as empty, not as errors."""

import json

import pytest

from kbp.ingest import loaders


def test_wire_snapshot_needs_both_a_roster_lock_and_a_wire_pull(tmp_path):
    assert loaders.load_wire_snapshot(tmp_path) is None
    (tmp_path / "rosters_gw9_2026-10-29.json").write_text(
        json.dumps({"rosters": {"t1": {"rosterItems": []}}}), encoding="utf-8"
    )
    assert loaders.load_wire_snapshot(tmp_path) is None  # no wire pull yet
    (tmp_path / "rosters_gw10_2026-11-03.json").write_text(
        json.dumps({"rosters": {"t2": {"rosterItems": []}}}), encoding="utf-8"
    )
    (tmp_path / "wire_status_2026-11-03.json").write_text(json.dumps({"ww": ["a", "b", "a"]}), encoding="utf-8")
    snap = loaders.load_wire_snapshot(tmp_path)
    assert snap is not None
    assert snap["rosters_file"] == "rosters_gw10_2026-11-03.json"  # the newest lock wins
    assert snap["ww"] == {"a", "b"} and set(snap["rosters"]) == {"t2"}


def test_missing_history_files_read_as_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(loaders, "REFERENCE", tmp_path)
    assert loaders.load_historical_claims("claims_2425.csv") == []
    assert loaders.load_auction_history() == ({}, {})


def test_auction_history_reads_each_seasons_price_and_points(tmp_path, monkeypatch):
    monkeypatch.setattr(loaders, "REFERENCE", tmp_path)
    (tmp_path / "draft26_with_history.csv").write_text("PlayerID,FPts_2425,FPts_2526\np1,120,\n", encoding="utf-8")
    (tmp_path / "fair_value_with_history.csv").write_text("PlayerID,bid_2425,bid_2526\np1,30,45\n", encoding="utf-8")
    fpts, bids = loaders.load_auction_history()
    assert fpts == {"p1": {"2024-25": 120.0, "2025-26": None}}
    assert bids == {"p1": {"2024-25": 30.0, "2025-26": 45.0}}
    (tmp_path / "claims_2425.csv").write_text("Type,Player,Bid\nClaim,A,5\n", encoding="utf-8")
    assert loaders.load_historical_claims("claims_2425.csv") == [{"Type": "Claim", "Player": "A", "Bid": "5"}]


def test_auction_spend_sums_each_managers_bids(tmp_path):
    path = tmp_path / "rosters.csv"
    path.write_text("CurrentTeam,Bid\nEmperors United,30\nEmperors United,12\n,99\n", encoding="utf-8")
    spend = loaders.load_auction_spend(path)
    assert spend == {"Emperors United": 42.0}  # a row with no team is nobody's spend


# ---- the Players export as the wire source ------------------------------------------------------------

HEADER = '"ID","Player","Team","Position","RkOv","Status","Opponent","FPts","FP/G","Ros","+/-"\n'


def _export(rows):
    """A Players export from (id, position, status) triples."""
    return HEADER + "".join(f'"*{i}*","P{i}","XXX","{pos}","1","{st}","",0,0,"0%","0%"\n' for i, pos, st in rows)


def _lock(tmp_path):
    """A roster lock where team a holds p1-p3 (p1 ACTIVE) and team b holds p4-p6."""
    items = lambda ids: [{"id": i, "position": "M", "status": "ACTIVE" if i == "p1" else "RESERVE"} for i in ids]  # noqa: E731
    teams = {"ta": {"teamName": "Alpha", "rosterItems": items(["p1", "p2", "p3"])},
             "tb": {"teamName": "Beta", "rosterItems": items(["p4", "p5", "p6"])}}  # fmt: skip
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "rosters_gw10_2026-11-03.json").write_text(json.dumps({"rosters": teams}), encoding="utf-8")
    (tmp_path / "api" / "wire_status_2026-11-03.json").write_text(json.dumps({"ww": ["old"]}), encoding="utf-8")
    (tmp_path / "players").mkdir()
    return tmp_path / "api"


def test_a_newer_players_export_sets_ownership_waivers_and_claim_days(tmp_path):
    api = _lock(tmp_path)
    (tmp_path / "players" / "players_2026-12-01.csv").write_text(
        _export(  # codes are short names for the rosters; p7 was bought by team a, p6 dropped by b
            [
                ("p1", "M", "AA"),
                ("p2", "D,M", "AA"),
                ("p7", "F", "AA"),
                ("p4", "M", "BB"),
                ("p5", "M", "BB"),
                ("w1", "D", "W <small>(Tue)</small>"),
                ("w2", "G", "W <small>(Thu)</small>"),
                ("p6", "M", "FA"),
            ]
        ),  # fmt: skip
        encoding="utf-8",
    )
    snap = loaders.load_wire_snapshot(api)
    assert snap is not None and snap["wire_file"] == "players_2026-12-01.csv"
    assert snap["rosters_file"] == "rosters_gw10_2026-11-03.json"  # the lineup still comes from the lock
    assert snap["ww"] == {"w1", "w2"} and snap["ww_clear"] == {"w1": "Tue", "w2": "Thu"}
    alpha = {i["id"]: i for i in snap["rosters"]["ta"]["rosterItems"]}
    assert set(alpha) == {"p1", "p2", "p7"} and snap["rosters"]["ta"]["teamName"] == "Alpha"
    assert alpha["p1"]["status"] == "ACTIVE" and alpha["p7"]["status"] == "RESERVE"  # a new arrival has no lineup slot
    assert alpha["p7"]["position"] == "F" and alpha["p2"]["position"] == "D"
    assert {i["id"] for i in snap["rosters"]["tb"]["rosterItems"]} == {"p4", "p5"}


def test_an_older_players_export_does_not_replace_the_wire_pull(tmp_path):
    api = _lock(tmp_path)
    (tmp_path / "players" / "players_2026-10-01.csv").write_text(_export([("p1", "M", "AA")]), encoding="utf-8")
    snap = loaders.load_wire_snapshot(api)
    assert snap is not None and snap["wire_file"] == "wire_status_2026-11-03.json" and snap["ww"] == {"old"}
    assert snap["ww_clear"] == {}


def test_a_team_code_that_matches_no_roster_is_an_error_not_a_guess(tmp_path):
    api = _lock(tmp_path)
    (tmp_path / "players" / "players_2026-12-01.csv").write_text(
        _export([("x1", "M", "ZZ"), ("x2", "M", "ZZ"), ("x3", "M", "ZZ"), ("p1", "M", "AA")]), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="cannot place team code 'ZZ'"):
        loaders.load_wire_snapshot(api)


def test_the_roster_lock_gameweek_is_read_from_the_newest_pull(tmp_path):
    assert loaders.roster_lock_gw(tmp_path) is None
    for name in ("rosters_gw9_2026-10-29.json", "rosters_gw10_2026-11-03.json", "rosters_gw8.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert loaders.roster_lock_gw(tmp_path) == 10
