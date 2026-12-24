"""The end of the auction (kbp.analytics.auction_late): the plan, the late targets, how past drafts ended, and the live
coach added to the draft-day simulator."""

import importlib
import json
import re
from pathlib import Path

import pytest

from kbp.analytics import auction_late as al
from kbp.analytics import auction_prices as ap
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS, _card

tab = importlib.import_module("kbp.render.tabs.auction")


def _row(pid, pos="D", avail=0.9, exp=10.0, edge=5.0):
    return {"pid": pid, "pos": pos, "avail": avail, "exp_price": exp, "edge": edge, "walk_away": round(exp + edge)}


@pytest.fixture(scope="module")
def board():
    return ap.board(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS, 1000, "m0")


def test_the_window_opens_after_two_thirds_of_the_picks():
    assert al.marks(180) == {"total": 180, "early": 100, "late": 120}


def test_targets_are_cheap_outfield_regulars_best_edge_first():
    rows = [
        _row("best", edge=30.0), _row("next", "M", edge=20.0, exp=al.CHEAP, avail=al.REGULAR),
        _row("keeper", "G", edge=99.0), _row("dear", exp=al.CHEAP + 1, edge=99.0), _row("hurt", avail=0.74, edge=99.0),
    ]  # fmt: skip
    assert [r["pid"] for r in al.targets(rows, 20)] == ["best", "next"]
    assert [r["pid"] for r in al.targets(rows, 1)] == ["best"]


def test_the_targets_hold_few_forwards():
    rows = [_row(f"F{i}", "F", edge=100.0 - i) for i in range(10)] + [_row(f"D{i}") for i in range(30)]
    got = al.targets(rows, al.LISTED)
    assert len(got) == al.LISTED and sum(r["pos"] == "F" for r in got) == al.FORWARDS
    assert sum(r["pos"] == "F" for r in al.targets(rows, al.SPARES)) == 2 * al.FORWARDS


def test_history_counts_what_was_sold_after_the_window_opened():
    def pick(n, manager, bid):
        return {"season": "s", "pick": n, "manager": manager, "pid": f"p{n}", "pos": "D", "bid": bid}

    drafts = [pick(1, "me", 90), pick(2, "you", 50), pick(3, "me", 5), pick(4, "me", 4), pick(5, "you", 12), pick(6, "you", 2)]  # fmt: skip
    [h] = al.history(drafts, {"s": {"p5": 12.0, "p6": al.STAR, "p1": 14.0}, "none": {}}, 3, 100.0, "me")
    assert (h["from"], h["sold"], h["price"], h["hits"], h["small"], h["dearest"]) == (4, 2, 7.0, 2, 1, 12)
    assert (h["your_places"], h["your_money"], h["their_places"], h["their_money"]) == (0, 1.0, 2.0, 50.0)
    [quiet] = al.history(drafts[:4], {"s": {}}, 3, 100.0, "someone new")
    assert quiet["price"] is None and quiet["dearest"] is None and quiet["your_places"] is None


def test_a_group_of_players_is_summed_up():
    assert al.summary([al.STAR, 0.0]) == {"n": 2, "average": al.STAR / 2, "hits": 1}
    assert al.summary([]) == {"n": 0, "average": None, "hits": 0}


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
    late = ap.board(DRAFTS, one, PROJECTION, CURRENT, PAST[1:], "2026-27", TEAMS, 1000, "m0")["late"]
    assert late["record"] == [] and len(late["history"]) == 2


def test_the_card_lists_the_targets_and_what_past_drafts_left(board):
    html = _card(board)
    assert "The end of the auction" in html and "Late targets" in html and "Would the list have worked?" in html
    assert all(r["name"] in html for r in board["late"]["targets"])
    bare = {**board, "late": {**board["late"], "record": [], "history": []}}
    assert "Would the list have worked?" not in _card(bare)
    assert "Nothing to plan yet" in _card(None)


def test_the_coach_joins_the_simulator_once_and_cannot_end_its_script(board):
    page = f"<body><p>x</p>{tab.COACH_BEFORE}</div><script>1</script></body>"
    coach = {**board["late"]["coach"], "targets": ["</script>"]}
    html = tab.with_coach(page, coach)
    assert html.index('id="sec-coach"') < html.index(tab.COACH_BEFORE) and html.count(tab.COACH_BEFORE) == 1
    assert html.count("</script>") == 2 and html.endswith("</body>")
    plan = json.loads(re.search(r"const PLAN = (.*);\n", html)[1])
    assert plan["targets"] == ["</script>"] and plan["late"] == coach["late"]
    assert tab.with_coach("<p>no places for it</p>", coach) == "<p>no places for it</p>"


def test_the_real_simulator_has_the_places_and_functions_the_coach_uses():
    page = Path(__file__).resolve().parents[1] / "auction-legacy" / "reports" / tab.SIMULATOR.name
    html = page.read_text(encoding="utf-8")
    assert html.count(tab.COACH_BEFORE) == 1
    for name in ("renderAll", "sellCurrent", "nominate", "picksMade", "remainingBudget", "posCounts"):
        assert f"function {name}(" in html
