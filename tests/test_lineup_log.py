"""The lineup-change log: parsing, and rebuilding who started each gameweek by walking back from a known lineup."""

import pytest

from kbp.ingest import lineup_log as ll
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.league import LEAGUE

HEADER = '"Player","Team","Position","Team","From","To","Date (CET)","Gameweek"\n'


def row(player, club, manager, was, now, when, week):
    return f'"{player}","{club}","M","{manager}","{was}","{now}","{when}","{week}"\n'


def test_the_log_is_read_oldest_first_with_same_minute_rows_in_the_order_they_happened():
    text = HEADER + (
        row(
            "B", "ARS", "Goal Digger’s XI", "Reserve", "Active", "Tue Nov 3, 2026, 4:54PM", 10
        )  # newest first, as exported
        + row("A", "ARS", "Goal Digger’s XI", "Active", "Reserve", "Tue Nov 3, 2026, 4:54PM", 10)
        + row(
            "A", "ARS", "Goal Digger’s XI", "F", "M", "Tue Nov 3, 2026, 4:53PM", 10
        )  # a position-slot row: not a status move
        + row("C", "CHE", "Feviquick 11", "Reserve, F", "Active, M", "Mon Nov 2, 2026, 1:05AM", 9)
    )
    changes = ll.parse_lineup_log(text, LEAGUE)
    assert [(c.player, c.week) for c in changes] == [("C", 9), ("A", 10), ("B", 10)]
    assert changes[0].manager == "Feviquick 11" and not changes[0].was_active  # "Reserve, F" is a status move
    assert changes[1].manager == "Goal Digger's XI" and changes[1].was_active  # the curly apostrophe is normalised
    assert changes[1].at.day == 3 and changes[1].at.hour == 16


def test_short_rows_are_skipped():
    assert ll.parse_lineup_log('"Player","Team"\n"x"\n', LEAGUE) == []


def squad(roster, starters):
    return ll.Squad(frozenset(roster), frozenset(starters))


def test_a_lineup_is_valid_with_eleven_starters_all_on_the_roster():
    ids = [f"p{i}" for i in range(12)]
    assert squad(ids, ids[:11]).valid
    assert not squad(ids, ids[:10]).valid
    assert not squad(ids[:11], ids[:10] + ["elsewhere"]).valid


@pytest.fixture
def world():
    """Twelve players p0..p11 named Player0.. with p0..p10 starting in gameweek 3; p11 is on the bench."""
    index = {f"p{i}": {"name": f"Player{i}", "team": "ARS"} for i in range(14)}
    return PlayerNameIndex(index)


def anchor():
    ids = [f"p{i}" for i in range(12)]
    return {"Emperors United": squad(ids, ids[:11])}


def test_an_edit_in_the_anchor_week_is_undone(world):
    log = ll.parse_lineup_log(
        HEADER
        + row("Player11", "ARS", "Emperors United", "Reserve", "Active", "Mon Sep 14, 2026, 9:00AM", 3)
        + row("Player10", "ARS", "Emperors United", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3),
        LEAGUE,
    )
    # the log is newest-first, so in the file the Active row came first: here Player11 was activated last
    lineups = ll.rebuild(
        3,
        {"Emperors United": squad([f"p{i}" for i in range(12)], [f"p{i}" for i in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11)])},
        log,
        [],
        [],
        world,
    )
    assert lineups[2]["Emperors United"].starters == frozenset(f"p{i}" for i in range(11))
    assert lineups[2]["Emperors United"].valid


def test_edits_for_other_weeks_and_managers_are_left_alone(world):
    log = ll.parse_lineup_log(
        HEADER
        + row("Player11", "ARS", "Emperors United", "Reserve", "Active", "Mon Sep 14, 2026, 9:00AM", 2)
        + row("Player0", "ARS", "Grey Wardens", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3),
        LEAGUE,
    )
    lineups = ll.rebuild(3, anchor(), log, [], [], world)
    assert lineups[2]["Emperors United"].starters == anchor()["Emperors United"].starters  # week 3 has no edits for him


def test_bench_is_read_as_the_reserve_it_replaced():
    """Regression: by GW13 Fantrax's export says "Bench" where it said "Reserve", and every Bench -> Active move
    (half the log) was dropped, which broke the lineup rebuild."""
    text = HEADER + (
        row("A", "ARS", "Emperors United", "Bench", "Active", "Fri Dec 4, 2026, 1:02PM", 14)
        + row("B", "ARS", "Emperors United", "Active", "Bench", "Fri Dec 4, 2026, 1:02PM", 14)
        + row("C", "ARS", "Emperors United", "Bench, F", "Active, M", "Fri Dec 4, 2026, 1:01PM", 14)
    )
    changes = ll.parse_lineup_log(text, LEAGUE)
    assert sorted((c.player, c.was_active) for c in changes) == [("A", False), ("B", True), ("C", False)]


def claim(add, drop, dt="2026-09-10T18:30:00", gw="3"):
    return {"manager": "Emperors United", "dt": dt, "gw": gw, "addPid": add, "dropPid": drop}


def test_a_pickup_is_undone_and_the_dropped_player_gets_his_slot_back(world):
    ids = [f"p{i}" for i in range(11)] + ["p12"]  # p12 was picked up for starter p3
    lineups = ll.rebuild(
        3, {"Emperors United": squad(ids, ids[:3] + ["p12"] + ids[4:11])}, [], [claim("p12", "p3")], [], world
    )
    before = lineups[2]["Emperors United"]
    assert "p12" not in before.roster and "p3" in before.roster
    assert "p3" in before.starters and "p12" not in before.starters


def test_a_pickup_for_a_benched_player_leaves_the_xi_alone(world):
    ids = [f"p{i}" for i in range(11)] + ["p12"]
    lineups = ll.rebuild(3, {"Emperors United": squad(ids, ids[:11])}, [], [claim("p12", "p11x")], [], world)
    before = lineups[2]["Emperors United"]
    assert before.starters == frozenset(ids[:11]) and "p12" not in before.roster and "p11x" in before.roster


def test_a_pickup_without_a_drop_is_just_removed(world):
    ids = [f"p{i}" for i in range(12)]
    lineups = ll.rebuild(3, {"Emperors United": squad(ids, ids[:11])}, [], [claim("p11", None)], [], world)
    assert "p11" not in lineups[2]["Emperors United"].roster


def trade(sent, received, week="3"):
    assets = [
        {"type": "player", "player": n, "team": "ARS", "from": "Emperors United", "to": "Grey Wardens"} for n in sent
    ]
    assets += [
        {"type": "player", "player": n, "team": "ARS", "from": "Grey Wardens", "to": "Emperors United"}
        for n in received
    ]
    assets.append({"type": "budget", "amount": 10, "from": "Grey Wardens", "to": "Emperors United"})
    return {
        "dt": "Mon Sep 14, 2026, 2:00AM",
        "gw": week,
        "teams": ["Emperors United", "Grey Wardens"],
        "assets": assets,
    }


def test_a_trade_is_undone_player_for_player_keeping_the_slot(world):
    ids = [f"p{i}" for i in range(11)] + ["p13"]  # p13 (Player13) arrived for p2 (Player2), who started
    now = squad(ids, ids[:2] + ["p13"] + ids[3:11])
    before = ll.rebuild(3, {"Emperors United": now}, [], [], [trade(["Player2"], ["Player13"])], world)[2][
        "Emperors United"
    ]
    assert "p13" not in before.roster and "p2" in before.roster
    assert "p2" in before.starters


def test_a_trade_where_more_came_than_went_drops_the_extra_player(world):
    ids = [f"p{i}" for i in range(11)] + ["p13"]
    before = ll.rebuild(3, {"Emperors United": squad(ids, ids[:11])}, [], [], [trade([], ["Player13"])], world)[2][
        "Emperors United"
    ]
    assert "p13" not in before.roster


def test_a_trade_asset_that_cannot_be_named_is_ignored(world):
    ids = [f"p{i}" for i in range(12)]
    now = squad(ids, ids[:11])
    before = ll.rebuild(3, {"Emperors United": now}, [], [], [trade(["Nobody Known"], [])], world)[2]["Emperors United"]
    assert before == now


def test_rebuild_walks_back_one_gameweek_at_a_time(world):
    lineups = ll.rebuild(4, anchor(), [], [], [], world)
    assert sorted(lineups) == [1, 2, 3]


def test_anchor_from_a_roster_pull():
    pull = {
        "Emperors United": [
            {"playerId": "a", "pos": "M", "status": "ACTIVE"},
            {"playerId": "b", "pos": "D", "status": "RESERVE"},
        ]
    }
    got = ll.anchor_from_pull(pull)["Emperors United"]
    assert got.roster == {"a", "b"} and got.starters == {"a"}


# ---- cases found by mutation testing (mutmut on this module): behaviour no earlier test pinned down ----


def test_a_row_with_the_week_column_missing_is_skipped_not_an_index_error():
    seven_columns = '"Player","ARS","M","Emperors United","Reserve","Active","Mon Sep 14, 2026, 9:00AM"\n'
    assert ll.parse_lineup_log(HEADER + seven_columns, LEAGUE) == []


def test_the_club_is_kept_so_two_players_with_one_name_can_be_told_apart():
    changes = ll.parse_lineup_log(
        HEADER + row("Pat Smith", "CHE", "Emperors United", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3), LEAGUE
    )
    assert changes[0].club == "CHE"


@pytest.fixture
def twins():
    """Two players called Pat Smith, one at ARS (p1) and one at CHE (p2), and ten others."""
    index = {f"x{i}": {"name": f"Other{i}", "team": "ARS"} for i in range(10)}
    index["p1"] = {"name": "Pat Smith", "team": "ARS"}
    index["p2"] = {"name": "Pat Smith", "team": "CHE"}
    return PlayerNameIndex(index)


def test_an_edit_names_the_right_twin_by_club(twins):
    roster = [f"x{i}" for i in range(10)] + ["p1", "p2"]
    now = squad(roster, [f"x{i}" for i in range(10)] + ["p1"])  # p1 (ARS) started
    log = ll.parse_lineup_log(
        HEADER + row("Pat Smith", "CHE", "Emperors United", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3), LEAGUE
    )
    before = ll.rebuild(3, {"Emperors United": now}, log, [], [], twins)[2]["Emperors United"]
    assert before.starters == frozenset(f"x{i}" for i in range(10)) | {
        "p1",
        "p2",
    }  # the CHE twin was benched by the edit


def test_a_trade_asset_names_the_right_twin_by_club(twins):
    roster = [f"x{i}" for i in range(10)] + ["p1"]  # p1 (ARS) arrived in the trade for x0
    now = squad(roster, roster)
    t = trade([], [])
    t["assets"] = [
        {"type": "player", "player": "Pat Smith", "team": "ARS", "from": "Grey Wardens", "to": "Emperors United"},
        {"type": "player", "player": "Other0", "team": "ARS", "from": "Emperors United", "to": "Grey Wardens"},
    ]
    before = ll.rebuild(3, {"Emperors United": now}, [], [], [t], twins)[2]["Emperors United"]
    assert "p1" not in before.roster and "x0" in before.roster


def test_an_edit_for_a_player_no_longer_on_the_roster_is_ignored(world):
    ids = [f"p{i}" for i in range(12)]
    now = squad(ids, ids[:11])
    log = ll.parse_lineup_log(
        HEADER + row("Player13", "ARS", "Emperors United", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3), LEAGUE
    )
    assert ll.rebuild(3, {"Emperors United": now}, log, [], [], world)[2]["Emperors United"] == now


# ---- Fantrax's autosub batch in the log ----------------------------------------------------------------------------


def test_a_from_or_to_cell_reads_as_status_and_slot():
    assert ll._side("Bench, F") == ("Bench", "F")
    assert ll._side("Reserve") == ("Bench", None)
    assert ll._side("Active, M") == ("Active", "M")
    assert ll._side("D") == (None, "D")


def batch_log():
    return HEADER + (
        row("Out", "LIV", "Building Contrect", "Active", "Bench", "Tue Oct 13, 2026, 5:17AM", 6)
        + row("In", "ARS", "Building Contrect", "Bench, F", "Active, M", "Tue Oct 13, 2026, 5:17AM", 6)
        + row("Mover", "ARS", "Feviquick 11", "D", "F", "Tue Oct 13, 2026, 5:09AM", 6)
        + row("Edit", "ARS", "Feviquick 11", "Active", "Bench", "Sat Oct 10, 2026, 3:13PM", 6)
        + row("Day", "ARS", "Feviquick 11", "Active", "Bench", "Sun Oct 25, 2026, 2:26PM", 8)  # no batch in GW8
        + '"short"\n'
    )


def test_the_batch_is_the_weeks_last_minute_in_the_small_hours_and_rows_just_before_it():
    found = ll.batch_rows(ll.parse_log_rows(batch_log(), LEAGUE))
    assert sorted(found) == [(6, "Building Contrect"), (6, "Feviquick 11")]
    assert sorted(r.player for r in found[(6, "Building Contrect")]) == ["In", "Out"]
    assert [r.player for r in found[(6, "Feviquick 11")]] == ["Mover"]  # 8 minutes before: same run; the edit is not


def test_undoing_the_batch_gives_the_lineup_the_manager_set():
    names = PlayerNameIndex({"o": {"name": "Out", "team": "LIV"}, "i": {"name": "In", "team": "ARS"}})
    final = [
        {"playerId": "o", "pos": "M", "status": "RESERVE"},
        {"playerId": "i", "pos": "M", "status": "ACTIVE"},
    ]
    rows = ll.batch_rows(ll.parse_log_rows(batch_log(), LEAGUE))[(6, "Building Contrect")]
    rows += [ll.LogRow("Building Contrect", "Nobody", "ARS", rows[0].at, 6, ("Active", None), ("Bench", None))]
    before = ll.before_batch(final, rows, names)
    assert before == [
        {"playerId": "o", "pos": "M", "status": "ACTIVE"},
        {"playerId": "i", "pos": "F", "status": "RESERVE"},
    ]
    assert final[1]["status"] == "ACTIVE"  # the final lineup itself is left alone
