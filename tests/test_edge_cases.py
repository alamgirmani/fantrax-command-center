"""Small, deliberate edge cases the golden boards never reach: bad dates, empty inputs, missing columns."""

from datetime import datetime

from kbp.analytics import claims, flips
from kbp.league import LEAGUE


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
    out = claims.failed_bid_summary(bids, pairs, LEAGUE)["C"]
    by_bid = {m["bid"]: m for m in out["misses"]}
    assert by_bid[7.0]["wonBy"] == "A" and by_bid[3.0]["wonBy"] is None and by_bid[4.0]["wonBy"] == "B"
    assert out["numMisses"] == 3 and out["totalBidOnMisses"] == 14.0


def test_dates_and_games_that_cannot_be_read():
    # date gaps cope with datetimes garbage and missing values
    assert claims._dt_diff_seconds("2026-09-01 00:00", "2026-09-01 00:01") == 60
    assert claims._dt_diff_seconds(datetime(2026, 9, 1), "2026-09-01") == 0  # type: ignore[arg-type]
    assert claims._dt_diff_seconds("not a date", "2026-09-01") == float("inf")
    assert claims._dt_diff_seconds(None, "2026-09-01") == float("inf")

    # a stats row without a readable games played has no game count
    assert flips._raw_gp({"raw": {"GP": "n/a"}}) is None  # type: ignore[typeddict-item]
    assert flips._raw_gp({"raw": None}) is None  # type: ignore[typeddict-item]
    assert flips._raw_gp({"raw": {"GP": "3"}}) == 3.0  # type: ignore[typeddict-item]

    # games played in a week needs both cumulative readings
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
    from kbp.domain import players as dp
    from kbp.domain import standings

    assert dp.make_season_fpts_fn(None)("x") is None
    index = {"x": {"pos": "D"}}
    dp.refresh_positions_from_live_stats(index, [])
    assert index == {"x": {"pos": "D"}}
    assert standings.real_standings_rank({}, []) == []
    assert standings.live_standings_with_real_rank([], {}) == {}


def test_a_standings_table_without_matchups_keeps_the_exports_own_rank():
    from kbp.domain import standings

    week = {"label": "GW1", "standings": {"A": {"rank": 3, "fpts": 1.0}}}
    assert standings.live_standings_with_real_rank([week], {}) == {"A": {"rank": 3, "fpts": 1.0}}
