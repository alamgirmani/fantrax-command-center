"""Player Movement: the asset timeline's identities and ownership, and the board built on it."""

from datetime import datetime

import pytest

from kbp.analytics import claims, movement_board, timeline
from kbp.domain import rules
from kbp.ingest import csv_parsers
from kbp.paths import RAW_SEASON
from kbp.records import Manager, Pid


def test_every_player_in_the_timeline_has_a_name_and_position(season):
    """Waiver finds are not in the draft-day index; their identity must come from the live stats, not be blank."""
    nameless = [pid for pid, t in season.timeline.items() if not t["name"] or not t["pos"]]
    assert nameless == []


def test_zion_suzuki_is_identified_and_shown_as_rostered_by_his_claimer(season):
    t = season.timeline["078wl"]
    assert (t["name"], t["pos"]) == ("Zion Suzuki", "G")
    assert t["currentStatus"] == "Rostered by Feviquick 11"


def test_current_owner_comes_from_the_last_stint(season):
    for pid, t in season.timeline.items():
        last = t["stints"][-1] if t["stints"] else None
        expected = last["owner"] if last and last["ongoing"] else None
        assert t["currentOwner"] == expected, pid


def test_timeline_owner_agrees_with_the_player_index_for_indexed_players(season):
    for pid, t in season.timeline.items():
        p = season.players.get(pid)
        if p:
            assert t["currentOwner"] == (p.get("owner") if p.get("owned") else None), pid


def test_regret_list_is_sorted_and_capped(season):
    rows = movement_board.regret_list(season.timeline, limit=5)
    assert len(rows) <= 5
    assert [r["post_pts"] for r in rows] == sorted((r["post_pts"] for r in rows), reverse=True)
    assert all(r["post_pts"] > 0 for r in rows)
    assert all(r["post_pts"] == pytest.approx(r["gap_pts"] + r["next_pts"]) for r in rows)


def test_scorecard_has_every_manager_and_is_sorted_by_regret(season, lg):
    rows = movement_board.board(season)["scorecard"]
    assert sorted(r["manager"] for r in rows) == sorted(lg.managers)
    assert [r["regret_pts"] for r in rows] == sorted((r["regret_pts"] for r in rows), reverse=True)


def test_scorecard_gives_a_manager_with_no_activity_a_blank_row(lg):
    rows = movement_board.scorecard({}, {}, lg.managers)
    assert all(r["adds"] == 0 and r["drops"] == 0 and r["regret_pts"] == 0 for r in rows)


def test_cold_holds_counts_per_owner():
    watch = {"rows": [{"owner": "A"}, {"owner": "A"}, {"owner": "B"}]}
    assert movement_board.cold_holds_by_manager(watch) == {"A": 2, "B": 1}


def test_reactive_list_respects_the_limit():
    rows = [
        {"name": str(i), "pos": "M", "manager": "A", "bid": 1, "gapPts": 2.0, "droppedBy": None, "claimedGw": "3"}
        for i in range(30)
    ]
    assert len(movement_board.reactive_list(rows)) == movement_board.LIST_LIMIT


def test_board_matches_golden(season, golden):
    golden("player_movement_gw9", movement_board.board(season))


def test_points_between_is_exclusive_at_the_start_boundary(state):
    weeks = state["player_weeks"]
    pid = next(iter(weeks[-1]["stats"]))
    assert rules.points_between(pid, "1", "1", weeks) == 0.0


def test_failed_bids_carry_string_dates_so_the_state_validates():
    rows = [
        {
            "gw": "",
            "type": "Claim",
            "player": "Lost Out",
            "manager": "A",
            "bid": 5.0,
            "dt": datetime(2026, 11, 3, 18, 30),
            "__i": 0,
        },
        {"gw": "", "type": "Claim", "player": "No Date", "manager": "A", "bid": 1.0, "dt": None, "__i": 1},
    ]
    failed = claims.pair_claims(rows, {}, lambda pid: None)["failedBids"]
    assert [f["dt"] for f in failed] == ["2026-11-03 18:30:00", ""]


def _claim(gw, type_, player, run, bid=1.0):
    return {"gw": gw, "type": type_, "player": player, "manager": "A", "bid": bid, "dateRaw": run, "dt": None, "__i": 0}


def test_a_failed_bid_takes_the_gameweek_of_its_waiver_run():
    """Regression: Fantrax leaves Gameweek blank on a lost bid, so every failed bid used to be stored with gw ''."""
    tue, thu, empty = "Tue Dec 1, 2026, 6:30PM", "Thu Dec 3, 2026, 6:30PM", "Fri Dec 4, 2026, 6:30PM"
    rows = [
        _claim("13", "Claim", "Won", tue),
        _claim("", "Claim", "Lost Tuesday", tue, bid=9.0),
        _claim("14", "Claim", "Won Thursday", thu),
        _claim("", "Claim", "Lost Thursday", thu),
        _claim("", "Claim", "Lost alone", empty),  # nothing executed in this run: no gameweek to borrow
        _claim("", "Drop", "Dropped for a lost bid", tue),
    ]
    failed = claims._failed_bids(rows)
    assert [(f["player"], f["gw"]) for f in failed] == [
        ("Lost Tuesday", "13"),
        ("Lost Thursday", "14"),
        ("Lost alone", ""),
    ]


def test_a_run_whose_executed_claims_disagree_lends_no_gameweek():
    run = "Tue Dec 1, 2026, 6:30PM"
    rows = [_claim("13", "Claim", "One", run), _claim("14", "Claim", "Two", run), _claim("", "Claim", "Lost", run)]
    assert claims._failed_bids(rows)[0]["gw"] == ""


def test_every_failed_bid_in_the_frozen_claims_export_gets_a_gameweek():
    text = (RAW_SEASON / "gw09" / "claims_cumulative.csv").read_text(encoding="utf-8")
    failed = claims._failed_bids(csv_parsers.parse_claims_file(text)["rows"])
    assert failed and all(f["gw"] for f in failed)


def test_players_cut_before_gw1_still_have_their_auction_stint(season):
    """Fantrax's draft record, not the post-cut roster index, defines the auction: Malick Thiaw cost Goal Digger's
    $7 and was cut before GW1, so he starts with an auction stint that ends at the first gameweek."""
    thiaw = season.timeline["0700p"]
    first = thiaw["stints"][0]
    assert (first["type"], first["owner"], first["bid"], first["endGw"]) == ("auction", "Goal Digger's XI", 7.0, "1")
    assert not first["ongoing"]


def test_every_draft_pick_has_an_auction_stint_for_its_drafter(season):
    for pick in season.draft_picks:
        first = season.timeline[pick["playerId"]]["stints"][0]
        assert (first["type"], first["owner"], first["bid"]) == ("auction", pick["manager"], pick["bid"])


def test_without_a_draft_record_the_timeline_falls_back_to_the_index(season):
    fallback = timeline.build_asset_timeline(season.state, season.players_orig, season.players, draft_picks=[])
    assert fallback["05gcr"]["stints"][0]["type"] == "auction"  # an indexed pick is still found
    assert all(s["type"] != "auction" for s in fallback["0700p"]["stints"])  # a pre-GW1 cut is invisible to it


def test_a_free_grab_counts_the_points_of_its_own_stint_not_the_season_total():
    """Regression: Ben White, picked up twice by one manager, showed the same season total twice, and every
    pick showed points scored before the pickup (addFPts is frozen when the claim is ingested)."""
    from kbp.analytics import waivers

    mgr, pid = Manager("TrustTheProcessFC"), Pid("bw")
    pick = {"manager": mgr, "pool": "free_pickup", "addPlayer": "Ben White", "addPid": pid, "addFPts": 84.5}
    claims = [{**pick, "gw": "8"}, {**pick, "gw": "12"}]
    stints = {(pid, mgr, "8"): 30.25, (pid, mgr, "12"): 4.0}
    (row,) = waivers.free_agent_sniper_summary(claims, [mgr], stints)
    assert [(p["gw"], p["fPts"]) for p in row["picks"]] == [("8", 30.25), ("12", 4.0)]
