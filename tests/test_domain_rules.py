"""The league rules in kbp.domain.rules, pinned with hand-computed numbers. Mutation testing (mutmut) showed that the
golden files alone left most of these rules' details unchecked: a changed key, boundary or default went unnoticed."""

import pytest

from kbp import gameweek
from kbp.analytics import players as aplayers
from kbp.domain import rules


def weeks(**cumulative):
    """player weeks GW1.. from {pid: [cumulative FPts per week]} (GP climbs by one a week)."""
    n = max(len(v) for v in cumulative.values())
    return [
        {
            "label": f"GW{g + 1}",
            "stats": {pid: {"FPts": v[g], "GP": g + 1} for pid, v in cumulative.items() if g < len(v)},
        }
        for g in range(n)
    ]


# ---- points inside a gameweek window ----

A = weeks(a=[5, 12, 20, 25])  # +5, +7, +8, +5 a week


@pytest.mark.parametrize(
    "start, end, kwargs, expected",
    [
        ("GW2", "GW4", {}, 15.0),  # exclusive both ends: through GW3 (20) minus through GW1 (5)
        ("GW2", "GW4", {"start_inclusive": True}, 8.0),  # baseline moves to GW2 (12): through GW3 (20) minus 12
        ("GW2", "GW4", {"end_inclusive": True}, 20.0),  # through GW4 (25) minus through GW1 (5)
        (None, "GW3", {}, 12.0),  # no start: from zero, through GW2
        ("GW2", None, {}, 20.0),  # no end: through the latest loaded week (25) minus through GW1 (5)
        ("GW9", "GW11", {}, 0.0),  # a window ahead of the data has produced nothing yet
        ("GW3", "GW2", {}, 0.0),  # never negative
    ],
)
def test_points_between_windows(start, end, kwargs, expected):
    assert rules.points_between("a", start, end, A, **kwargs) == expected


def test_points_between_has_nothing_to_say_without_weeks_and_zero_for_an_unknown_player():
    assert rules.points_between("a", "GW1", "GW2", []) is None
    assert rules.points_between("a", "GW1", "GW2", None) is None
    assert rules.points_between("nobody", "GW1", "GW3", A) == 0.0


def test_gameweek_labels_compare_by_number_not_by_text():
    wk = weeks(a=list(range(10, 130, 10)))  # twelve weeks, +10 each
    assert rules.points_between("a", "GW2", "GW10", wk) == 80.0  # through GW9 (90) minus through GW1 (10)


def test_points_since_acquisition_counts_from_the_week_before_the_labelled_one():
    assert rules.points_since_acquisition("a", "GW3", A) == 13.0  # latest 25 minus through GW2 (12)
    assert rules.points_since_acquisition("a", 3, A) == 13.0  # a bare number is the same gameweek
    assert rules.points_since_acquisition("a", "GW1", A) == 25.0  # acquired for the first week: everything counts
    assert rules.points_since_acquisition("a", "GW9", A) == 0.0  # acquired for a week not loaded yet: nothing so far
    assert rules.points_since_acquisition("a", None, A) == 25.0  # cannot be placed: the season total
    assert rules.points_since_acquisition("a", "GW2", []) == 0.0
    assert rules.points_since_acquisition("nobody", "GW2", A) == 0.0


def test_owner_points_use_the_acquisition_window_only_for_players_acquired_since_gw1():
    latest = A[-1]
    held_since_start = {"acquiredGw": None}
    picked_up = {"acquiredGw": "GW3"}
    assert rules.owner_points("a", held_since_start, latest, A) == 25.0
    assert rules.owner_points("a", picked_up, latest, A) == 13.0
    assert rules.owner_points("a", picked_up, latest, None) == 25.0  # no weeks to window by: the season total
    assert rules.owner_points("a", held_since_start, None, A) == 0.0
    assert rules.owner_points("nobody", held_since_start, latest, A) == 0.0


# ---- trades ----


def trade_row(player, team, pos, frm, to, date="Mon Sep 14, 2026, 2:00AM", gw="3"):
    return {"player": player, "playerTeam": team, "pos": pos, "from": frm, "to": to, "dateRaw": date, "gw": gw}


INDEX = {
    "p1": {"name": "Ann Alpha", "team": "ARS", "fairValue": 12.5},
    "p2": {"name": "Bo Beta", "team": "CHE", "fairValue": None},
}


def test_a_trade_is_one_event_per_timestamp_with_player_and_budget_assets():
    rows = [
        trade_row("Ann Alpha", "ARS", "D", "Me", "You"),
        trade_row("Bo Beta", "CHE", "M", "You", "Me"),
        trade_row("Budget Amount: $12.5", "", "", "You", "Me"),
        trade_row("Cy Gamma", "LIV", "F", "(Drop)", "Me", date="Tue Sep 15, 2026, 2:00AM", gw="4"),
        trade_row("Ann Alpha", "ARS", "D", "Me", "You", date="Wed Sep 16, 2026, 2:00AM", gw=""),
    ]
    out = rules.group_trades(rows, INDEX, lambda pid: {"p1": 30.0}.get(pid))
    first, second = out["events"]
    assert (first["dt"], first["gw"], first["teams"]) == ("Mon Sep 14, 2026, 2:00AM", "3", ["Me", "You"])
    assert first["assets"] == [
        {
            "type": "player",
            "player": "Ann Alpha",
            "team": "ARS",
            "pos": "D",
            "from": "Me",
            "to": "You",
            "fairValue": 12.5,
            "fpts": 30.0,
        },
        {
            "type": "player",
            "player": "Bo Beta",
            "team": "CHE",
            "pos": "M",
            "from": "You",
            "to": "Me",
            "fairValue": None,
            "fpts": None,
        },
        {"type": "budget", "amount": 12.5, "from": "You", "to": "Me"},
    ]
    assert second["teams"] == ["Me"]  # "(Drop)" is not a team
    assert second["assets"][0]["fairValue"] is None and second["assets"][0]["fpts"] is None  # not in the index
    assert [e["gw"] for e in out["failedEvents"]] == [""]  # no gameweek: the trade did not go through


@pytest.mark.parametrize("cell", ["budget amount: $7", "BUDGET AMOUNT 7", "Budget Amount:7"])
def test_the_budget_cell_is_recognised_in_any_case_and_with_or_without_the_colon_and_dollar_sign(cell):
    out = rules.group_trades([trade_row(cell, "", "", "You", "Me")], INDEX, lambda pid: None)
    assert out["events"][0]["assets"] == [{"type": "budget", "amount": 7.0, "from": "You", "to": "Me"}]


# ---- the starting XI after automatic substitutions ----

PLAYERS = {
    pid: {"name": pid.upper(), "pos": pos}
    for pid, pos in {"s1": "D", "s2": "D", "s3": "M,F", "b1": "D", "b2": "M"}.items()
}
PRIOR = {
    "s1": {"FPts": 10, "GP": 3},
    "s2": {"FPts": 4, "GP": 2},
    "s3": {"FPts": 1, "GP": 1},
    "b1": {"FPts": 6, "GP": 2},
}
WEEK = {
    "s1": {"FPts": 15, "GP": 4},  # +5, featured
    "s2": {"FPts": 4, "GP": 2},  # +0, did not feature: gets a cover
    "s3": {"FPts": 3, "GP": 2},  # +2
    "b1": {"FPts": 14, "GP": 3},  # +8
    "b2": {"FPts": 3, "GP": 1},  # +3
}
ROSTER = ["s1", "s2", "s3", "b1", "b2"]


def report(week=WEEK, prior=PRIOR, starters=("s1", "s2", "s3")):
    return rules.starting_xi_report("Me", ROSTER, set(starters), week, PLAYERS, prior)


def test_a_starter_who_did_not_play_is_replaced_by_the_best_like_for_like_bench_player():
    r = report()
    assert r["manager"] == "Me"
    assert [(a["starterOut"]["pid"], a["benchIn"]["pid"]) for a in r["autoSubs"]] == [("s2", "b1")]
    assert r["teamPtsFromXI"] == 15.0  # s1 5 + b1 8 + s3 2
    assert [s["pid"] for s in r["starters"]] == ["s1", "s2", "s3"] and [b["pid"] for b in r["bench"]] == ["b1", "b2"]
    s2 = r["starters"][1]
    assert s2 == {"pid": "s2", "name": "S2", "pos": "D", "pts": 0.0, "featured": False}


def test_bench_outscored_is_descriptive_and_skips_starters_who_were_auto_subbed():
    r = report()
    pairs = [(e["started"]["pid"], e["benchBeat"]["pid"], e["ptsDiff"]) for e in r["benchOutscored"]]
    assert pairs == [("s1", "b1", 3.0), ("s3", "b2", 1.0)]  # s2 was subbed, so it is not a decision
    assert [b["pid"] for b in r["undervaluedBench"]] == ["b1", "b2"]  # one entry per bench player


def test_a_tie_does_not_count_as_the_bench_outscoring_a_starter():
    week = {**WEEK, "b1": {"FPts": 11, "GP": 3}}  # +5, equal to s1
    assert [e["started"]["pid"] for e in report(week)["benchOutscored"] if e["benchBeat"]["pid"] == "b1"] == []


def test_a_cover_is_used_once_and_a_starter_with_no_cover_stays_in_the_xi():
    week = {**WEEK, "s1": {"FPts": 10, "GP": 3}}  # s1 did not play either
    r = report(week)
    assert [(a["starterOut"]["pid"], a["benchIn"]["pid"]) for a in r["autoSubs"]] == [("s1", "b1")]
    assert r["teamPtsFromXI"] == 10.0  # b1 8 for s1, s2 stays (0), s3 2


def test_the_position_group_is_the_first_letter_of_the_primary_position():
    assert rules._pos_group({"pos": "M,F"}) == "M" and rules._pos_group({"pos": ""}) == ""
    assert rules._pos_group({"pos": None}) == ""


def test_without_a_prior_week_the_cumulative_line_is_the_weeks_points():
    r = report(prior=None, week={**WEEK, "s2": {"FPts": 4, "GP": 0}})
    assert next(s for s in r["starters"] if s["pid"] == "s1")["pts"] == 15
    assert next(s for s in r["starters"] if s["pid"] == "s2")["featured"] is False  # GP 0: never played
    assert next(s for s in r["starters"] if s["pid"] == "s1")["featured"] is True


def test_a_player_with_no_stats_row_scores_nothing_and_did_not_feature():
    r = report(week={"s1": {"FPts": 15, "GP": 4}}, starters=("s1", "s2"))
    gone = next(b for b in r["bench"] if b["pid"] == "b1")
    assert gone["pts"] == 0.0 and gone["featured"] is False


def test_a_prior_row_missing_for_a_player_counts_the_whole_cumulative_line_as_this_weeks():
    prior = {k: v for k, v in PRIOR.items() if k != "s1"}
    s1 = next(s for s in report(prior=prior)["starters"] if s["pid"] == "s1")
    assert s1["pts"] == 15 and s1["featured"] is True


# ---- bench watch ----


def watch_report(*beats):
    return {"undervaluedBench": [{"pid": pid, "name": name, "pos": "D"} for pid, name in beats]}


def test_bench_watch_counts_distinct_weeks_per_manager_and_player():
    state = {}
    rules.update_bench_watch(state, "GW2", {"Me": watch_report(("b1", "B1")), "You": watch_report(("b9", "B9"))})
    rules.update_bench_watch(state, "GW3", {"Me": watch_report(("b1", "B1 renamed"))})
    rules.update_bench_watch(state, "GW3", {"Me": watch_report(("b1", "B1 renamed"))})  # same week again: no change
    assert state["bench_watch"]["Me"]["b1"] == {
        "name": "B1 renamed",
        "pos": "D",
        "weeksFlagged": 2,
        "gws": ["GW2", "GW3"],
    }
    assert state["bench_watch"]["You"]["b9"]["weeksFlagged"] == 1


def test_bench_watch_creates_an_empty_entry_for_a_manager_with_nobody_flagged():
    state = {}
    rules.update_bench_watch(state, "GW2", {"Me": {}})
    assert state["bench_watch"] == {"Me": {}}


# ---- details the first mutation run showed were unpinned ----


def test_points_are_rounded_to_two_places_everywhere_they_are_reported():
    frac = weeks(a=[1.111, 2.2222, 3.33333])
    assert rules.points_between("a", "GW2", "GW4", frac) == 2.22  # 3.33333 - 1.111 = 2.22233
    assert rules.points_since_acquisition("a", "GW3", frac) == 1.11  # 3.33333 - 2.2222 = 1.11113
    assert rules.points_since_acquisition("a", None, frac) == 3.33  # the season total
    assert rules.points_since_acquisition("a", "GW9", [{"label": "GW1", "stats": {"a": {"FPts": 1.0, "GP": 1}}}]) == 0.0
    week = {"s1": {"FPts": 15.12349, "GP": 4}, "b1": {"FPts": 14.2659, "GP": 3}}
    prior = {"s1": {"FPts": 10, "GP": 3}, "b1": {"FPts": 6, "GP": 2}}
    r = rules.starting_xi_report("Me", ["s1", "b1"], {"s1"}, week, PLAYERS, prior)
    assert r["starters"][0]["pts"] == 5.12 and r["bench"][0]["pts"] == 8.27
    assert r["benchOutscored"][0]["ptsDiff"] == 3.15  # the rounded 8.27 less the rounded 5.12
    assert r["teamPtsFromXI"] == 5.12


def test_the_team_total_keeps_its_fraction():
    r = report(week={"s1": {"FPts": 10.5, "GP": 4}, "s2": {"FPts": 4.25, "GP": 3}}, starters=("s1", "s2"), prior=None)
    assert r["teamPtsFromXI"] == 14.75


def test_a_window_may_open_on_a_week_with_no_gameweek_number():
    wk = [
        {"label": "GW1", "stats": {"a": {"FPts": 5.0, "GP": 1}}},
        {"label": "Preseason", "stats": {"a": {"FPts": 7.0, "GP": 1}}},
        {"label": "GW3", "stats": {"a": {"FPts": 20.0, "GP": 2}}},
    ]
    assert rules.points_between("a", "GW2", "GW4", wk) == 15.0  # the unnumbered week is skipped, not a stopping point
    assert rules.points_between("a", None, "GW4", wk) == 20.0


def test_an_inclusive_start_without_a_start_gameweek_still_starts_from_zero():
    assert rules.points_between("a", None, "GW3", A, start_inclusive=True) == 12.0


def test_an_acquisition_for_gw2_is_credited_from_gw2():
    assert rules.points_since_acquisition("a", "GW2", A) == 20.0  # 25 minus through GW1 (5)


def test_a_player_in_the_red_is_never_credited_with_a_positive_total():
    red = weeks(a=[-3.0, -4.5])
    assert rules.points_since_acquisition("a", None, red) == 0.0


def test_a_trade_row_is_matched_to_the_player_by_name_and_team():
    index = {
        "p1": {"name": "Sam Same", "team": "ARS", "fairValue": 1.0},
        "p2": {"name": "Sam Same", "team": "CHE", "fairValue": 2.0},
    }
    out = rules.group_trades([trade_row("Sam Same", "CHE", "D", "Me", "You")], index, lambda pid: {"p2": 9.0}.get(pid))
    asset = out["events"][0]["assets"][0]
    assert asset["fairValue"] == 2.0 and asset["fpts"] == 9.0


def test_the_points_lookup_is_not_asked_about_a_player_the_trade_cannot_place():
    out = rules.group_trades([trade_row("Nobody Known", "XXX", "D", "Me", "You")], INDEX, lambda pid: 5.0)
    asset = out["events"][0]["assets"][0]
    assert asset["fpts"] is None and asset["fairValue"] is None


def test_an_unknown_player_in_the_xi_is_shown_by_id_with_no_position():
    r = rules.starting_xi_report("Me", ["ghost"], {"ghost"}, {"ghost": {"FPts": 2.0, "GP": 1}}, {}, None)
    assert r["starters"] == [{"pid": "ghost", "name": "ghost", "pos": "", "pts": 2.0, "featured": True}]


def test_featuring_is_read_from_games_played():
    first_week = rules._featured
    assert first_week("p", {"p": {"FPts": 1.0}}, None) is False  # no GP recorded: no appearance
    assert first_week("p", {"p": {"FPts": 1.0, "GP": 1}}, None) is True  # exactly one appearance is enough
    assert first_week("p", {"p": {"FPts": 1.0, "GP": 1}}, {"p": {"FPts": 0.0}}) is True  # prior row without GP: zero
    assert first_week("p", {"p": {"FPts": 1.0, "GP": 2}}, {"p": {"FPts": 0.0, "GP": 2}}) is False


# ---- a snapshot taken after skipped gameweeks ----


def gap_weeks():
    """GW1-GW3 exported, GW4 and GW5 missing, GW6 exported: the last snapshot covers three gameweeks."""
    return [
        {"label": "GW1", "stats": {"a": {"FPts": 4.0, "GP": 1}}},
        {"label": "GW2", "stats": {"a": {"FPts": 10.0, "GP": 2}}},
        {"label": "GW3", "stats": {"a": {"FPts": 12.0, "GP": 3}}},
        {"label": "GW6", "stats": {"a": {"FPts": 30.0, "GP": 6}}},
    ]


def test_each_snapshot_covers_the_gameweeks_since_the_one_before_it():
    assert gameweek.spans(["GW1", "GW2", "GW3", "GW6"]) == [1, 1, 1, 3]
    assert gameweek.spans(["GW3"]) == [3]  # the first snapshot counts from zero
    assert gameweek.spans(["GW1", "pre", "GW2"]) == [1, 1, 1]  # an unnumbered label covers one
    assert gameweek.spans([]) == []


def test_rules_know_how_many_gameweeks_a_week_covers():
    wk = gap_weeks()
    assert [rules.week_span(wk, i) for i in range(4)] == [1, 1, 1, 3]


def test_only_the_weeks_before_the_gap_are_consecutive():
    wk = gap_weeks()
    assert [w["label"] for w in rules.consecutive_weeks(wk)] == ["GW1", "GW2", "GW3"]
    assert rules.consecutive_weeks(A) == A  # no gap: all of them
    assert rules.consecutive_weeks([]) == []


def test_a_week_covering_several_gameweeks_has_no_single_week_score():
    wk = gap_weeks()
    assert rules.week_points(wk, 2, "a") == 2.0
    assert rules.week_points(wk, 3, "a") is None  # 18 points over three gameweeks, not one week's
    assert rules.weekly_rate(wk, 3, "a") == 6.0  # what it averaged
    assert rules.weekly_rate(wk, 1, "a") == 6.0
    assert rules.weekly_rate(wk, 3, "nobody") is None


def test_recent_form_counts_a_skipped_stretch_once_per_gameweek_at_its_mean():
    wk = gap_weeks()
    assert aplayers.recent_window_avg("a", wk, n=3) == 6.0  # the three gameweeks GW4-GW6, 18 points between them
    assert aplayers.recent_window_avg("a", wk, n=4) == (2.0 + 6.0 * 3) / 4  # GW3's 2 points and the three at 6
    assert aplayers.recent_window_avg("a", wk, n=1) == 6.0
    assert aplayers.recent_window_avg("nobody", wk) is None


def test_recent_form_is_unchanged_when_nothing_was_skipped():
    assert aplayers.recent_window_avg("a", A, n=2) == (8.0 + 5.0) / 2  # GW3 +8, GW4 +5


# ---- Fantrax's autosub rule and slot scoring ----------------------------------------------------------------------


def _sub(lineup, bench, played, pts, elig):
    after, subs = rules.autosub(
        lineup, bench, lambda p: p in played, lambda p, _slot: pts.get(p, 0.0), lambda p: elig[p]
    )
    return after, [(s.out, s.into, s.slot, s.moved) for s in subs]


def test_an_absent_starter_is_covered_at_his_slot_by_the_bench_player_who_scored_most_there():
    after, subs = _sub(
        {"d1": "D", "m1": "M"},
        ["b1", "b2", "b3"],
        {"m1", "b1", "b2", "b3"},
        {"b1": 3, "b2": 6, "b3": 9},
        {"d1": {"D"}, "m1": {"M"}, "b1": {"D"}, "b2": {"D", "M"}, "b3": {"M"}},
    )
    assert subs == [("d1", "b2", "D", None)]  # b3 scored most but cannot play D
    assert after == {"m1": "M", "b2": "D"}


def test_a_bench_player_who_scored_nothing_or_less_is_never_brought_in():
    after, subs = _sub(
        {"d1": "D"}, ["b1", "b2"], {"b1", "b2"}, {"b1": -2.25, "b2": 0.0}, {"d1": {"D"}, "b1": {"D"}, "b2": {"D"}}
    )
    assert subs == [] and after == {"d1": "D"}  # the absent starter keeps his zero


def test_a_starter_moves_slot_to_make_room_when_no_bench_player_fits_the_gap():
    # GW13: Solanke (F) did not play, no forward on the bench played; Lewis-Potter (D/F) moved to F, Vuskovic in at D
    lineup = {"sol": "F", "lp": "D", "x": "M"}
    elig = {"sol": {"F"}, "lp": {"D", "F"}, "x": {"M", "F"}, "vus": {"D"}, "gui": {"M"}}
    after, subs = _sub(lineup, ["vus", "gui"], {"lp", "x", "vus", "gui"}, {"vus": 13.75, "gui": 4.5}, elig)
    assert subs == [("sol", "vus", "D", ("lp", "F"))]  # the best cover of any move wins
    assert after == {"lp": "F", "x": "M", "vus": "D"}


def test_slots_are_filled_keeper_first_then_defence_midfield_attack():
    # GW6: Elanga (F) and Szoboszlai (M) out; Madueke (M/F, 14) goes to midfield, Munoz (M/F, 7) up front
    lineup = {"ela": "F", "szo": "M"}
    elig = {"ela": {"F"}, "szo": {"M"}, "mad": {"M", "F"}, "mun": {"M", "F"}}
    _after, subs = _sub(lineup, ["mad", "mun"], {"mad", "mun"}, {"mad": 14, "mun": 7}, elig)
    assert subs == [("szo", "mad", "M", None), ("ela", "mun", "F", None)]


def test_at_most_five_autosubs_a_gameweek():
    lineup = {f"s{i}": "M" for i in range(7)}
    bench = [f"b{i}" for i in range(7)]
    elig = {p: {"M"} for p in [*lineup, *bench]}
    after, subs = _sub(lineup, bench, set(bench), dict.fromkeys(bench, 1.0), elig)
    assert len(subs) == rules.MAX_AUTOSUBS == 5 and len(after) == 7


def test_a_player_is_scored_at_the_slot_he_filled():
    scoring = {
        "OF": {"default": {"G": 9, "CS": 7, "AER": 0.5}, "D": {"G": 10, "AER": 1}, "M": {"CS": 1}},
        "GK": {"default": {"CS": 8, "Sv": 2}},
    }
    now = {"raw": {"G": "1", "CS": "1", "AER": "4", "Sv": "3"}}
    before = {"raw": {"AER": "2"}}
    assert rules.slot_points(scoring, now, before, "D") == 10 + 7 + 2  # a defender's goal, clean sheet, 2 aerials
    assert rules.slot_points(scoring, now, before, "M") == 9 + 1 + 1  # the same week at M
    assert rules.slot_points(scoring, now, None, "G") == 8 + 6
    assert rules.slot_points(scoring, None, before, "D") == 0.0
    assert rules.slot_points(scoring, {"raw": {"G": "n/a"}}, None, "M") == 0.0


def test_the_report_scores_at_the_stored_slots_when_given_scoring():
    scoring = {"OF": {"default": {"G": 9}, "D": {"G": 10}}, "GK": {"default": {}}}
    week = {"s1": {"FPts": 9, "GP": 1, "raw": {"G": "1"}}, "b1": {"FPts": 9, "GP": 1, "raw": {"G": "1"}}}
    players = {"s1": {"name": "S1", "pos": "D,M"}, "b1": {"name": "B1", "pos": "D"}}
    r = rules.starting_xi_report("Me", ["s1", "b1"], {"s1"}, week, players, None, slots={"s1": "D"}, scoring=scoring)
    assert r["teamPtsFromXI"] == 10.0 and r["starters"][0]["pts"] == 10.0  # a goal at D is worth 10, not 9
