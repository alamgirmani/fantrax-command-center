import pytest

from kbp import invariants as inv


@pytest.mark.parametrize("check", inv.ALL, ids=lambda f: f.__name__)
def test_invariant_holds_on_gw9(check, state):
    assert check(state) == []


def test_matchup_tie_out_catches_a_wrong_score(mutable_state):
    mutable_state["matchups"]["GW1"][0]["awayFPts"] += 5
    assert inv.matchups_tie_to_standings(mutable_state)


def test_pool_check_catches_inconsistent_bid(mutable_state):
    mutable_state["claim_pairs"][0]["bid"] = 0 if mutable_state["claim_pairs"][0]["pool"] == "paid_bid" else 7
    assert inv.every_claim_has_a_pool(mutable_state)


def test_gp_check_catches_a_decrease(mutable_state):
    pid = next(iter(mutable_state["player_weeks"][-1]["stats"]))
    mutable_state["player_weeks"][-1]["stats"][pid]["GP"] = -1
    assert inv.games_played_never_decrease(mutable_state)
