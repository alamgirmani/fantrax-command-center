"""The Draft Room tab: the player guide, and the live coach added to the draft-day simulator."""

import importlib
from html import escape

import pytest

from kbp.analytics import auction_ladder as al
from kbp.analytics import auction_prices
from kbp.analytics.auction_given import Given
from kbp.analytics.auction_phase import PHASES
from kbp.render.jinja_env import ENV
from tests.test_auction_prices import CURRENT, DRAFTS, PAST, PROJECTION, SEASONS, SIZE, TEAMS

tab = importlib.import_module("kbp.render.tabs.draft_room")


@pytest.fixture(scope="module")
def board():
    return auction_prices.board(Given(DRAFTS, SEASONS, PROJECTION, CURRENT, PAST, "2026-27", TEAMS), 1000, {})


def _page(board):
    return ENV.get_template("draft_room.html.j2").render(
        p=None, ap=board, levels=al.LEVELS, phases=PHASES, rules=al.rules(), simulator=None
    )


def test_the_simulator_holds_the_guide_and_the_card_says_how_it_works(board):
    told = [{"key": "steal", "n": 3, "paid": 90.0, "back": 1.6, "flop": 0.4}]
    html = ENV.get_template("draft_room.html.j2").render(
        p=None, ap={**board, "coloured": told}, levels=al.LEVELS, phases=PHASES, rules=al.rules(), simulator=None
    )
    assert html.count('class="card"') == 1 and "Do the colours hold?" in html and "is a choice, not a finding" in html
    assert "Do the colours hold?" not in _page(None)
    players = tab.coach_for(board, None)["players"]
    assert players and all(al.level(p["bands"], 1) in al.LEVELS and "career" in p for p in players.values())


def _simulator(board):
    """The page with one player more than the coach knows, whose name tries to end the script."""
    players = [
        {"id": r["pid"], "player": f"Player {r['pid']}", "team": "ARS", "pos": r["pos"]} for r in board["players"]
    ]
    players.append({"id": "new", "player": "New </script> Signing", "team": "MCI", "pos": "F"})
    some = {"n": 4, "beat": 1, "star": 1, "steady": 2}
    new = {"low": 2, "middle": 9, "high": 44, "most": 300, **some, "cheap": some, "dear": some}
    buy = {"name": "Old Buy", "bid": 9, "gave": 5.0}
    squad = {"manager": "m1", "players": 2, "spent": 10, "all": 9.0, "eleven": 8.0, "best": [buy], "worst": [buy]}
    past = {"2024-25": {"season": "2024-25", "squads": [], "back": [squad], "held": [], "weeks": None, "cheap": 25}}
    return tab.simulator({**tab.coach_for(board, None), "unknown": new}, players, ["m0", "m1"], past)


def test_everybody_on_the_list_can_be_named():
    live = {
        "a": {"name": "A", "team": "X", "pos": "M", "points": 9.0},
        "b": {"name": "B", "team": "X", "pos": "G", "points": 0},
    }
    assert tab.pool(live)[1:] == [{"id": "b", "player": "B", "team": "X", "pos": "G"}] and len(tab.pool(live)) == 2


def test_the_simulator_fits_one_window_and_records_only_what_is_typed(board, tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    html, first = _simulator(board), board["players"][0]["pid"]
    assert html.count("</script>") == 2  # a name cannot end the script
    with sync_api.sync_playwright() as p:
        page = p.chromium.launch().new_page(viewport={"width": 1440, "height": 640})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())
        shell = (
            "<html data-theme='dark'><iframe id='f' style='width:1400px;height:600px' srcdoc=\"%s\"></iframe></html>"
        )
        (tmp_path / "app.html").write_text(shell % escape(html), encoding="utf-8")
        page.goto((tmp_path / "app.html").as_uri())
        sim, inner = page.frame_locator("#f"), page.query_selector("#f").content_frame()
        sim.locator(f'#browseList .put[data-id="{first}"]').click()
        assert inner.evaluate("document.documentElement.scrollHeight <= innerHeight")
        went = ", ".join(f"${d['bid']:.0f}" for d in reversed(DRAFTS) if d["pid"] == first)
        past = [f"${d['bid']:.0f}" for d in reversed(DRAFTS) if d["pid"] == first]
        assert went and sim.locator("#block .own .lv").all_inner_texts() == past  # his own buys, the latest first
        assert sim.locator(f'#browseList tr[data-id="{first}"] .went').inner_text() == went
        assert inner.evaluate("document.documentElement.dataset.theme") == "dark"  # the app's own
        for typed in ("", "9999"):  # no price, and more than anybody may pay
            sim.locator("#price").fill(typed)
            sim.locator("#sell").click()
            assert inner.evaluate("STATE.log.length") == 0 and "Not recorded" in sim.locator("#toast").inner_text()
        told = "everyTime({paid: [41, 47, 44]}, %s)"
        assert inner.evaluate(told % 23) == "the league paid $41 to $47 in all 3 auctions, so he may well cost more"
        assert inner.evaluate(told % 45) == "" and inner.evaluate("everyTime({paid: [201, 201]}, 25)") == ""
        sim.locator("#winner").select_option("m1")
        sim.locator("#price").fill("40")
        sim.locator("#price").press("Enter")
        now = "MANAGERS.map(m => [m, money(m), squad(m).map(s => s.id)])"
        assert inner.evaluate(now) == [["m0", 1000, []], ["m1", 960, [first]]]
        assert first in sim.locator("#squads").inner_text()
        page.reload()  # as after a crash: the sale is still there
        inner = page.query_selector("#f").content_frame()
        assert "Picked up where you left off" in sim.locator("#where").inner_text()
        assert inner.evaluate(now) == [["m0", 1000, []], ["m1", 960, [first]]]
        sim.locator("#undo").click()
        assert inner.evaluate(now) == [["m0", 1000, []], ["m1", 1000, []]] and inner.evaluate("STATE.current") == first
        # the report opens by itself once every squad is full
        fill = """() => { while (MANAGERS.some(m => places(m) > 0)) {
            const wanted = MANAGERS.some(m => places(m) > 0 && missing(m).includes('G'));
            putUp((free().find(p => p.pos === 'G' && wanted) || free()[0]).id);
            el('winner').value = MANAGERS.find(m => places(m) > 0); el('price').value = 1; sell(); } }"""
        inner.evaluate(fill)
        report = sim.locator("#report")
        assert report.is_visible() and "Every squad side by side" in report.inner_text()
        assert "chances and not places" in report.inner_text()
        best = inner.evaluate("chances(MANAGERS.map(squad)).map(c => [c.all.best, c.all.low < c.all.high])")
        assert sum(b for b, _ in best) == pytest.approx(1) and all(wide for _, wide in best)
        assert report.locator(".squad").count() == TEAMS and report.locator(".squad .lv").count() == TEAMS * SIZE
        sim.locator("#report-close").click()
        sim.locator("#reset").click()
        assert (
            sim.locator("#report-open").is_disabled()
            and inner.evaluate("JSON.parse(localStorage.getItem(KEY)).log") == []
        )
        sim.locator("#which").select_option("2024-25")
        sim.locator("#report-open").click()
        assert "What came of it" in report.inner_text() and "Old Buy" in report.inner_text()
        sim.locator("#report-close").click()
        sim.locator("#search").fill("signing")
        assert "Unknown" in sim.locator("#browseList").inner_text()
        sim.locator('#browseList .put[data-id="new"]').click()
        assert "no colour" in sim.locator("#block").inner_text() and not errors
