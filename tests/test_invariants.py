from kbp import invariants as inv


def test_every_invariant_holds_on_gw9(state, lg):
    results = inv.run_all(state, lg)
    assert len(results) == 6
    assert {name: problems for name, problems in results.items() if problems} == {}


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


def test_auction_check_passes_on_the_real_draft(state, lg):
    assert inv.auction_matches_fantrax_draft(state, lg.team_ids) == []


def test_auction_check_catches_a_bid_that_disagrees(state, lg):
    from kbp.ingest import loaders

    picks = loaders.load_draft_picks(lg.team_ids)
    picks[0] = {**picks[0], "bid": 1.0}
    problems = inv.auction_matches_fantrax_draft(state, lg.team_ids, picks)
    assert len(problems) == 1 and "pick 1" in problems[0]


def test_a_missing_player_is_reported(state, lg):
    picks = [{"pick": 999, "manager": "X", "bid": 1.0, "playerId": "zzzzz"}]
    assert "not in the draft-day index" in inv.auction_matches_fantrax_draft(state, lg.team_ids, picks)[0]


def test_a_cut_before_the_index_explains_a_zero_bid(state, lg):
    """Hayden Hackney: drafted by Red Pichu1117 for $3, dropped by them in GW1, so the index lists him unbid."""
    from kbp.ingest import loaders

    picks = [p for p in loaders.load_draft_picks(lg.team_ids) if p["playerId"] == "0784p"]
    assert picks and inv.auction_matches_fantrax_draft(state, lg.team_ids, picks) == []
    state = {**state, "claim_pairs": [c for c in state["claim_pairs"] if c.get("dropPid") != "0784p"]}
    assert inv.auction_matches_fantrax_draft(state, lg.team_ids, picks)
