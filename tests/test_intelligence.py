"""Player Intelligence board: trait grouping rules and the board on the frozen GW9 season."""

import pytest

from kbp.analytics import intelligence_board as ib
from kbp.analytics.season import Season


def _t(name, tags, avg=5.0, ceiling=10.0, trend=0.0):
    return {
        "name": name,
        "pos": "M",
        "owner": None,
        "avg": avg,
        "ceiling": ceiling,
        "floor": 1.0,
        "coefVar": 0.5,
        "trendPct": trend,
        "tags": tags,
    }


def test_groups_sort_by_their_metric_and_respect_the_size():
    traits = [_t(f"w{i}", ["Workhorse"], avg=i) for i in range(10)]
    g = ib.trait_groups(traits, size=3)
    assert [r["name"] for r in g["workhorse"]] == ["w9", "w8", "w7"]


def test_trending_down_lists_the_steepest_fall_first():
    traits = [_t("a", ["Trending down"], trend=-10), _t("b", ["Trending down"], trend=-40)]
    assert [r["name"] for r in ib.trait_groups(traits)["trending_down"]] == ["b", "a"]


def test_a_player_appears_only_in_groups_for_his_tags():
    g = ib.trait_groups([_t("x", ["Streamer"])])
    assert [k for k, rows in g.items() if rows] == ["streamer"]


def test_traits_view_before_enough_weeks_reports_progress_only():
    v = ib.traits_view({"ready": False, "weeksLoaded": 2, "weeksNeeded": 3})
    assert v == {"ready": False, "weeks_loaded": 2, "weeks_needed": 3}


@pytest.fixture(scope="module")
def board():
    return ib.board(Season())


def test_engines_are_sorted_by_live_points_and_flag_the_user(board):
    pts = [r["total_fpts"] for r in board["engines"]]
    assert pts == sorted(pts, reverse=True)
    assert sum(r["is_user"] for r in board["engines"]) == 1


def test_each_engine_is_a_non_premium_bucket_with_points(board):
    for r in board["engines"]:
        if r["engine"]:
            assert r["engine"]["fpts"] > 0 and r["engine"]["label"]


def test_trait_table_is_capped(board):
    assert len(board["traits"]["table"]) <= ib.TABLE_SIZE


def test_board_matches_golden(board, golden):
    golden("player_intelligence_gw9", board)
