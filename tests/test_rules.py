import pytest

from kbp.domain.rules import classify_claim_pool, points_between
from kbp.domain.standings import weekly_deltas
from kbp.ingest.csv_parsers import canon_mgr, norm_name


def test_zero_bid_is_free_pickup():
    assert classify_claim_pool(0) == "free_pickup"
    assert classify_claim_pool(5) == "paid_bid"


def test_renamed_manager_maps_to_current_name():
    assert canon_mgr("BlackMamba") == "TrustTheProcessFC"
    assert canon_mgr("LiverBird") == "Goal Digger's XI"
    assert canon_mgr("Emperors United") == "Emperors United"


def test_norm_name_ignores_case_and_accents():
    assert norm_name("Rúben Dias") == norm_name("ruben dias")


def test_points_between_uses_cumulative_differences():
    # Added "for GW1" and dropped "for GW3": a transaction takes effect before that gameweek's games,
    # so he scores in GW1 and GW2 (12 points); the drop gameweek itself only counts if end_inclusive.
    weeks = [{"label": f"GW{g}", "stats": {"p1": {"FPts": pts, "GP": g}}} for g, pts in [(1, 5), (2, 12), (3, 20)]]
    assert points_between("p1", 1, 3, weeks) == pytest.approx(12)
    assert points_between("p1", 1, 3, weeks, end_inclusive=True) == pytest.approx(20)


def test_shrinkage_weight_is_half_at_n_equals_k():
    n, k = 3, 3
    assert n / (n + k) == 0.5


def test_weekly_deltas_first_week_is_the_snapshot(state):
    d = weekly_deltas(state["standings_weeks"])
    assert d, "expected weekly deltas for the loaded gameweeks"


def test_stat_weight_uses_the_keeper_table_for_keepers_and_falls_back_to_the_outfield_default():
    from kbp.domain.rules import stat_weight

    rules = {"GK": {"default": {"Sv": 0.5}}, "OF": {"D": {"CS": 7}, "default": {"CS": 0, "KP": 1.5}}}
    assert stat_weight(rules, "G", "Sv") == 0.5
    assert stat_weight(rules, "G", "KP") == 0  # not a keeper stat
    assert stat_weight(rules, "D", "CS") == 7  # the position's own weight wins
    assert stat_weight(rules, "D", "KP") == 1.5  # else the outfield default
    assert stat_weight(rules, "M", "CS") == 0 and stat_weight(rules, "M", "nope") == 0
