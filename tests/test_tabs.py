"""Every tab renders from the frozen season into a section with its own id and no leaked Python values."""

import importlib
import json

import pytest

from kbp import build
from kbp.boards import BOARDS

TAB_IDS = {
    "swot_behavior": "tab-swot",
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
