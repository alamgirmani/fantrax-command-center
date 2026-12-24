"""The end of the auction (kbp.analytics.auction_late): the plan, the late targets, how past drafts ended, and the live
coach added to the draft-day simulator."""

import importlib
import json
import re
from pathlib import Path

import pytest

from kbp.analytics import auction_grades as ag
from kbp.analytics import auction_late as al
from kbp.analytics import auction_prices as ap
from kbp.render.jinja_env import ENV
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS

tab = importlib.import_module("kbp.render.tabs.draft_room")


def _row(pid, pos="D", avail=0.9, exp=10.0, edge=5.0):
    return {"pid": pid, "pos": pos, "avail": avail, "exp_price": exp, "edge": edge, "walk_away": round(exp + edge)}


@pytest.fixture(scope="module")
def board():
    return ap.board(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS, 1000, "m0", {})


def test_the_late_targets_are_cheap_regulars_few_of_them_forwards():
    # the window opens after two thirds of the picks
    assert al.marks(180) == {"total": 180, "early": 100, "late": 120}

    # targets are cheap outfield regulars best edge first
    rows = [
        _row("best", edge=30.0), _row("next", "M", edge=20.0, exp=al.CHEAP, avail=al.REGULAR),
        _row("keeper", "G", edge=99.0), _row("dear", exp=al.CHEAP + 1, edge=99.0), _row("hurt", avail=0.74, edge=99.0),
    ]  # fmt: skip
    assert [r["pid"] for r in al.targets(rows, 20)] == ["best", "next"]
    assert [r["pid"] for r in al.targets(rows, 1)] == ["best"]

    # the targets hold few forwards
    rows = [_row(f"F{i}", "F", edge=100.0 - i) for i in range(10)] + [_row(f"D{i}") for i in range(30)]
    got = al.targets(rows, al.LISTED)
    assert len(got) == al.LISTED and sum(r["pos"] == "F" for r in got) == al.FORWARDS
    assert sum(r["pos"] == "F" for r in al.targets(rows, al.SPARES)) == 2 * al.FORWARDS

    # a group of players is summed up
    assert al.summary([al.STAR, 0.0]) == {"n": 2, "average": al.STAR / 2, "hits": 1}
    assert al.summary([]) == {"n": 0, "average": None, "hits": 0}


def test_history_counts_what_was_sold_after_the_window_opened():
    def pick(n, manager, bid):
        return {"season": "s", "pick": n, "manager": manager, "pid": f"p{n}", "pos": "D", "bid": bid}

    drafts = [pick(1, "me", 90), pick(2, "you", 50), pick(3, "me", 5), pick(4, "me", 4), pick(5, "you", 12), pick(6, "you", 2)]  # fmt: skip
    [h] = al.history(drafts, {"s": {"p5": 12.0, "p6": al.STAR, "p1": 14.0}, "none": {}}, 3, 100.0, "me")
    assert (h["from"], h["sold"], h["price"], h["hits"], h["small"], h["dearest"]) == (4, 2, 7.0, 2, 1, 12)
    assert (h["your_places"], h["your_money"], h["their_places"], h["their_money"]) == (0, 1.0, 2.0, 50.0)
    [quiet] = al.history(drafts[:4], {"s": {}}, 3, 100.0, "someone new")
    assert quiet["price"] is None and quiet["dearest"] is None and quiet["your_places"] is None


def test_the_board_carries_the_plan_the_record_and_every_price(board):
    late = board["late"]
    assert [h["season"] for h in late["history"]] == list(SEASONS)
    assert [r["season"] for r in late["record"]] == ["2025-26", "2026-27"]
    assert all(r["cheap"]["n"] == sum(d["season"] == r["season"] and d["bid"] <= al.CHEAP for d in DRAFTS) for r in late["record"])  # fmt: skip
    coach = late["coach"]
    assert coach["total"] == TEAMS * SIZE and set(coach["targets"]) <= set(coach["players"])
    assert {r["pid"] for r in late["targets"]} <= set(coach["targets"])
    listed = {r["pid"]: r for r in board["players"]}
    assert all(coach["players"][p]["walk"] == r["walk_away"] for p, r in listed.items())


def test_the_record_needs_another_draft_to_learn_from():
    one = {s: SEASONS[s] for s in ("2025-26", "2026-27")}
    late = ap.board(DRAFTS, one, PROJECTION, CURRENT, PAST[1:], "2026-27", TEAMS, 1000, "m0", {})["late"]
    assert late["record"] == [] and len(late["history"]) == 2


def _page(board):
    return ENV.get_template("draft_room.html.j2").render(p=None, ap=board, levels=ag.LEVELS, simulator=None, user="m0")


def test_the_draft_room_grades_the_players_and_lays_out_the_plan(board):
    html = _page(board)
    assert "Keep 6 places open" in html and "The late targets, tested." in html and "Does it hold?" in html
    held = board["grades"]["levels"]
    assert sum(v["n"] for v in held.values()) == len(board["grades"]["players"]) and list(held) == list(ag.LEVELS)
    assert all(f'<span class="lv lv-{k}">{r["name"]}</span>' in html for k, v in held.items() for r in v["players"])
    assert "The late targets, tested." not in _page({**board, "late": {**board["late"], "record": [], "history": []}})
    assert "Nobody to grade yet" in _page(None) and "Nothing to plan yet" in _page(None)


def test_the_coach_joins_the_simulator_once_and_cannot_end_its_script(board):
    page = f"<body><p>x</p>{tab.COACH_BEFORE}</div><script>1</script></body>"
    coach = {**tab.coach_for(board, None), "targets": ["</script>"]}
    known = coach["players"][board["players"][0]["pid"]]
    assert known["grade"] in ag.GRADES and "2024-25" in known["seasons"] and coach["rivals"] is None
    html = tab.with_coach(page, coach)
    assert html.index('id="sec-coach"') < html.index(tab.COACH_BEFORE) and html.count(tab.COACH_BEFORE) == 1
    assert html.count("</script>") == 3 and html.endswith("</body>")
    plan = json.loads(re.search(r"const PLAN = (.*);\n", html)[1])
    assert plan["targets"] == ["</script>"] and plan["late"] == coach["late"]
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
