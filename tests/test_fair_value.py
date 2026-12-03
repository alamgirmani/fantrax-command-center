"""Historical market-pricing reads in kbp.analytics.fair_value, run against small synthetic reference files."""

import pytest

from kbp.analytics import fair_value
from kbp.ingest import loaders


def _write(path, header, rows):
    path.write_text("\n".join([",".join(header), *(",".join(map(str, r)) for r in rows)]) + "\n", encoding="utf-8")


@pytest.fixture
def ref(tmp_path, monkeypatch):
    monkeypatch.setattr(loaders, "REFERENCE", tmp_path)
    return tmp_path


def test_player_key_ignores_case_accents_and_punctuation():
    assert loaders.player_key("Ødegaard, Martin") == loaders.player_key("odegaard martin")


def test_dpp_is_total_over_total_not_a_mean_of_ratios():
    rows = [{"bid": 1, "fpts": 100}, {"bid": 99, "fpts": 100}]
    assert fair_value._dpp(rows) == {"n": 2, "totalBid": 100, "totalFpts": 200, "dollarsPerPt": 0.5}
    assert fair_value._dpp([])["dollarsPerPt"] is None


def test_historical_loader_skips_missing_file_and_unreadable_rows(ref):
    assert loaders.load_historical_season_fpts("players_2425.csv") == {}
    _write(ref / "players_2425.csv", ["Player", "FPts"], [["Bukayo Saka", 300], ["Nobody", ""]])
    assert loaders.load_historical_season_fpts("players_2425.csv") == {"bukayosaka": 300.0}


def test_waiver_market_buckets_by_claim_week_and_filters_bad_rows(ref):
    _write(ref / "players_2425.csv", ["Player", "FPts"], [["A", 100], ["B", 50], ["C", 0], ["D", 80]])
    _write(
        ref / "claims_2425.csv",
        ["Type", "Player", "Bid", "Gameweek"],
        [
            ["Claim", "A", 10, 3],  # early
            ["Claim", "B", 20, 12],  # mid
            ["Claim", "C", 5, 4],  # no points -> dropped
            ["Claim", "D", 0, 4],  # no bid -> dropped
            ["Drop", "A", 10, 3],  # not a claim
            ["Claim", "A", 7, ""],  # no gameweek
            ["Claim", "A", 7, 99],  # outside every bucket
        ],
    )
    out = fair_value.historical_waiver_market_efficiency()
    assert [r["bucket"] for r in out["rows"]] == ["early (GW1-9)", "mid (GW10-25)"]
    assert out["overall"]["dollarsPerPt"] == 0.2
    assert out["byBucket"]["early (GW1-9)"]["dollarsPerPt"] == 0.1
    assert out["byBucket"]["late (GW26-38)"]["n"] == 0


def test_waiver_market_is_empty_without_reference_files(ref):
    out = fair_value.historical_waiver_market_efficiency()
    assert out["rows"] == [] and out["overall"]["n"] == 0


def test_auction_market_joins_prices_to_points_and_tiers_them(ref):
    _write(
        ref / "draft26_with_history.csv",
        ["PlayerID", "FPts_2425", "FPts_2526"],
        [["p1", 200, 250], ["p2", 100, ""], ["p3", 90, 90]],
    )
    _write(
        ref / "fair_value_with_history.csv",
        ["PlayerID", "bid_2425", "bid_2526"],
        [["p1", 80, 100], ["p2", 5, ""], ["p3", 0, ""]],
    )
    out = fair_value.historical_auction_market_efficiency()
    assert {(r["pid"], r["season"]) for r in out["rows"]} == {("p1", "2024-25"), ("p1", "2025-26"), ("p2", "2024-25")}
    assert out["byTier"]["premium ($61+)"]["n"] == 2
    assert out["byTier"]["late/cheap ($1-10)"]["totalBid"] == 5
    assert out["overall"]["n"] == 3


def test_auction_market_is_empty_without_reference_files(ref):
    assert fair_value.historical_auction_market_efficiency()["rows"] == []
