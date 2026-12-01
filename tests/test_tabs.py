"""Every tab renders from the frozen season into a section with its own id and no leaked Python values."""

import importlib
import json

import pytest

from kbp import build
from kbp.boards import BOARDS

TAB_IDS = {
    "swot_behavior": "tab-swot",
    "next_opponent": "tab-opponent",
    "league_tables": "tab-leaguetables",
    "fairvalue_efficiency": "tab-fairvalue",
    "player_intelligence": "tab-playerintel",
    "player_movement": "tab-playermovement",
    "bias_map_live": "tab-bias",
}
LEAKS = (
    "None<",
    ">None",
    "nan<",
    ">nan",
    "Traceback",
    "{{",
    "{%",
    "Undefined",
    "built-in method",
    "<bound",
    "object at 0x",
)


@pytest.mark.parametrize("module", [m for m, *_ in build.TABS])
def test_tab_renders_a_section_without_leaked_values(module, season, board_data):
    html = importlib.import_module(f"kbp.render.tabs.{module}").build_page(season, board_data)
    assert "<section" in html and len(html) > 1000
    for leak in LEAKS:
        assert leak not in html, f"{module}: {leak!r} leaked into the page"


def test_every_tab_target_names_boards_that_exist():
    for _module, _out, _extra, needs in build.TABS:
        assert set(needs) <= set(BOARDS)


def test_every_registered_board_was_computed_and_is_json(board_data):
    assert set(board_data) == set(BOARDS)
    json.dumps(board_data)  # raises on a non-JSON value


def test_thresholds_quoted_in_page_prose_are_the_ones_the_analytics_use(board_data):
    from kbp.analytics import efficiency, flips, movement_board, timeline

    assert board_data["efficiency"]["rules"]["top_n"] == efficiency.TOP_N
    assert board_data["player_movement"]["rules"] == {
        "season_budget": 1500,
        "low_budget": movement_board.LOW_BUDGET,
        "list_limit": movement_board.LIST_LIMIT,
        "min_cost": timeline.SUNK_COST_MIN_BID,
    }
    assert board_data["bias_map"]["outcome_flips"]["rules"] == {
        "thin_margin": flips.THIN_MARGIN,
        "verify_tol": flips.VERIFY_TOL,
    }
    assert board_data["player_intelligence"]["traits"]["table_size"] >= 1


def test_a_different_league_changes_who_is_the_user(season):
    """The user team is configuration, not a constant: the same data viewed as another manager flips the flag."""
    import dataclasses

    from kbp.analytics import intelligence_board
    from kbp.analytics.season import Season

    other = "Grey Wardens"
    assert season.league.user_team != other
    rows = intelligence_board.engines(Season(season.state_path, dataclasses.replace(season.league, user_team=other)))
    assert [r["manager"] for r in rows if r["is_user"]] == [other]


def test_user_row_marks_only_the_users_team():
    from kbp.render.jinja_env import user_row

    assert "font-weight" in user_row("Me", "Me") and user_row("Them", "Me") == ""
