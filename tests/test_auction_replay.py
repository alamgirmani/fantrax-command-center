"""The last real auction played again: what the coach may know that day, and the replay in the simulator."""

import importlib

import pytest

from kbp.analytics import auction_ladder
from kbp.analytics import auction_prices as ap
from kbp.analytics import auction_replay as ar
from tests.test_auction_prices import CURRENT as LINES
from tests.test_auction_prices import DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS
from tests.test_draft_room import REAL_SIMULATOR

tab = importlib.import_module("kbp.render.tabs.draft_room")
CURRENT = {p: {**v, "name": p, "team": "X"} for p, v in LINES.items()}


@pytest.fixture(autouse=True)
def _a_small_league(monkeypatch):
    """One draft of this league of two is enough to learn from."""
    monkeypatch.setattr(auction_ladder, "MIN_BUYS", TEAMS * SIZE // 2)


def _replay(current, seasons):
    base = ap.priced(DRAFTS, seasons, PROJECTION, current, PAST, "2026-27", TEAMS)
    return ar.board(base, DRAFTS, seasons, [], "2026-27", TEAMS, 1000)


def test_the_coach_of_the_day_expects_the_same_whatever_the_season_brings():
    replay = _replay(CURRENT, SEASONS)
    turned = {p: {**v, "pts": 500 - v["pts"]} for p, v in CURRENT.items()}
    other = _replay(turned, {**SEASONS, "2026-27": {p: (v["pos"], v["pts"]) for p, v in turned.items()}})
    expects = lambda r: {p: v["week"] for p, v in r["coach"]["players"].items()}  # noqa: E731
    assert expects(replay) == expects(other) and replay["came"] != other["came"]
    seasons = {s["season"] for g in replay["grades"]["players"].values() for s in g["seasons"]}
    assert seasons == {"2024-25", "2025-26"} and set(replay["coach"]["last_big"]) <= seasons
    assert [s["bid"] for s in replay["sales"]] == [d["bid"] for d in DRAFTS if d["season"] == "2026-27"]


def test_a_player_who_has_left_the_league_since_is_still_priced_that_day():
    gone = next(d["pid"] for d in DRAFTS if d["season"] == "2026-27")
    replay = _replay({p: v for p, v in CURRENT.items() if p != gone}, SEASONS)
    assert gone in replay["coach"]["players"] and gone in {p["id"] for p in replay["pool"]}


def test_there_is_no_replay_without_an_auction_to_play():
    assert ar.board(None, DRAFTS, SEASONS, [], "2026-27", TEAMS, 1000) is None and tab.replay_for(None) is None


def test_the_replay_gives_back_the_real_auction_and_a_player_taken_costs_his_real_price():
    sync_api = pytest.importorskip("playwright.sync_api")
    replay = _replay(CURRENT, SEASONS)
    # prices a purse of $1,000 can carry
    names = {"m0": "Emperors United", "m1": "Masters xi"}
    replay["sales"] = [{**s, "manager": names[s["manager"]], "bid": 2 + s["bid"] // 10} for s in replay["sales"]]
    replay["rivals"] = None
    coach = {**tab.coach_for(replay, None), "replay": tab.replay_for(replay)}
    html = tab.with_coach(REAL_SIMULATOR.read_text(encoding="utf-8"), coach)
    with sync_api.sync_playwright() as p:
        page = p.chromium.launch().new_page()
        page.set_content(html)
        play = lambda what: page.locator(f"[data-play={what}]").click()  # noqa: E731
        page.locator("#replayBtn").click()
        play("end")
        sold = page.evaluate("STATE.log.slice().reverse().map(l => [l.id, l.winner, l.price])")
        assert sold == [[s["id"], s["manager"], s["bid"]] for s in replay["sales"]] and len(sold) == TEAMS * SIZE
        page.locator("#replayBtn").click()  # back, and in again from the first sale
        page.locator("#replayBtn").click()
        first = replay["sales"][0]
        second = replay["sales"][1]
        play("take")
        play("take")  # the other manager's that day
        log = "STATE.log.map(l => [l.winner, l.price])"
        assert page.evaluate(log) == [["Emperors United", second["bid"]], ["Emperors United", first["bid"]]]
        page.locator("#coachUndo").click()
        play("pass")
        assert page.evaluate(log)[0] == ["Masters xi", second["bid"]]
        page.locator("#coachUndo").click()
        page.locator("#coachUndo").click()
        play("pass")  # yours that day: nobody pays for him
        assert page.evaluate("[STATE.pickNo, ...MGR_ORDER.map(picksMade)]") == [1] + [0] * 10
        page.locator("#coachUndo").click()
        assert page.evaluate("[STATE.pickNo, STATE.current]") == [0, first["id"]]
        play("pass")
        play("pass")
        assert "Masters xi" in page.locator("#squadGrid").inner_text()
