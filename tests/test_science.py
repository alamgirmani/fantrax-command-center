"""The in-season and cross-season science behind the Manager Behaviour, Edge Lab and Auction cards."""

import importlib

import pytest

from kbp.analytics import behaviour_board, history_science, science, science_board
from kbp.ingest import loaders
from kbp.records import Manager, Pid

M1, M2 = Manager("A"), Manager("B")


def _pw(gp, pts, weeks=(1, 2, 3, 4, 5, 6)):
    pw = science.PlayerWeeks(weeks=list(weeks))
    for pid, by_week in gp.items():
        pw.gp[pid].update(by_week)
        pw.pts[pid].update(pts.get(pid, {}))
        pw.name[pid], pw.pos[pid], pw.elig[pid] = str(pid), "M", ["M"]
    return pw


# ---- the weekly table ----------------------------------------------------------------------------


def test_the_weekly_table_turns_cumulative_snapshots_into_weeks(state):
    pw = science.player_weeks(state)
    assert pw.weeks == list(range(1, 10))
    pid = next(p for p, w in pw.gp.items() if sum(w.values()) >= 9)
    last = state["player_weeks"][-1]["stats"][pid]
    assert sum(pw.gp[pid].values()) == last["GP"] and sum(pw.pts[pid].values()) == pytest.approx(last["FPts"])
    outfield = next(p for p in pw.slot if pw.pos[p] != "G")
    assert set(pw.slot[outfield][9]) == {"D", "M", "F"}  # any outfielder can be scored in any outfield slot


def test_rates_count_appearances_and_per_week_counts_blank_weeks():
    pw = _pw({Pid("p"): {1: 1, 2: 0, 3: 1}}, {Pid("p"): {1: 10.0, 2: 0.0, 3: 4.0}})
    assert pw.rate(Pid("p"), (1, 2, 3)) == (7.0, 2)
    assert pw.rate(Pid("p"), (2,)) == (None, 0.0) and pw.rate(None, (1,)) == (None, 0.0)
    assert pw.per_week(Pid("p"), (1, 2, 3, 99)) == pytest.approx(14 / 3)  # week 99 is not loaded
    assert pw.per_week(Pid("p"), (99,)) is None and pw.per_week(None, (1,)) is None


# ---- managers --------------------------------------------------------------------------------------


def _claim(mgr, gw, before, after, earlier=None, add=None, drop=None):
    return {
        "manager": mgr,
        "gw": gw,
        "player": f"{mgr}{gw}",
        "bid": 1.0,
        "before": before,
        "after": after,
        "earlier": earlier,
        "add_pw": add,
        "drop_pw": drop,
    }


def test_hot_claims_and_the_chase_index():
    claims = [
        _claim(M1, 5, 14.0, 6.0, earlier=4.0),
        _claim(M1, 6, 12.0, 4.0, earlier=5.0),
        _claim(M1, 7, 2.0, 2.0),
        _claim(M2, 5, 3.0, 6.0),
        _claim(M2, 6, None, 6.0),  # never played before the claim: not scored
    ]
    h = science.hot_hand(claims, [M1, M2])
    assert (h["hot"], h["scored"], h["before"], h["after"], h["earlier"]) == (2, 4, 13.0, 5.0, 4.5)
    assert [(r["manager"], r["chase"], r["claims"], r["sample"]) for r in h["managers"]] == [
        (M1, 5.33, 3, True),
        (M2, -3.0, 1, False),
    ]
    assert [c["gw"] for c in h["recent"]] == [6, 5]  # newest first


def test_a_manager_without_claims_sorts_last():
    h = science.hot_hand([_claim(M1, 5, 1.0, 2.0)], [M2, M1])
    assert [r["manager"] for r in h["managers"]] == [M1, M2] and h["managers"][1]["chase"] is None
    assert science.hot_hand([], [M1])["before"] is None


def test_adds_against_drops():
    claims = [_claim(M1, 5, 1, 1, add=6.0, drop=2.0), _claim(M1, 6, 1, 1, add=1.0, drop=3.0), _claim(M2, 5, 1, 1)]
    mv = science.add_vs_drop(claims, [M1, M2])
    assert (mv["moves"], mv["add"], mv["drop"], mv["gained"]) == (2, 3.5, 2.5, 0.5)
    assert mv["managers"][0] == {"manager": M1, "net": 1.0, "gained": 0.5, "moves": 2, "sample": False}
    assert mv["managers"][1]["net"] is None and mv["managers"][1]["gained"] is None


def test_claims_need_two_weeks_before_and_two_after(state):
    pw = science.player_weeks(state)
    rows = science.claims_with_history(state, pw)
    assert rows and all(3 <= r["gw"] <= 8 for r in rows)


def test_the_bid_market_prices_contested_claims_against_the_best_losing_bid():
    state = {
        "claim_pairs": [
            {"manager": M1, "addPlayer": "Jørgen X", "dt": "2026-10-01T18:30:00", "pool": "paid_bid", "bid": 30},
            {"manager": M1, "addPlayer": "Solo", "dt": "2026-10-01T18:30:00", "pool": "paid_bid", "bid": 5},
            {"manager": M2, "addPlayer": "Free", "dt": "2026-10-01T18:30:00", "pool": "free_pickup", "bid": 0},
        ],
        "failed_bids": [
            {"manager": M2, "player": "Jorgen X", "dt": "2026-10-01 18:30:00", "bid": 12},
            {"manager": M2, "player": "Jorgen X", "dt": "2026-10-01 18:30:00", "bid": 6},
            {"manager": M2, "player": "Free", "dt": "2026-10-01 18:30:00", "bid": 1},
        ],
    }
    mk = science.bid_market(state, [M1, M2])  # type: ignore[arg-type]
    assert (mk["contested"], mk["overpaid"], mk["median_over"], mk["share"]) == (1, 18, 18, 0.6)
    a, b = mk["managers"]
    assert (a["manager"], a["won"], a["overpaid"], a["lost"]) == (M1, 1, 18, 0)
    assert (b["manager"], b["won"], b["lost"], b["loss_ratio"]) == (M2, 0, 2, 0.3)
    empty = science.bid_market({"claim_pairs": [], "failed_bids": None}, [M1])  # type: ignore[arg-type]
    assert empty["share"] is None and empty["median_over"] is None


# ---- players ---------------------------------------------------------------------------------------


def test_rotation_compares_after_a_played_week_with_after_a_missed_one():
    gp = {Pid("r"): {1: 1, 2: 0, 3: 1, 4: 1, 5: 1, 6: 1, 7: 1, 8: 0}, Pid("fringe"): {1: 1}}
    pw = _pw(gp, {}, weeks=range(1, 9))
    ro = science.rotation(pw, [Pid("r"), Pid("fringe"), Pid("unknown")])
    assert (ro["after_played"], ro["after_missed"], ro["pairs"], ro["last_week"]) == (0.67, 1.0, 7, 8)
    assert [r["name"] for r in ro["absent"]] == ["r", "fringe"]  # both missed week 8; most appearances first
    empty = science.rotation(_pw({}, {}, weeks=()), [])
    assert empty["after_played"] is None and empty["last_week"] is None and empty["absent"] == []


def _dual(weeks=range(1, 7)):
    pw = _pw({Pid("dm"): dict.fromkeys(weeks, 1), Pid("mf"): dict.fromkeys(weeks, 1)}, {}, weeks=weeks)
    for w in weeks:
        pw.slot[Pid("dm")][w] = {"D": 9.0, "M": 6.0, "F": 5.0}
        pw.week_elig[Pid("dm")][w] = ["D", "M"]
        pw.slot[Pid("mf")][w] = {"D": 4.0, "M": 5.0, "F": 6.0}
        pw.week_elig[Pid("mf")][w] = ["M", "F"] if w > 1 else ["M"]  # not yet F-eligible in week 1
    pw.elig[Pid("dm")], pw.elig[Pid("mf")] = ["D", "M"], ["M", "F"]
    return pw


def test_dual_position_players_and_the_points_a_wrong_slot_cost():
    pw = _dual()
    state = {"lineup_slots": {"GW2": {M1: {"dm": "M", "mf": "F"}}, "GW3": {M1: {"dm": "D"}, M2: {"dm": "M"}}}}
    edge = science.slot_edge(state, pw, [M1, M2], [Pid("mf")])  # type: ignore[arg-type]
    assert edge["dm"] == {"n": 1, "gap": 3.0, "better": 1.0}
    assert edge["mf"] == {"n": 1, "gap": -1.0, "better": 0.0}  # week 1 does not count: not F-eligible yet
    assert edge["misslots"] == [{"manager": M1, "starts": 1, "cost": 3.0}, {"manager": M2, "starts": 1, "cost": 3.0}]
    assert [(r["name"], r["slots"]) for r in edge["yours"]] == [("mf", "M/F")]
    thin = science.slot_edge({}, _dual(range(1, 4)), [M1], [])  # type: ignore[arg-type]
    assert thin["dm"] == {"n": 0, "gap": None, "better": None} and thin["misslots"] == []


def test_the_frozen_season_reads_eligibility_week_by_week(state, lg):
    """The GW9 state predates per-week eligibility (posEligible), so its players count at their one position."""
    pw = science.player_weeks(state)
    edge = science.slot_edge(state, pw, lg.managers, list(pw.elig))
    assert edge["dm"]["n"] == edge["mf"]["n"] == 0 and edge["yours"] == []


def test_positions_profile_regulars_only():
    gp = {Pid(f"p{i}"): dict.fromkeys(range(1, 9), 1) for i in range(2)}
    pts = {Pid("p0"): dict.fromkeys(range(1, 9), 0.0), Pid("p1"): dict.fromkeys(range(1, 9), 20.0)}
    pw = _pw(gp, pts, weeks=range(1, 9))
    (m,) = science.positions(pw)
    assert (m["pos"], m["n"], m["mean"], m["blank"], m["haul"]) == ("M", 16, 10.0, 0.5, 0.5)


def test_the_current_roster_is_the_newest_snapshot():
    state = {"team_rosters": {"GW9": {M1: ["a"]}, "GW10": {M1: ["b"]}}}
    assert science.current_roster(state, M1) == ["b"]  # type: ignore[arg-type]
    assert science.current_roster({"team_rosters": {}}, M1) == []  # type: ignore[arg-type]


# ---- across seasons ----------------------------------------------------------------------------------


def test_rank_correlation_handles_ties_and_refuses_thin_data():
    assert history_science.rank_corr([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]) == 1.0
    assert history_science.rank_corr([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) == -1.0
    assert history_science.rank_corr([1, 1, 2, 3, 4], [1, 1, 2, 3, 4]) == 1.0
    assert history_science.rank_corr([1, 2, 3], [1, 2, 3]) is None
    assert history_science.rank_corr([1, 1, 1, 1, 1], [1, 2, 3, 4, 5]) is None


def test_habits_and_early_money():
    claims = [
        {"manager": M1, "gw": 2, "bid": 60.0},
        {"manager": M1, "gw": 20, "bid": 40.0},
        {"manager": M2, "gw": 3, "bid": 0},
    ]
    assert history_science.habits(claims, upto=10) == {
        M1: {"claims": 1, "paid_share": 1.0, "big": 1},
        M2: {"claims": 1, "paid_share": 0.0, "big": 0},
    }
    assert history_science.early_money(claims) == {M1: 0.6}  # M2 spent nothing


def test_past_claims_use_the_league_renames_and_skip_failed_bids():
    claims = history_science.past_claims("2425")
    assert claims and all(c["gw"] for c in claims)
    assert "BlackMamba" not in {c["manager"] for c in claims}


def test_the_traits_board_compares_seasons_through_the_same_gameweek(state, lg):
    t = history_science.traits(state, lg.managers)
    assert t["through_gw"] == 9 and t["seasons"] == ["2024-25", "2025-26", "2026-27"]
    assert [s["from"] for s in t["stability"]["paid_share"]] == ["2024-25", "2025-26"]
    assert {r["manager"] for r in t["managers"]} == set(lg.managers)


def test_pricing_splits_the_priciest_fifth_from_the_rest():
    picks = [
        {"bid": b, "pts": p, "pos": pos}
        for b, p, pos in [(100, 100, "F"), (10, 100, "D"), (5, 50, "G"), (1, 0, "M"), (2, 20, "M")]
    ]
    p = history_science.pricing(picks)
    assert (p["top"], p["rest"], p["top_cut"], p["by_pos"]["M"]) == (1.0, 0.11, 100, 0.15)
    assert history_science.pricing([]) == {}
    assert history_science.pricing(picks[:2])["r"] is None  # too few picks to correlate


def test_loyalty_finds_repeat_buys_and_the_favourite_club():
    drafts = [
        {"season": "2024-25", "manager": M1, "pid": "x", "club": "LIV", "bid": 10.0},
        {"season": "2025-26", "manager": M1, "pid": "x", "club": "LIV", "bid": 30.0},
        {"season": "2025-26", "manager": M1, "pid": "y", "club": "ARS", "bid": 10.0},
    ]
    (row, other) = history_science.loyalty(drafts, [M1, M2])
    assert row["repeat"] == {"2025-26": 0.75} and row["club"]["2025-26"] == {"club": "LIV", "share": 0.75}
    assert other == {"manager": M2, "repeat": {}, "club": {}}


def test_the_auction_board_needs_the_draft_history(state, lg, monkeypatch, tmp_path):
    assert loaders.load_drafts(tmp_path / "none.csv") == [] and loaders.load_season_fpts("0000") is None
    board = history_science.auction(state, lg.managers)
    assert board is not None and board["seasons"] == ["2024-25", "2025-26", "2026-27"]
    assert board["pricing"]["2024-25"]["top"] > board["pricing"]["2024-25"]["rest"]
    monkeypatch.setattr(history_science.loaders, "load_drafts", lambda: [])
    assert history_science.auction(state, lg.managers) is None


# ---- boards and pages ------------------------------------------------------------------------------------


def test_most_lost_to_needs_the_same_rival_twice():
    assert behaviour_board.most_lost_to([{"wonBy": "X"}, {"wonBy": "Y"}]) is None
    assert behaviour_board.most_lost_to([{"wonBy": "X"}, {"wonBy": "X"}, {}]) == ("X", 2, 2)
    assert behaviour_board.most_lost_to([{}]) is None


def test_bid_loss_lists_every_manager_once_and_is_none_without_misses(lg):
    assert behaviour_board.bid_loss({}, lg.managers, lg.user_team) is None
    misses = {M1: {"numMisses": 2, "totalBidOnMisses": 9.0, "misses": [{"wonBy": "X"}, {"wonBy": "X"}]}}
    rows = behaviour_board.bid_loss(misses, [M1, M2], M2)
    assert [(r["manager"], r["tell"]["kind"], r["is_user"]) for r in rows] == [
        (M1, "rival", False),
        (M2, "no_record", True),
    ]
    quiet = behaviour_board.bid_loss({M1: {"numMisses": 1, "totalBidOnMisses": 1.0, "misses": [{}]}}, [M1], M2)
    assert quiet[0]["tell"]["kind"] == "no_repeat"
    none = behaviour_board.bid_loss({M1: {"numMisses": 0, "totalBidOnMisses": 0.0, "misses": []}}, [M1], M2)
    assert none[0]["tell"]["kind"] == "none"


def test_the_gw9_boards(board_data, golden):
    golden("behaviour_gw9", board_data["behaviour"])
    golden("player_science_gw9", board_data["player_science"])
    golden("auction_gw9", board_data["auction"])


def test_the_behaviour_tab_without_failed_bids_says_so(season, board_data):
    page = importlib.import_module("kbp.render.tabs.behaviour")
    html = page.build_page(season, {"behaviour": {**board_data["behaviour"], "bid_loss": None}})
    assert "No failed waiver claims on record yet." in html


def test_the_auction_tab_embeds_the_simulator_when_it_is_there(season, board_data, monkeypatch, tmp_path):
    page = importlib.import_module("kbp.render.tabs.auction")
    assert "is not in this checkout" in page.build_page(season, board_data)  # the fixture has no simulator
    sim = tmp_path / "sim.html"
    sim.write_text('<html><body><p class="x">sim & co</p></body></html>', encoding="utf-8")
    monkeypatch.setattr(page, "SIMULATOR", sim)
    html = page.build_page(season, board_data)
    assert 'srcdoc="&lt;html&gt;&lt;body&gt;&lt;p class=&#34;x&#34;&gt;sim &amp; co' in html
    assert "No draft history loaded" in page.build_page(season, {"auction": None})


def test_the_science_boards_name_the_user(season):
    sci = science_board.players(season)
    assert sci["through_gw"] == 9 and sci["rotation"]["last_week"] == 9
