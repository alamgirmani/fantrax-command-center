from kbp.domain.rules import classify_claim_pool
from kbp.domain.standings import weekly_deltas


def test_claims_deltas_and_stat_weights(state):
    # zero bid is free pickup
    assert classify_claim_pool(0) == "free_pickup"
    assert classify_claim_pool(5) == "paid_bid"

    # weekly deltas first week is the snapshot
    d = weekly_deltas(state["standings_weeks"])
    assert d, "expected weekly deltas for the loaded gameweeks"

    # stat weight uses the keeper table for keepers and falls back to the outfield default
    from kbp.domain.rules import stat_weight

    rules = {"GK": {"default": {"Sv": 0.5}}, "OF": {"D": {"CS": 7}, "default": {"CS": 0, "KP": 1.5}}}
    assert stat_weight(rules, "G", "Sv") == 0.5
    assert stat_weight(rules, "G", "KP") == 0  # not a keeper stat
    assert stat_weight(rules, "D", "CS") == 7  # the position's own weight wins
    assert stat_weight(rules, "D", "KP") == 1.5  # else the outfield default
    assert stat_weight(rules, "M", "CS") == 0 and stat_weight(rules, "M", "nope") == 0
