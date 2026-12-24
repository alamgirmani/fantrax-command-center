"""The lineup-change log: parsing, and rebuilding who started each gameweek by walking back from a known lineup."""

import pytest

from kbp.ingest import lineup_log as ll
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.league import LEAGUE

HEADER = '"Player","Team","Position","Team","From","To","Date (CET)","Gameweek"\n'


def row(player, club, manager, was, now, when, week):
    return f'"{player}","{club}","M","{manager}","{was}","{now}","{when}","{week}"\n'


def test_log_rows_and_slots_are_read():
    # the log is read oldest first with same minute rows in the order they happened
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

    # rows that cannot be read are skipped
    # short rows are skipped
    assert ll.parse_lineup_log('"Player","Team"\n"x"\n', LEAGUE) == []

    # a row with the week column missing is skipped not an index error
    seven_columns = '"Player","ARS","M","Emperors United","Reserve","Active","Mon Sep 14, 2026, 9:00AM"\n'
    assert ll.parse_lineup_log(HEADER + seven_columns, LEAGUE) == []

    # bench is read as the reserve it replaced
    """Regression: by GW13 Fantrax's export says "Bench" where it said "Reserve", and every Bench -> Active move
    (half the log) was dropped, which broke the lineup rebuild."""
    text = HEADER + (
        row("A", "ARS", "Emperors United", "Bench", "Active", "Fri Dec 4, 2026, 1:02PM", 14)
        + row("B", "ARS", "Emperors United", "Active", "Bench", "Fri Dec 4, 2026, 1:02PM", 14)
        + row("C", "ARS", "Emperors United", "Bench, F", "Active, M", "Fri Dec 4, 2026, 1:01PM", 14)
    )
    changes = ll.parse_lineup_log(text, LEAGUE)
    assert sorted((c.player, c.was_active) for c in changes) == [("A", False), ("B", True), ("C", False)]

    # a from or to cell reads as status and slot
    assert ll._side("Bench, F") == ("Bench", "F")
    assert ll._side("Reserve") == ("Bench", None)
    assert ll._side("Active, M") == ("Active", "M")
    assert ll._side("D") == (None, "D")

    # the club is kept so two players with one name can be told apart
    changes = ll.parse_lineup_log(
        HEADER + row("Pat Smith", "CHE", "Emperors United", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3), LEAGUE
    )
    assert changes[0].club == "CHE"


def squad(roster, starters):
    return ll.Squad(frozenset(roster), frozenset(starters))


def test_a_lineup_is_anchored_on_a_full_eleven():
    # a lineup is valid with eleven starters all on the roster
    ids = [f"p{i}" for i in range(12)]
    assert squad(ids, ids[:11]).valid
    assert not squad(ids, ids[:10]).valid
    assert not squad(ids[:11], ids[:10] + ["elsewhere"]).valid

    # anchor from a roster pull
    pull = {
        "Emperors United": [
            {"playerId": "a", "pos": "M", "status": "ACTIVE"},
            {"playerId": "b", "pos": "D", "status": "RESERVE"},
        ]
    }
    got = ll.anchor_from_pull(pull)["Emperors United"]
    assert got.roster == {"a", "b"} and got.starters == {"a"}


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


def test_only_edits_of_the_week_and_manager_count(world):
    # edits for other weeks and managers are left alone
    log = ll.parse_lineup_log(
        HEADER
        + row("Player11", "ARS", "Emperors United", "Reserve", "Active", "Mon Sep 14, 2026, 9:00AM", 2)
        + row("Player0", "ARS", "Grey Wardens", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3),
        LEAGUE,
    )
    lineups = ll.rebuild(3, anchor(), log, [], [], world)
    assert lineups[2]["Emperors United"].starters == anchor()["Emperors United"].starters  # week 3 has no edits for him

    # an edit for a player no longer on the roster is ignored
    ids = [f"p{i}" for i in range(12)]
    now = squad(ids, ids[:11])
    log = ll.parse_lineup_log(
        HEADER + row("Player13", "ARS", "Emperors United", "Active", "Reserve", "Mon Sep 14, 2026, 9:00AM", 3), LEAGUE
    )
    assert ll.rebuild(3, {"Emperors United": now}, log, [], [], world)[2]["Emperors United"] == now

    # rebuild walks back one gameweek at a time
    lineups = ll.rebuild(4, anchor(), [], [], [], world)
    assert sorted(lineups) == [1, 2, 3]


def claim(add, drop, dt="2026-09-10T18:30:00", gw="3"):
    return {"manager": "Emperors United", "dt": dt, "gw": gw, "addPid": add, "dropPid": drop}


def test_a_pickup_is_undone(world):
    # a pickup is undone and the dropped player gets his slot back
    ids = [f"p{i}" for i in range(11)] + ["p12"]  # p12 was picked up for starter p3
    lineups = ll.rebuild(
        3, {"Emperors United": squad(ids, ids[:3] + ["p12"] + ids[4:11])}, [], [claim("p12", "p3")], [], world
    )
    before = lineups[2]["Emperors United"]
    assert "p12" not in before.roster and "p3" in before.roster
    assert "p3" in before.starters and "p12" not in before.starters

    # a pickup for a benched player leaves the xi alone
    ids = [f"p{i}" for i in range(11)] + ["p12"]
    lineups = ll.rebuild(3, {"Emperors United": squad(ids, ids[:11])}, [], [claim("p12", "p11x")], [], world)
    before = lineups[2]["Emperors United"]
    assert before.starters == frozenset(ids[:11]) and "p12" not in before.roster and "p11x" in before.roster

    # a pickup without a drop is just removed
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


def test_a_trade_is_undone(world):
    # a trade is undone player for player keeping the slot
    ids = [f"p{i}" for i in range(11)] + ["p13"]  # p13 (Player13) arrived for p2 (Player2), who started
    now = squad(ids, ids[:2] + ["p13"] + ids[3:11])
    before = ll.rebuild(3, {"Emperors United": now}, [], [], [trade(["Player2"], ["Player13"])], world)[2][
        "Emperors United"
    ]
    assert "p13" not in before.roster and "p2" in before.roster
    assert "p2" in before.starters

    # a trade where more came than went drops the extra player
    ids = [f"p{i}" for i in range(11)] + ["p13"]
    before = ll.rebuild(3, {"Emperors United": squad(ids, ids[:11])}, [], [], [trade([], ["Player13"])], world)[2][
        "Emperors United"
    ]
    assert "p13" not in before.roster

    # a trade asset that cannot be named is ignored
    ids = [f"p{i}" for i in range(12)]
    now = squad(ids, ids[:11])
    before = ll.rebuild(3, {"Emperors United": now}, [], [], [trade(["Nobody Known"], [])], world)[2]["Emperors United"]
    assert before == now


# ---- cases found by mutation testing (mutmut on this module): behaviour no earlier test pinned down ----


@pytest.fixture
def twins():
    """Two players called Pat Smith, one at ARS (p1) and one at CHE (p2), and ten others."""
    index = {f"x{i}": {"name": f"Other{i}", "team": "ARS"} for i in range(10)}
    index["p1"] = {"name": "Pat Smith", "team": "ARS"}
    index["p2"] = {"name": "Pat Smith", "team": "CHE"}
    return PlayerNameIndex(index)


def test_two_players_with_one_name_are_told_apart_by_club(twins):
    # an edit names the right twin by club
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

    # a trade asset names the right twin by club
    roster = [f"x{i}" for i in range(10)] + ["p1"]  # p1 (ARS) arrived in the trade for x0
    now = squad(roster, roster)
    t = trade([], [])
    t["assets"] = [
        {"type": "player", "player": "Pat Smith", "team": "ARS", "from": "Grey Wardens", "to": "Emperors United"},
        {"type": "player", "player": "Other0", "team": "ARS", "from": "Emperors United", "to": "Grey Wardens"},
    ]
    before = ll.rebuild(3, {"Emperors United": now}, [], [], [t], twins)[2]["Emperors United"]
    assert "p1" not in before.roster and "x0" in before.roster


# ---- Fantrax's autosub batch in the log ----------------------------------------------------------------------------


def batch_log():
    return HEADER + (
        row("Out", "LIV", "Building Contrect", "Active", "Bench", "Tue Oct 13, 2026, 5:17AM", 6)
        + row("In", "ARS", "Building Contrect", "Bench, F", "Active, M", "Tue Oct 13, 2026, 5:17AM", 6)
        + row("Mover", "ARS", "Feviquick 11", "D", "F", "Tue Oct 13, 2026, 5:09AM", 6)
        + row("Edit", "ARS", "Feviquick 11", "Active", "Bench", "Sat Oct 10, 2026, 3:13PM", 6)
        + row("Day", "ARS", "Feviquick 11", "Active", "Bench", "Sun Oct 25, 2026, 2:26PM", 8)  # no batch in GW8
        + '"short"\n'
    )


def test_the_autosub_batch_is_found_and_undone():
    # the batch is the weeks last minute in the small hours and rows just before it
    found = ll.batch_rows(ll.parse_log_rows(batch_log(), LEAGUE))
    assert sorted(found) == [(6, "Building Contrect"), (6, "Feviquick 11")]
    assert sorted(r.player for r in found[(6, "Building Contrect")]) == ["In", "Out"]
    assert [r.player for r in found[(6, "Feviquick 11")]] == ["Mover"]  # 8 minutes before: same run; the edit is not

    # undoing the batch gives the lineup the manager set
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
