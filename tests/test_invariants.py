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


def test_checks_with_nothing_to_check_pass_quietly(mutable_state):
    mutable_state["matchups"] = {}
    assert inv.matchups_tie_to_standings(mutable_state) == []
    mutable_state["standings_weeks"] = []
    assert inv.matchups_tie_to_standings(mutable_state) == []


def test_pool_check_catches_a_claim_with_no_pool_at_all(mutable_state):
    mutable_state["claim_pairs"][0].pop("pool")
    assert any("pool None" in p for p in inv.every_claim_has_a_pool(mutable_state))


def test_goal_tie_out_catches_a_club_whose_goals_do_not_add_up(mutable_state):
    for wk in mutable_state["player_weeks"]:
        for d in wk["stats"].values():
            d["raw"] = {**(d.get("raw") or {}), "G": 9}  # every player scores 9 every week: clubs cannot tie out
    assert inv.club_goals_equal_player_goals(mutable_state, min_share=1.0)


def test_unresolved_players_in_claims_and_trades_are_named(mutable_state):
    c = mutable_state["claim_pairs"][0]
    c.update(addPid=None, addPlayer="Ghost", addTeam="XXX")
    c.update(dropPlayer="Shade", dropPid=None, dropTeam="YYY")
    problems = inv.every_logged_player_resolves_to_an_id(mutable_state)
    assert any("'Ghost' (XXX) has no id" in p for p in problems)
    assert any("'Shade' (YYY) has no id" in p for p in problems)
