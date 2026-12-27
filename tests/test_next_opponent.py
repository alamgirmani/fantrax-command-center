"""The scouting report on the next opponent: the pieces on hand-built data, then the board on the GW9 fixture."""

import importlib
import types

import pytest

from kbp.analytics import before_lock, wire_board
from kbp.analytics import next_opponent as no
from kbp.domain import schedule
from tests.page_text import flowing

ME, OPP = "Emperors United", "Sutta_Vada_London"


def _matchup(gw, away, home, af, hf):
    return {"gw": gw, "away": away, "home": home, "awayFPts": af, "homeFPts": hf, "awayResult": "W", "homeResult": "L"}


SCORES = {
    "GW1": {ME: 100.0, OPP: 80.0, "C": 90.0},
    "GW2": {ME: 80.0, OPP: 120.0, "C": 90.0},
    "GW3": {ME: 90.0, OPP: 100.0, "C": 110.0},
}


def test_the_scores_and_meetings_are_read():
    # scoreboard reads level spread form and place
    s = no.scoreboard(SCORES, ME)
    assert s["weeks"] == 3 and s["average"] == 90.0 and s["spread"] == 10.0
    assert s["best"] == {"gw": "GW1", "pts": 100.0} and s["worst"] == {"gw": "GW2", "pts": 80.0}
    assert s["last3"] == 90.0 and s["recent"] == 90.0 and s["place_by_average"] == 3  # OPP 100, C 96.7, ME 90
    assert [w["pts"] for w in s["series"]] == [100.0, 80.0, 90.0]
    assert no.scoreboard({"GW1": {ME: 5.0}}, ME)["spread"] is None  # one week has no spread

    # meetings lists only games between the two
    m = {
        "GW1": [_matchup("GW1", ME, OPP, 100.0, 80.0), _matchup("GW1", "C", "D", 1.0, 2.0)],
        "GW2": [_matchup("GW2", OPP, ME, 90.0, 90.0)],
        "GW3": [_matchup("GW3", ME, "C", 1.0, 2.0)],
    }
    assert no.meetings(m, ME, OPP) == [
        {"gw": "GW1", "mine": 100.0, "theirs": 80.0, "result": "W"},
        {"gw": "GW2", "mine": 90.0, "theirs": 90.0, "result": "D"},
    ]

    # history odds follow the gap and the spread
    even = {"average": 90.0, "spread": 20.0}
    assert no.history_odds(even, even) == pytest.approx(0.5)
    assert no.history_odds({"average": 100.0, "spread": 20.0}, even) > 0.6
    assert no.history_odds({"average": 80.0, "spread": 20.0}, even) < 0.4
    assert (
        no.history_odds({"average": 95.0, "spread": 0.0}, {"average": 90.0, "spread": 0.0}) == 0.5
    )  # no spread: no odds

    # fixture reads only a coming fixture
    assert no._fixture({"Opponent": "@BOU Wed 9:15PM"}) == {"venue": "A", "club": "BOU", "day": "Wed"}
    assert no._fixture({"Opponent": "FUL Thu 9:00PM"}) == {"venue": "H", "club": "FUL", "day": "Thu"}
    assert no._fixture({"Opponent": "BRF 0<br/>@BHA 2 F"}) is None  # a played result is not a fixture
    assert no._fixture(None) is None


def _p(pid, pos, exp, mean=None, p=0.9, **extra):
    return {
        "pid": pid,
        "name": pid.upper(),
        "pos": pos,
        "exp": exp,
        "mean": mean or exp,
        "p_play": p,
        "risky": p < 0.75,
        **extra,
    }


def test_the_level_and_the_xi_add_up():
    # xi view orders by line and totals by line
    players = [
        _p("m1", "M", 7.0),
        _p("g1", "G", 6.0),
        _p("d1", "D", 8.0),
        _p("d2", "D", 5.0, p=0.5),
        _p("f1", "F", 4.0),
    ]
    v = no.xi_view(players, [0, 1, 2, 3, 4])
    assert v["players"] == ["g1", "d1", "d2", "m1", "f1"] and v["total"] == 30.0
    assert v["lines"] == {"G": 6.0, "D": 13.0, "M": 7.0, "F": 4.0} and v["risks"] == ["d2"]

    # what teams score beyond their best xis is one number for all of them, and touches no player
    def squad(exp):  # a legal squad of eleven
        return [_p(f"{pos}{i}", pos, exp) for pos, n in (("G", 1), ("D", 5), ("M", 5)) for i in range(n)]

    assert no.league_extra({"A": squad(6.0), "B": squad(7.0)}, 80.0) == pytest.approx(80.0 - (66.0 + 77.0) / 2)
    assert no.league_extra({}, 77.0) == 0.0


STATE = {
    "claim_pairs": [
        {"manager": OPP, "pool": "free_pickup", "bid": 0.0, "dt": "2026-10-09T15:28:00"},
        {"manager": ME, "pool": "paid_bid", "bid": 10.0, "dt": "2026-11-01T12:00:00"},
        {"manager": ME, "pool": "paid_bid", "bid": 30.0, "dt": "2026-12-01T12:00:00"},
        {"manager": ME, "pool": "free_pickup", "bid": 0.0, "dt": "2026-11-20T12:00:00"},
    ],
    "failed_bids": [{"manager": ME}, {"manager": ME}, {"manager": OPP}],
    "trade_events": [{"teams": [ME, "C"]}],
    "bench_watch": {
        OPP: {
            "p1": {"name": "Kept", "weeksFlagged": 3},
            "p2": {"name": "Once", "weeksFlagged": 1},
            "p3": {"name": "Gone", "weeksFlagged": 4},
        },
    },
}


def test_behaviour_counts_moves_bids_trades_and_lineup_habits():
    mine = no.behaviour(STATE, ME, [])
    assert mine["moves"] == 3 and mine["paid"] == 2 and mine["free"] == 1 and mine["paid_average"] == 20.0
    assert mine["paid_max"] == 30.0 and mine["failed_bids"] == 2 and mine["trades"] == 1
    assert mine["last_move"] == "2026-12-01T12:00:00" and mine["bench_flags"] == 0
    theirs = no.behaviour(STATE, OPP, ["p1", "p2"])  # p3 has left the roster
    assert theirs["moves"] == 1 and theirs["paid_average"] is None and theirs["paid_max"] is None
    assert theirs["bench_flags"] == 8 and theirs["repeat_benched"] == ["Kept"] and theirs["trades"] == 0


def _side(name, xi_pids, exp):
    players = [{"pid": p, "name": p.upper(), "exp": e} for p, e in zip(xi_pids, exp, strict=True)]
    return {"manager": name, "players": players, "xi": {"players": xi_pids, "total": sum(exp)}}


def test_reads_lead_with_what_the_data_supports_and_say_nothing_else():
    opp = _side(OPP, ["x", "y", "z"], [10, 6, 4])
    quiet = {"opponent": {"moves": 20, "repeat_benched": [], "last_move": None}, "league": {"median_moves": 21}}
    assert [r["kind"] for r in no.reads(opp, quiet)] == ["concentration"]
    loud = {
        "opponent": {"moves": 1, "repeat_benched": ["Kept"], "last_move": "2026-10-09T15"},
        "league": {"median_moves": 21},
    }
    reads = {r["kind"]: r for r in no.reads(opp, loud)}
    assert set(reads) == {"passive", "bench_blind", "concentration"}
    assert reads["concentration"]["names"] == ["X", "Y"] and reads["concentration"]["share"] == 0.8


# ---- the board on the GW9 fixture ----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def reports(season):
    return no.board(season)


@pytest.fixture(scope="module")
def report(reports, season):
    return reports[season.league.user_team]


def test_every_manager_gets_the_same_game_from_their_own_side(reports, season):
    assert list(reports) == list(season.league.managers)
    for m, r in reports.items():
        other = reports[r["opponent"]["manager"]]
        assert r["me"]["manager"] == m and other["opponent"] == r["me"] and other["me"] == r["opponent"]
        assert r["odds"]["history"] + other["odds"]["history"] == pytest.approx(1.0, abs=1e-3)
        assert r["odds"]["player_model"] + other["odds"]["player_model"] == pytest.approx(1.0, abs=0.03)  # simulated


def test_a_manager_who_cannot_fill_an_eleven_waits_and_the_others_do_not(season, monkeypatch):
    short, real = season.league.managers[0], no.projected_squads

    def without(*given):
        squads, players, *rest = real(*given)
        return squads, {**players, short: []}, *rest

    monkeypatch.setattr(no, "projected_squads", without)
    told = no.board(season)
    assert len(told) == len(season.league.managers) - 2 and short not in told  # nor whoever plays them
    page = importlib.import_module("kbp.render.tabs.next_opponent")
    assert page._for(short, {"next_opponent": told}).report is None


def test_the_board_is_legal_and_matches_its_golden(report, state, season, golden):
    # the board names the opponent the cycle gives
    cycle = schedule.fixture_cycle(state["matchups"])
    assert report["gw"] == "GW10" and report["me"]["manager"] == season.league.user_team
    assert report["opponent"]["manager"] == schedule.opponent(cycle, 10, season.league.user_team)

    # both best xis are legal and the odds are probabilities
    for side in ("me", "opponent"):
        xi = {p["pid"]: p for p in report[side]["players"] if p["in_xi"]}
        named = report[side]["xi"]["players"]
        assert (len(xi) == 11 and list(xi) == named) or set(xi) == set(named)
        moved = wire_board.out_of_line(list(xi.values()))
        counts = {pos: sum(moved.get(p["pid"], p["pos"]) == pos for p in xi.values()) for pos in "GDMF"}
        assert counts["G"] == 1 and counts["D"] <= 5 and counts["M"] <= 5 and counts["F"] <= 3
        assert report[side]["xi"]["total"] == pytest.approx(sum(p["exp"] for p in xi.values()), abs=0.1)
    assert 0 < report["odds"]["player_model"] < 1 and 0 < report["odds"]["history"] < 1
    assert report["lineup"]["p_win_xi"] >= report["lineup"]["p_expected"]

    # players are listed with the xi first
    flags = [p["in_xi"] for p in report["opponent"]["players"]]
    assert flags == sorted(flags, reverse=True)

    # a player's expected points are the same number here as on the wire board and in the advice before the lock
    rows = wire_board.compute(state, season.league, season.expectations)["rows"]
    for side in ("me", "opponent"):
        assert all(p["exp"] == rows[p["pid"]]["exp"] for p in report[side]["players"])
    outfield = {p["name"] for p in report["me"]["players"] if p["in_xi"] and p["pos"] != "G"}
    advised = before_lock.board(season)[season.league.user_team]["lineup"]
    assert advised is None or {p["name"] for p in advised["start"]} <= outfield

    # the gw9 board matches its golden
    golden("next_opponent_gw9", report)


def test_the_board_is_none_without_a_fixture_cycle_or_after_the_season(season):
    short = {k: v for k, v in season.state["matchups"].items() if k in ("GW1", "GW2")}
    no_cycle = types.SimpleNamespace(
        state={**season.state, "matchups": short}, league=season.league, expectations=season.expectations
    )
    assert no.board(no_cycle) is None
    over = types.SimpleNamespace(
        state={**season.state, "meta": {**season.state["meta"], "elapsed_gw": season.league.season_gws}},
        league=season.league,
        expectations=season.expectations,
    )
    assert no.board(over) is None


def test_the_tab_renders_with_and_without_a_report(report, season, board_data):
    # the tab renders both squads and each read
    html = flowing(importlib.import_module("kbp.render.tabs.next_opponent").build_page(season, board_data))
    assert 'id="tab-opponent"' in html and "Their squad" in html and "Your whole squad, bench included" in html
    assert report["opponent"]["manager"] in html and "The read on your next opponent" in html
    assert all(p["name"] in html for p in report["opponent"]["players"])

    # an opponent who leaves less on the bench than most is projected higher, not lower
    habits = {
        "weeks": 9,
        "leak": 6.0,
        "league": 14.0,
        "weight": 0.5,
        "gap": -4.0,
        "projected": 91.0,
        "p": 0.4,
        "change": -0.05,
    }
    told = {**report, "odds": {**report["odds"], "habits": habits}}
    page = importlib.import_module("kbp.render.tabs.next_opponent").build_page
    html = flowing(page(season, {**board_data, "next_opponent": {report["me"]["manager"]: told}}))
    assert "moves by +4.0 to 91.0" in html and "One of the two squads cannot fill an eleven yet" in html

    # the tab without a report says what it needs
    page = importlib.import_module("kbp.render.tabs.next_opponent").build_page
    html = page(season, {**board_data, "next_opponent": None})
    assert "Needs every pairing played once" in html and "<h2>Their squad</h2>" not in html
