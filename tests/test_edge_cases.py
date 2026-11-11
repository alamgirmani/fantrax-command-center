"""Small, deliberate edge cases the golden boards never reach: bad dates, empty inputs, missing columns."""

from datetime import datetime

from kbp.analytics import claims, flips


def test_failed_bid_with_no_date_or_no_winner_is_reported_without_a_rival():
    pairs = [
        {"manager": "A", "addPlayer": "X", "dt": "2026-09-01 10:00", "bid": 5.0},
        {"manager": "B", "addPlayer": "X", "dt": "2026-09-03 10:00", "bid": 9.0},
    ]
    bids = [
        {"manager": "C", "player": "X", "bid": 7.0, "dt": None},  # no date: the first claim stands in
        {"manager": "C", "player": "Nobody", "bid": 3.0, "dt": "2026-09-02 10:00"},  # nobody won him
        {"manager": "C", "player": "X", "bid": 4.0, "dt": "2026-09-02 23:00"},  # nearest claim is B's
    ]
    out = claims.failed_bid_summary(bids, pairs)["C"]
    by_bid = {m["bid"]: m for m in out["misses"]}
    assert by_bid[7.0]["wonBy"] == "A" and by_bid[3.0]["wonBy"] is None and by_bid[4.0]["wonBy"] == "B"
    assert out["numMisses"] == 3 and out["totalBidOnMisses"] == 14.0


def test_date_gaps_cope_with_datetimes_garbage_and_missing_values():
    assert claims._dt_diff_seconds("2026-09-01 00:00", "2026-09-01 00:01") == 60
    assert claims._dt_diff_seconds(datetime(2026, 9, 1), "2026-09-01") == 0  # type: ignore[arg-type]
    assert claims._dt_diff_seconds("not a date", "2026-09-01") == float("inf")
    assert claims._dt_diff_seconds(None, "2026-09-01") == float("inf")


def test_a_stats_row_without_a_readable_games_played_has_no_game_count():
    assert flips._raw_gp({"raw": {"GP": "n/a"}}) is None  # type: ignore[typeddict-item]
    assert flips._raw_gp({"raw": None}) is None  # type: ignore[typeddict-item]
    assert flips._raw_gp({"raw": {"GP": "3"}}) == 3.0  # type: ignore[typeddict-item]


def test_games_played_in_a_week_needs_both_cumulative_readings():
    def week(gp):
        return {"stats": {"p": {"raw": {"GP": gp}}}} if gp is not None else {"stats": {}}

    ctx = flips._FlipContext({"player_weeks": [week("2"), week("x"), week(None), week("5")]}, {})  # type: ignore[typeddict-item]
    assert ctx.gp_delta("p", 0) == 2.0  # first week: the cumulative is the week
    assert ctx.gp_delta("p", 1) is None  # unreadable now
    assert ctx.gp_delta("p", 2) is None  # absent from this export
    assert ctx.gp_delta("p", 3) == 5.0  # nothing readable before it: counts from zero
    assert ctx.gp_delta("ghost", 0) is None


# ---- nothing loaded yet: every analysis answers "not ready" instead of failing ----


def test_analyses_with_no_weeks_loaded_answer_empty_or_not_ready():
    from kbp.analytics import players as ap
    from kbp.analytics import timeline
    from kbp.domain import players as dp
    from kbp.domain import standings

    assert ap.recent_window_avg("x", []) is None
    assert ap.player_traits([], {}, min_weeks=3)["ready"] is False
    assert ap.manager_engines({}, None) == {}
    assert ap.engine_archetype_mismatch("m", None, "Chases Big Names") is None
    assert timeline._total_pts("x", []) is None
    assert dp.make_season_fpts_fn(None)("x") is None
    index = {"x": {"pos": "D"}}
    dp.refresh_positions_from_live_stats(index, [])
    assert index == {"x": {"pos": "D"}}
    assert standings.real_standings_rank({}, []) == []
    assert standings.live_standings_with_real_rank([], {}) == {}


def test_the_holding_watch_says_so_when_trait_data_is_not_ready():
    from kbp.analytics import timeline

    out = timeline.holding_too_long_watch({}, {"ready": False, "weeksLoaded": 1}, [], {})
    assert out == {"ready": False, "weeksLoaded": 1, "weeksNeeded": 3, "rows": []}


def test_a_standings_table_without_matchups_keeps_the_exports_own_rank():
    from kbp.domain import standings

    week = {"label": "GW1", "standings": {"A": {"rank": 3, "fpts": 1.0}}}
    assert standings.live_standings_with_real_rank([week], {}) == {"A": {"rank": 3, "fpts": 1.0}}


def test_the_archetype_check_flags_a_label_against_the_live_mix_and_otherwise_stays_quiet():
    from kbp.analytics import players as ap

    def mix(premium, other):
        return {
            "buckets": [
                {"tier": "Premium", "share": premium, "fpts": 10, "label": "Premium"},
                {"tier": "Value", "share": other, "fpts": 10, "label": "Value MID"},
            ]
        }

    big = ap.engine_archetype_mismatch("m", mix(10, 60), "Chases Big Names")
    assert big["flag"] == "mismatch" and "Value MID" in big["note"]
    value = ap.engine_archetype_mismatch("m", mix(60, 10), "Waiver Wizard")
    assert value["flag"] == "mismatch" and "playing against type" in value["note"]
    assert ap.engine_archetype_mismatch("m", mix(50, 50), "Chases Big Names")["flag"] == "no contradiction yet"
    assert ap.engine_archetype_mismatch("m", mix(50, 50), "Calm Thinker")["flag"] == "untested on this axis"
    assert ap.engine_archetype_mismatch("m", mix(50, 50), None)["flag"] == "untested on this axis"


def test_manager_verdicts_cover_every_label_a_manager_can_get():
    from kbp.analytics import timeline

    tally = lambda drops, regrets: {"numDrops": drops, "regretDrops": [0] * regrets, "numAdds": 2}  # noqa: E731
    assert timeline.manager_verdict(tally(0, 0), 0)[0] == "Passive"
    assert timeline.manager_verdict(tally(5, 3), 1)[0] == "Impatient + sunk cost"
    assert timeline.manager_verdict(tally(5, 3), 0)[0] == "Impatient cutter"
    assert timeline.manager_verdict(tally(5, 0), 2)[0] == "Sunk-cost risk"
    assert timeline.manager_verdict(tally(5, 0), 0)[0] == "Clean cutter"
    assert timeline.manager_verdict(tally(0, 0), 1)[0] == "Barely churns"
