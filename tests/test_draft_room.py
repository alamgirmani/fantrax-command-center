"""The Draft Room tab: the player guide, and the live coach added to the draft-day simulator."""

import importlib
import json
import re
from pathlib import Path

import pytest

from kbp.analytics import auction_grades as ag
from kbp.analytics import auction_ladder as al
from kbp.analytics import auction_prices as ap
from kbp.render.jinja_env import ENV
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS

tab = importlib.import_module("kbp.render.tabs.draft_room")


@pytest.fixture(scope="module")
def board():
    return ap.board(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS, 1000, {})


def _page(board):
    return ENV.get_template("draft_room.html.j2").render(
        p=None, ap=board, levels=al.LEVELS, rules=al.rules(), simulator=None, user="m0"
    )


def test_the_simulator_holds_the_guide_and_the_card_says_how_it_works(board):
    told = [{"key": "epic", "n": 3, "paid": 90.0, "beat": 0.6, "over": 0.4}]
    html = ENV.get_template("draft_room.html.j2").render(p=None, ap={**board, "coloured": told}, levels=al.LEVELS, rules=al.rules(), simulator="<p>x</p>", user="m0")  # fmt: skip
    assert html.count('class="card"') == 1 and "Do the colours hold?" in html and "is a choice, not a finding" in html
    assert "Do the colours hold?" not in _page(None)
    players = tab.coach_for(board, None)["players"]
    assert players and all(al.level(p["bands"], 1) in al.LEVELS and "career" in p for p in players.values())


def test_the_coach_joins_the_simulator_once_and_cannot_end_its_script(board):
    page = f"<body><p>x</p>{tab.COACH_BEFORE}</div><script>1</script></body>"
    coach = {**tab.coach_for(board, None), "note": "</script>"}
    known = coach["players"][board["players"][0]["pid"]]
    assert known["grade"] in ag.GRADES and "2024-25" in known["seasons"] and coach["rivals"] is None
    html = tab.with_coach(page, coach)
    assert html.index('id="sec-coach"') < html.index(tab.COACH_BEFORE) and html.count(tab.COACH_BEFORE) == 1
    assert html.count("</script>") == 3 and html.endswith("</body>")
    plan = json.loads(re.search(r"const PLAN = (.*), SHORT = ", html)[1])
    assert plan["note"] == "</script>" and plan["total"] == TEAMS * SIZE
    assert tab.with_coach("<p>no places for it</p>", coach) == "<p>no places for it</p>"


def test_the_real_simulator_has_the_places_and_functions_the_coach_uses():
    page = Path(__file__).resolve().parents[1] / "auction-legacy" / "reports" / tab.SIMULATOR.name
    html = page.read_text(encoding="utf-8")
    assert html.count(tab.COACH_BEFORE) == 1
    for name in ("renderAll", "sellCurrent", "nominate", "picksMade", "remainingBudget", "posCounts", "fairValue", "updateVerdict",
                 "predictedMarket", "preseasonPredictedMarket", "renderMarket", "renderStrategy", "renderMethod", "renderBrowseList", "availablePlayers"):  # fmt: skip
        assert f"function {name}(" in html, name
    for place in (
        "verdictWrap",
        "priceInput",
        "marketBody",
        "suggestNom",
        "suggestHold",
        "methodBody",
        "posFilterChips",
    ):
        assert f'id="{place}"' in html, place
