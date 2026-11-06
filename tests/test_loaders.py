"""The reference and API readers analytics rely on: absent files read as empty, not as errors."""

import json

from kbp.ingest import loaders


def test_wire_snapshot_needs_both_a_roster_lock_and_a_wire_pull(tmp_path):
    assert loaders.load_wire_snapshot(tmp_path) is None
    (tmp_path / "rosters_gw9_2026-10-29.json").write_text(json.dumps({"rosters": {"t1": {"rosterItems": []}}}))
    assert loaders.load_wire_snapshot(tmp_path) is None  # no wire pull yet
    (tmp_path / "rosters_gw10_2026-11-03.json").write_text(json.dumps({"rosters": {"t2": {"rosterItems": []}}}))
    (tmp_path / "wire_status_2026-11-03.json").write_text(json.dumps({"ww": ["a", "b", "a"]}))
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
    (tmp_path / "draft26_with_history.csv").write_text("PlayerID,FPts_2425,FPts_2526\np1,120,\n")
    (tmp_path / "fair_value_with_history.csv").write_text("PlayerID,bid_2425,bid_2526\np1,30,45\n")
    fpts, bids = loaders.load_auction_history()
    assert fpts == {"p1": {"2024-25": 120.0, "2025-26": None}}
    assert bids == {"p1": {"2024-25": 30.0, "2025-26": 45.0}}
    (tmp_path / "claims_2425.csv").write_text("Type,Player,Bid\nClaim,A,5\n")
    assert loaders.load_historical_claims("claims_2425.csv") == [{"Type": "Claim", "Player": "A", "Bid": "5"}]


def test_auction_spend_sums_each_managers_bids(tmp_path):
    path = tmp_path / "rosters.csv"
    path.write_text("CurrentTeam,Bid\nEmperors United,30\nEmperors United,12\n,99\n")
    spend = loaders.load_auction_spend(path)
    assert spend == {"Emperors United": 42.0}  # a row with no team is nobody's spend
