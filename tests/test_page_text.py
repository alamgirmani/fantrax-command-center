"""What every tab says about one set of boards, compared with an approved copy (tests/fixtures/golden/page_*.txt). The
boards' numbers are pinned elsewhere (test_board_goldens.py); this pins the words chosen for them: which of two
sentences is told, who is named, what is called good. `KBP_UPDATE_GOLDEN=1` approves a change, and the diff reads as the
page does."""

import importlib
from types import SimpleNamespace

import pytest

from kbp import build
from kbp.boards import BOARDS
from tests import page_text

TABS = {module: needs for module, _, _, needs in build.TABS}


@pytest.fixture(scope="module")
def whose(lg):
    return SimpleNamespace(league=lg)  # all a tab takes from it: every number is on the boards


@pytest.fixture(scope="module")
def me(lg):
    return lg.user_team


@pytest.mark.parametrize("tab", TABS)
def test_the_tab_says_what_was_approved(tab, page_boards, whose, me):
    page = importlib.import_module(f"kbp.render.tabs.{tab}").build_page(whose, {n: page_boards[n] for n in TABS[tab]})
    page_text.approved(tab, page_text.read(page, me))


def test_what_a_page_says_to_nobody_in_particular_and_to_each_manager(page_boards, whose, lg):
    """Without a team no page speaks of "your" players; with one it speaks of that manager's and of nobody else's."""
    pages = {
        tab: importlib.import_module(f"kbp.render.tabs.{tab}").build_page(whose, {n: page_boards[n] for n in needs})
        for tab, needs in TABS.items()
    }
    personal = {
        "next_opponent": ("Your lineup against them", "next_opponent_no_team"),
        "fairvalue_efficiency": ("Lifts your XI", "fairvalue_efficiency_no_team"),
        "swot_behavior": ("your roster", "swot_behavior_no_team"),
    }
    for tab, (words, name) in personal.items():
        neutral = page_text.read(pages[tab])
        assert words not in neutral and words in page_text.read(pages[tab], lg.managers[3])
        page_text.approved(name, neutral)
    reports = page_boards["next_opponent"]
    for m in lg.managers:
        said = page_text.read(pages["next_opponent"], m)
        assert f"{m} vs {reports[m]['opponent']['manager']}" in said and said.count(" vs ") == 1 + said.count("| vs ")


def test_the_reports_on_past_auctions_say_what_was_approved(page_boards, lg):
    tab = importlib.import_module("kbp.render.tabs.draft_room")
    coach = {
        **tab.coach_for(page_boards["auction_prices"], page_boards["auction_sim"]),
        "kept": page_boards["auction_kept"],
    }
    page = tab.simulator(coach, [], lg.managers, page_boards["auction_reports"])
    page_text.approved("auction_reports", page_text.read(page))


def test_what_these_boards_do_not_bring_up_says_what_was_approved(page_boards, whose, me):
    """Every way to get a player before the lock, and everything a manager can be told for, good and bad."""
    lock, report = page_boards["before_lock"], page_boards["manager_report"]
    player = {"name": "Ann", "pos": "D", "team": "ARS", "exp": 6.0, "exp_play": 7.0, "lock": None}
    move = {
        "add": player,
        "drop": {**player, "name": "Bob"},
        "over": [],
        "attack": [],
        "gain": 1.0,
        "deadline": "2026-12-24T18:30:00+01:00",
    }
    moves = [{**move, "how": how} for how in ("waivers", "bid", "free")]
    kinds = ("fixtures", "record", "form", "draft", "bench", "swaps", "claims")
    tells = {good: [{"kind": k, "good": good, "value": 1.5 if good else -1.5} for k in kinds] for good in (True, False)}
    rows = [{**r, "tells": tells[i == 0]} for i, r in enumerate(report["managers"][:2])]
    boards = {
        **page_boards,
        "before_lock": {**lock, me: {**lock[me], "moves": moves}},
        "manager_report": {**report, "managers": rows},
    }
    told = [
        page_text.read(
            importlib.import_module(f"kbp.render.tabs.{tab}").build_page(whose, {n: boards[n] for n in TABS[tab]}),
            me,
        )
        for tab in ("next_opponent", "behaviour")
    ]
    lines = [line for line in "".join(told).splitlines() if "Ann" in line or "fixtures" in line]
    assert len(lines) >= 5
    page_text.approved("other_sentences", "\n".join(lines) + "\n")


def test_the_boards_the_pages_are_tested_on_are_todays_boards(page_boards, board_data):
    """A board that has gained or lost a part since tests/make_page_boards.py froze them would test pages on what they
    no longer get."""
    assert set(page_boards) == set(BOARDS) and all(page_boards.values())
    changed = {n: sorted(set(b) ^ set(page_boards[n])) for n, b in board_data.items() if isinstance(b, dict)}
    by_season = {"auction_reports"}  # keyed by season, not by part
    assert {n: parts for n, parts in changed.items() if parts and n not in by_season} == {}


def test_the_reader_keeps_what_is_said_and_how_it_is_coloured():
    rows = "".join(f"<tr><td>{i}</td><td class='no-bad'>x</td></tr>" for i in range(9))
    html = (
        "<style>a{}</style><h2>A &amp; B</h2><p>It is <span class='no-good'>better</span>.</p>"
        "<div class='lt-week' hidden>another week</div>"
        f"<div data-panel='x' hidden>a view</div><svg aria-label='Race'><text>9</text></svg>"
        f"<table>{rows}</table><script>no</script>"
        "<p data-for=''>choose</p><p data-for='*' hidden>a team</p><p data-for='A' hidden>A's</p>"
    )
    said = {who: page_text.read(html, who).splitlines()[11:] for who in ("", "A", "B")}
    assert said == {"": ["choose"], "A": ["a team", "A's"], "B": ["a team"]}
    assert page_text.read(html).splitlines() == [
        "A & B",
        "It is [good] better.",
        "a view",
        "(chart: Race)",
        "| 0 | [bad] x",
        "| 1 | [bad] x",
        "| 2 | [bad] x",
        "| 3 | [bad] x",
        "| 4 | [bad] x",
        "... 3 more rows",
        "| 8 | [bad] x",
        "choose",
    ]
