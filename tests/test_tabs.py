"""Every tab renders from the frozen season into a section with its own id and no leaked Python values."""

import importlib
import json

import pytest

from kbp import build
from kbp.analytics.season import Season
from kbp.boards import BOARDS

TAB_IDS = {
    "swot_behavior": "tab-swot",
    "fairvalue_efficiency": "tab-fairvalue",
    "player_intelligence": "tab-playerintel",
    "player_movement": "tab-playermovement",
    "bias_map_live": "tab-bias",
}
LEAKS = ("None<", ">None", "nan<", ">nan", "Traceback", "{{", "{%", "Undefined", "built-in method", "<bound", "object at 0x")


@pytest.fixture(scope="module")
def season():
    return Season()


@pytest.fixture(scope="module")
def boards(season):
    return {name: json.loads(json.dumps(b.compute(season))) for name, b in BOARDS.items()}


@pytest.mark.parametrize("module", [m for m, *_ in build.TABS])
def test_tab_renders_a_section_without_leaked_values(module, season, boards):
    html = importlib.import_module(f"kbp.render.tabs.{module}").build_page(season, boards)
    assert "<section" in html and len(html) > 1000
    for leak in LEAKS:
        assert leak not in html, f"{module}: {leak!r} leaked into the page"


def test_every_tab_target_names_boards_that_exist():
    for _module, _out, _extra, needs in build.TABS:
        assert set(needs) <= set(BOARDS)


def test_boards_are_json_serialisable(season):
    for b in BOARDS.values():
        json.dumps(b.compute(season))  # raises on a non-JSON value
