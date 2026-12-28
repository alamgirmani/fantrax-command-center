"""What the page's own scripts do when somebody uses it. The text the templates write is pinned by test_page_text.py
and the simulator's prices by test_simulator.py; here the buttons, keys, menus and the pointer are used as a person
would, and what the page then says is compared with an approved copy (tests/fixtures/golden/page_use_*.txt)."""

import importlib
import json
from html import escape
from itertools import pairwise
from types import SimpleNamespace

import numpy as np
import pytest

from kbp import build
from kbp.ingest import loaders
from kbp.render.command_center import _script
from tests import page_text

sync_api = pytest.importorskip("playwright.sync_api")
NEEDS = {module: needs for module, _, _, needs in build.TABS}
PLAYED = "2026-27"
SHOWN = range(12, 180, 14)  # the picks the coach, the block and the room are read at
ROOM = (26, 124)  # and those the room is read at
LEFT_OUT = "#guide, #report, #toast, #bar .row, #block .row, script, style"  # read on their own, or the same every time


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        yield p.chromium.launch()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    yield page
    page.close()
    assert errors == []


def tab(name, boards, lg):
    """One tab as it stands in the command center, shown."""
    whose = SimpleNamespace(league=lg)
    html = importlib.import_module(f"kbp.render.tabs.{name}").build_page(whose, {n: boards[n] for n in NEEDS[name]})
    return html.replace(" hidden>", ">", 1)


def shown(page, css):
    """The words of what `css` finds, without what is hidden."""
    return page.locator(css).locator("visible=true").all_inner_texts()


# ---- the command center around the tabs -------------------------------------------------------------------------

SHELL = """<header><select id="ccViewer" data-league="x" data-default=""><option value=""></option></select>
<button id="ccThemeToggle"></button></header><nav id="mainTabNav" data-first="a" data-neutral="b">%s</nav>%s"""


def _shell():
    keys = "abc"
    buttons = "".join(f'<button class="main-tab-btn" id="tabbtn-{k}" data-tab="{k}">{k}</button>' for k in keys)
    panels = "".join(f'<section id="tab-{k}" class="main-tab-panel" hidden>panel {k}</section>' for k in keys)
    return SHELL % (buttons, panels) + _script("shell.js")


def test_the_arrow_keys_home_and_end_move_between_the_tabs(page):
    page.set_content(_shell())
    now = """() => [document.querySelector('section:not([hidden])').id, document.querySelector('.active').dataset.tab,
        document.querySelector('[aria-selected=true]').dataset.tab, document.querySelector('nav [tabindex="0"]').id]"""

    def at(key):
        return [f"tab-{key}", key, key, f"tabbtn-{key}"]

    assert page.evaluate(now) == at("b")
    page.click("#tabbtn-a")
    for key, then in (
        ("ArrowLeft", "c"), ("ArrowRight", "a"), ("ArrowRight", "b"), ("ArrowLeft", "a"), ("End", "c"), ("Home", "a"),
        ("x", "a"),
    ):  # fmt: skip
        page.keyboard.press(key)
        assert page.evaluate(now) == at(then), key
        assert page.evaluate("document.activeElement.dataset.tab") == then  # and the key goes on from there
    assert page.locator("section:visible").count() == 1 == page.locator(".active").count()


@pytest.mark.parametrize("first", ["dark", "light"])
def test_the_theme_button_names_the_mode_it_switches_to(page, first):
    other = {"dark": "light", "light": "dark"}
    page.emulate_media(color_scheme=first)
    page.set_content(_shell())
    toggle = page.locator("#ccThemeToggle")
    said = {"dark": ("Light mode", "true"), "light": ("Dark mode", "false")}  # by the theme that shows

    def now():
        page.evaluate("new Promise(done => setTimeout(done, 80))")  # a change of the system is heard of a little late
        return toggle.inner_text(), toggle.get_attribute("aria-pressed")

    assert now() == said[first]
    page.emulate_media(color_scheme=other[first])  # the system changes, and nobody has chosen yet
    assert now() == said[other[first]]
    toggle.click()
    assert now() == said[first] and page.locator(f"html[data-theme={first}]").count() == 1
    page.emulate_media(color_scheme=first)
    assert now() == said[first]
    page.emulate_media(color_scheme=other[first])  # a choice stands over the system
    assert now() == said[first]


# ---- tables, tooltips ----------------------------------------------------------------------------------------------


def _table(cells, more=""):
    rows = "".join(f"<tr><td>{name}</td><td>{cell}</td></tr>" for name, cell in cells)
    head = f"<thead><tr><th>Name</th><th{more}>Value</th></tr></thead>"
    return f'<table class="data-table">{head}<tbody>{rows}</tbody></table>{_script("page.js")}'


def _sorted(page, cells, more=""):
    """The names after one click on the heading, and after another."""
    page.set_content(_table(cells, more))
    out = []
    for _ in range(2):
        page.locator("th").nth(1).click()
        out.append("".join(page.locator("td:first-child").all_inner_texts()))
    assert page.locator("th[aria-sort]").count() == 1
    return out


def test_blanks_stay_last_and_ties_keep_their_order_both_ways(page):
    cells = [("a", "&mdash;"), ("b", "2"), ("c", ""), ("d", "5"), ("e", "2"), ("f", "&middot;")]
    assert _sorted(page, cells) == ["dbeacf", "bedacf"]


def test_a_column_is_read_as_the_numbers_it_shows(page):
    cells = [("a", "$1,200"), ("b", "-3.5"), ("c", "+2"), ("d", "&minus;$40"), ("e", ".5"), ("f", "~7%"), ("g", "#3")]
    assert _sorted(page, cells) == ["afgcebd", "dbecgfa"]
    assert _sorted(page, cells, ' data-sort="asc"') == ["dbecgfa", "afgcebd"]  # where low is good, low comes first
    assert _sorted(page, [("a", "GW10"), ("b", "GW9"), ("c", "gw1")]) == ["cba", "abc"]


def test_only_a_plain_table_of_three_rows_or_more_can_be_sorted(page):
    three = [("a", "1"), ("b", "3"), ("c", "2")]
    assert _sorted(page, three)[0] == "bca"
    for html in (
        _table(three[:2]),
        _table(three).replace("data-table", "data-table fixed"),
        _table(three).replace("<thead>", "<thead><tr><th>over</th><th>two</th></tr>"),
        _table(three).replace("</tbody>", "</tbody><tbody><tr><td>x</td><td>9</td></tr></tbody>"),
    ):
        page.set_content(html)
        page.locator("th").last.click()
        assert page.locator("[aria-sort], [tabindex]").count() == 0
    page.set_content(_table(three))
    assert page.locator("th[tabindex='0']").count() == 2
    page.locator("th").last.press("Space")
    assert page.locator("td").first.inner_text() == "b"
    page.locator("th").last.press("a")
    assert page.locator("td").first.inner_text() == "b"


def test_a_tooltip_stays_beside_the_pointer_and_inside_the_window(page):
    mark = '<b data-tip="the details" style="position:fixed;%s">mark</b>'
    corners = mark % "left:100px;top:100px" + mark % "right:0;bottom:0"
    page.set_content(f'<style>.ch-tip{{position:fixed}}</style><div class="ch">{corners}</div>{_script("page.js")}')
    tip = page.locator(".ch-tip")
    box = page.locator("b").first.bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    near = tip.bounding_box()
    assert (near["x"], near["y"]) == (box["x"] + 19, box["y"] + 21) and tip.inner_text() == "the details"
    page.mouse.move(1396, 896)
    far = tip.bounding_box()
    assert far["x"] + far["width"] <= 1393 and far["y"] + far["height"] <= 893 and far["x"] > 1200 and far["y"] > 800
    page.mouse.move(600, 400)
    assert not tip.is_visible()


def test_the_buy_nearest_the_pointer_is_named_when_it_is_within_reach(page, page_boards, lg):
    page.set_content(tab("auction", page_boards, lg))
    chart = page.locator("svg:has([data-tip])").first
    chart.scroll_into_view_if_needed()
    marks = chart.locator("[data-tip]")
    places = marks.evaluate_all("""all => all.map(m => { const r = m.getBoundingClientRect();
        return {x: r.x + r.width / 2, y: r.y + r.height / 2, says: m.dataset.tip}; })""")
    frame = chart.bounding_box()
    tip = page.locator(".card", has=chart).locator(".tip")

    def gap(p, x, y):
        return ((p["x"] - x) ** 2 + (p["y"] - y) ** 2) ** 0.5

    asked = 0
    for right in range(5, 100, 9):
        for down in range(5, 100, 9):
            x, y = round(frame["x"] + frame["width"] * right / 100), round(frame["y"] + frame["height"] * down / 100)
            near = sorted(places, key=lambda p: gap(p, x, y))
            if gap(near[1], x, y) - gap(near[0], x, y) < 0.5 or abs(gap(near[0], x, y) - 16) < 0.5:
                continue  # too close to call
            page.mouse.move(x, y)
            assert tip.is_visible() == (gap(near[0], x, y) < 16)
            if tip.is_visible():
                asked += 1
                assert tip.inner_text().split() == near[0]["says"].split()
                at = tip.bounding_box()
                assert at["y"] - y == pytest.approx(16, abs=2) and at["x"] <= x + 16
    assert asked > 3
    page.mouse.move(places[0]["x"], places[0]["y"])
    assert tip.is_visible()
    page.mouse.move(1, 1)
    assert not tip.is_visible()


# ---- the tabs' own buttons -----------------------------------------------------------------------------------------


BARS = """all => all.map(c => [c.querySelector('span').innerText, c.dataset.tip,
    [...c.querySelectorAll('i')].map(i => i.className + ' ' + i.style.height).join(', ')].join(' | '))"""
CELLS = "all => all.map(r => [...r.cells].map(c => c.innerText).join(' | '))"


def test_what_a_club_would_gain_is_what_was_approved(page, page_boards, lg):
    """Every level of finishing and of stopping shots, for the first club of the table and the last."""
    page.set_content(tab("premier", page_boards, lg))
    out = []
    clubs = [r["club"] for r in page_boards["premier"]["what_if"]["clubs"]]
    for club, finishing, stopping in (
        (clubs[0], "average", "own"), (clubs[0], "own", "own"), (clubs[-1], "own", "best"), (clubs[-1], "best", "best"),
    ):  # fmt: skip
        page.select_option("#plClub", club)
        page.click(f'[data-pick="finishing"] [data-level="{finishing}"]')
        page.click(f'[data-pick="stopping"] [data-level="{stopping}"]')
        on = page.locator("#plWhatIf .on").all_inner_texts()
        assert on == page.locator('#plWhatIf [aria-pressed="true"]').all_inner_texts()
        bars = page.locator("#plPlaces > div").evaluate_all(BARS)
        said = [*page.locator("#plWhatIf .chip-btn").all_inner_texts(), page.inner_text("#plSays")]
        rows = page.locator("#plCase tr").evaluate_all(CELLS)
        out += [f"==== {club}: {', '.join(on)} ====", *said, *rows, *bars]
    page_text.approved("use_what_if", "\n".join(out) + "\n")


def test_every_picker_of_the_league_tables_shows_its_own_panel_alone(page, page_boards, lg):
    page.set_content(tab("league_tables", page_boards, lg))
    for picker, panels, key, name in (
        ("#ltPicker", ".lt-week", "gw", "lt-"), ("#ltAllPicker", ".lt-all", "view", "lta-"),
        ("#ltProjPicker", ".lt-proj", "table", "ltp-"),
    ):  # fmt: skip
        buttons = page.locator(f"{picker} .chip-btn")
        assert buttons.count() > 1
        for i in (buttons.count() - 1, 0):
            buttons.nth(i).click()
            wanted = name + buttons.nth(i).get_attribute(f"data-{key}")
            assert page.locator(panels).evaluate_all("all => all.filter(p => !p.hidden).map(p => p.id)") == [wanted]
            for mark in (".on", "[aria-pressed=true]"):
                assert page.locator(f"{picker} {mark}").all_inner_texts() == [buttons.nth(i).inner_text()]


def test_the_players_buttons_and_words_narrow_the_list_together(page, page_boards, lg):
    page.set_content(tab("fairvalue_efficiency", page_boards, lg) + _script("page.js"))
    rows = page_boards["player_forecast"]["players"]
    bar = page.locator(".players-pick").first
    listed = """() => [...document.querySelector('.players-pick').closest('.card')
        .querySelectorAll('tbody tr[data-pos]:not([hidden])')].map(r => r.cells[0].innerText)"""

    def told(hold):
        n = sum(1 for r in rows if hold(r))
        assert bar.locator("span").inner_text() == f"{n} player" + ("" if n == 1 else "s")
        assert len(page.evaluate(listed)) == n
        return n

    assert told(lambda r: True) == len(rows)
    assert not bar.locator("[data-who=mine]").is_visible()  # nobody's until a team is chosen
    page.evaluate("who => { document.documentElement.dataset.viewer = who; }", lg.user_team)
    bar.locator("[data-who=mine]").click()
    told(lambda r: r["owner"] == lg.user_team)
    page.evaluate("who => { document.documentElement.dataset.viewer = who; }", lg.managers[3])
    page.wait_for_function("n => document.querySelector('.players-pick span').innerText.startsWith(n + ' ')",
                           arg=sum(r["owner"] == lg.managers[3] for r in rows))  # fmt: skip
    told(lambda r: r["owner"] == lg.managers[3])
    bar.locator("[data-who=wire]").click()
    told(lambda r: r["owner"] == "wire")
    bar.locator("[data-who=all]").click()
    bar.locator("[data-label=less]").click()
    assert 1 < told(lambda r: "less" in r["labels"]) < len(rows)
    bar.locator("[data-pos=M]").click()
    told(lambda r: "less" in r["labels"] and r["pos"] == "M")
    assert sorted(bar.locator(".on").all_inner_texts()) == sorted(bar.locator("[aria-pressed=true]").all_inner_texts())
    assert bar.locator(".on").count() == 3  # one of each row of buttons
    bar.locator("[data-label='']").last.click()
    owner = next(r["owner"] for r in rows if r["owner"] not in ("wire", lg.user_team))
    bar.locator("input").fill(f"  {owner.upper()} ")
    told(lambda r: r["pos"] == "M" and r["owner"] == owner)
    bar.locator("[data-pos='']").first.click()
    bar.locator("input").fill(rows[0]["name"])
    told(lambda r: rows[0]["name"].lower() in r["name"].lower())
    assert page.evaluate(listed)[0].startswith(rows[0]["name"])


def test_a_deadline_that_has_passed_says_so(page):
    due, over = '<b class="bl-due" data-deadline="%s">%s</b>', '<p class="bl-over" hidden>locked</p>'
    past, ahead = due % ("2020-01-01T10:00:00Z", "one"), due % ("2999-01-01T10:00:00Z", "two")
    page.set_content(
        f'<div class="before-lock">{over}{past}{ahead}</div><div class="before-lock" id="none">{over}</div>'
        f"{_script('before_lock.js')}"
    )
    assert page.locator(".bl-due").all_inner_texts() == ["one (passed)", "two"]
    assert page.locator(".passed").all_inner_texts() == ["one (passed)"]
    assert not page.locator(".bl-over:visible").count()  # one is still to come, and the other card has none
    page.set_content(f'<div class="before-lock">{over}{past}</div>{_script("before_lock.js")}')
    assert page.locator(".bl-over:visible").count() == 1


# ---- the draft-day simulator -----------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def simulator(page_boards, lg):
    room = importlib.import_module("kbp.render.tabs.draft_room")
    coach = {
        **room.coach_for(page_boards["auction_prices"], page_boards["auction_sim"], page_boards["player_forecast"]),
        "kept": page_boards["auction_kept"],
    }
    html = room.simulator(coach, room.pool(page_boards["projection"]["players"]), lg.managers)
    picks = sorted((d for d in loaders.load_drafts(lg) if d["season"] == PLAYED), key=lambda d: d["pick"])
    return SimpleNamespace(
        html=html, picks=[{k: d[k] for k in ("pid", "name", "pos", "manager", "bid")} for d in picks]
    )


# what is drawn after every sale is left out until the page is read
REPLAY = """picks => { const whole = [drawSquads, drawTips, drawIdeas, drawGuide];
  drawSquads = drawTips = drawIdeas = drawGuide = () => {};
  for (const d of picks) {
    STATE.pool[d.pid] ||= {id: d.pid, player: d.name, pos: d.pos, team: '', sold: false};
    putUp(d.pid); el('winner').value = d.manager; el('price').value = d.bid; sell();
  }
  [drawSquads, drawTips, drawIdeas, drawGuide] = whole; draw(); }"""
READ = """out => { const c = document.body.cloneNode(true); c.querySelectorAll(out).forEach(x => x.remove());
  c.querySelectorAll('[title]').forEach(x => x.append(' {' + x.title + '}')); return c.innerHTML; }"""


PUT_UP = """d => { STATE.pool[d.pid] ||= {id: d.pid, player: d.name, pos: d.pos, team: '', sold: false};
  putUp(d.pid); }"""


def _next(page, d):
    page.evaluate(PUT_UP, d)


def test_the_coach_the_block_and_the_room_say_what_was_approved_all_through_an_auction(page, simulator):
    """With the tooltips, which hold the reasons."""
    page.set_content(simulator.html)
    out, done = [], 0
    for at in SHOWN:
        page.evaluate(REPLAY, simulator.picks[done:at])
        _next(page, simulator.picks[at])
        done = at
        said = page.evaluate(READ, LEFT_OUT if at in ROOM else f"{LEFT_OUT}, #squads")
        out.append(f"==== {at} sold ====\n{page_text.read(said)}")
    page_text.approved("use_auction", "".join(out))


def _guide(page):
    """The first rows of the guide, how many there are, and what its buttons say."""
    rows = page.locator("#browseList tbody tr")
    chips = page.locator("#positions .chip-btn, #colours .chip-btn").all_inner_texts()
    on = page.locator("#positions .on, #colours .on").all_inner_texts()
    first = [" | ".join(r.split("\t")) for r in rows.all_inner_texts()[:3]] or page.locator(
        "#browseList"
    ).all_inner_texts()
    return [f"on: {on}; {rows.count()} rows; {chips}", *(" ".join(r.split()) for r in first)]


def test_the_guides_search_and_buttons_find_what_was_approved(page, simulator):
    page.set_content(simulator.html)
    page.evaluate(REPLAY, simulator.picks[:40])
    page.evaluate("draw()")
    out = ["-- as it opens", *_guide(page)]
    for name, do in (
        ("goalkeepers", lambda: page.click('[data-pos="G"]')),
        ("and Small doubt", lambda: page.click('#colours [data-colour="doubt"]')),
        ("everybody again, Unknown", lambda: (page.click('[data-pos=""]'), page.click('[data-colour="new"]'))),
        ("a club's letters", lambda: (page.click('[data-colour=""]'), page.fill("#search", "ars f"))),
        ("an accent", lambda: page.fill("#search", "GYÖKERES")),
        ("nobody", lambda: page.fill("#search", "zzzz")),
    ):
        do()
        out += [f"-- {name}", *_guide(page)]
    page_text.approved("use_guide", "\n".join(out) + "\n")
    page.evaluate("show.words = ''")
    order = page.evaluate("found().map(x => [-x.now, x.v ? -gives(x.p, x.now) : 0, x.p.player])")
    prices = [o[0] for o in order]
    assert prices == sorted(prices) and len(set(prices)) < len(prices)  # the dearest first, and among equals
    alike = [(a, b) for a, b in pairwise(order) if a[0] == b[0]]
    assert all(a[1] <= b[1] for a, b in alike) and any(a[1] < b[1] for a, b in alike)  # who gives most


def test_the_guide_stays_sorted_as_it_was_when_a_player_is_sold(page, simulator):
    page.set_content(simulator.html)
    heads = page.locator("#browseList th")
    col = heads.all_text_contents().index("Points a week")
    values = f"[...document.querySelectorAll('#browseList tbody tr')].map(r => +r.cells[{col}].innerText)"
    for turn, down in (("descending", True), ("ascending", False)):
        heads.nth(col).click()
        page.evaluate("document.querySelector('#browseList').scrollTop = 90")
        page.evaluate(REPLAY, simulator.picks[:1] if down else simulator.picks[1:2])
        page.evaluate("draw()")
        assert heads.nth(col).get_attribute("aria-sort") == turn
        assert page.evaluate(values) == sorted(page.evaluate(values), reverse=down)
        assert page.evaluate("document.querySelector('#browseList').scrollTop") == 90


FILL = """m => { while (squad(m).length < PLACES) {
    const p = free()[0];
    p.sold = true;
    squad(m).push({id: p.id, player: p.player, pos: p.pos, winner: m, price: 1, n: 0});
  } draw(); }"""


def test_a_sale_is_recorded_refused_and_taken_back_as_was_approved(page, simulator, lg):
    page.on("dialog", lambda d: d.accept())
    page.set_content(simulator.html)
    out = []
    first, second, third = simulator.picks[:3]
    user, rival = lg.user_team, next(m for m in lg.managers if m != lg.user_team)

    def says(name):
        parts = [page.inner_text("#where"), *shown(page, "#toast"), *shown(page, "#verdict"), page.inner_text("#feed")]
        out.append(f"-- {name}\n" + "\n".join(" ".join(x.split()) for x in parts if x))

    def sell(d, who, price):
        page.evaluate("el('toast').hidden = true")  # what it said of the sale before goes by itself, in six seconds
        _next(page, d)
        page.select_option("#winner", who)
        page.fill("#price", str(price))
        says(f"{d['name']}, {price} typed")
        page.click("#sell")
        says(f"sold to {who}")

    says("nothing sold")
    assert page.locator("#undo").is_disabled() and page.locator("#report-open").is_disabled()
    sell(first, rival, "")
    sell(first, rival, 984)
    sell(first, rival, 983)
    sell(second, rival, 2)
    sell(second, user, 5)
    sell(third, user, 900)
    page.click("#undo")
    says("the last sale undone")
    page.click("#clear")
    says("nobody on the block")
    assert page.evaluate("STATE.current") is None
    # a full squad buys nobody else
    page.evaluate(FILL, rival)
    sell(third, rival, 1)
    page.evaluate("el('toast').hidden = true")
    page.click("#reset")
    says("begun again")
    page_text.approved("use_sales", "\n".join(out) + "\n")


def test_the_mind_of_a_manager_is_kept_when_the_page_is_closed(page, simulator, tmp_path):
    """What was sold is there again, whoever was on the block too; what cannot be read is a new auction."""
    file = tmp_path / "auction.html"
    file.write_text(simulator.html, encoding="utf-8")
    page.goto(file.as_uri())
    page.evaluate(REPLAY, simulator.picks[:5])
    _next(page, simulator.picks[5])
    before = page.evaluate(
        "[STATE.log, STATE.current, MANAGERS.map(money), MANAGERS.map(m => squad(m).map(s => s.id))]"
    )
    page.reload()
    now = "[STATE.log, STATE.current, MANAGERS.map(money), MANAGERS.map(m => squad(m).map(s => s.id))]"
    assert page.evaluate(now) == before and "Picked up where you left off" in page.inner_text("#where")
    for gone in (simulator.picks[0]["pid"], "off the list"):  # sold already, or no longer there: nobody is up
        page.evaluate("id => { STATE.current = id; save(); }", gone)
        page.reload()
        assert page.evaluate("[STATE.log.length, STATE.current]") == [5, None]
    page.evaluate(REPLAY, simulator.picks[5:6])
    assert "Picked up" not in page.inner_text("#where")
    for kept in ("{", "null", json.dumps({"log": [{"id": "x", "winner": "nobody", "price": 1}], "current": None})):
        page.evaluate("t => localStorage.setItem(KEY, t)", kept)
        page.reload()
        assert page.evaluate("[STATE.log.length, kept]") == [0, False], kept


def test_the_app_lends_the_simulator_its_theme_and_the_height_it_has_left(page, simulator, tmp_path):
    frame = f'<iframe srcdoc="{escape(simulator.html)}" style="margin-top:100px;border:0"></iframe>'
    app = f"<!DOCTYPE html><html data-theme='dark'><body style='margin:0'>{frame}</body></html>"
    (tmp_path / "app.html").write_text(app, encoding="utf-8")
    page.goto((tmp_path / "app.html").as_uri())
    inner = page.query_selector("iframe").content_frame()
    theme = "document.documentElement.getAttribute('data-theme')"
    height = "document.querySelector('iframe').getBoundingClientRect().height"
    assert inner.evaluate(theme) == "dark" and page.evaluate(height) == 900 - 100 - 6
    page.set_viewport_size({"width": 1400, "height": 600})
    page.wait_for_function(f"{height} === 540")  # it never gets too low to use
    page.evaluate("document.documentElement.setAttribute('data-theme', 'light')")
    inner.wait_for_function(f"{theme} === 'light'")
    page.evaluate("document.documentElement.removeAttribute('data-theme')")
    inner.wait_for_function(f"{theme} === null")


def test_an_auction_without_a_model_of_the_rivals_or_the_newcomers_still_answers(page, simulator):
    """With one past auction nothing is learned of who bids (`rivals`) or of players nobody knew (`unknown`)."""
    page.set_content(simulator.html)
    him = simulator.picks[0]
    page.evaluate("PLAN.rivals = null")
    told = page.evaluate("p => bidders(STATE.pool[p], 10)", him["pid"])
    assert len(told) == 9 and {b["chance"] for b in told} == {1 / 9}
    bare = simulator.html.replace('"unknown": {', '"unknown": null, "was": {', 1)
    assert bare != simulator.html
    page.goto("about:blank")
    page.set_content(bare)
    _next(page, {**him, "pid": "nobody", "name": "New Man"})
    assert "Unknown" in page.inner_text("#block") and page.evaluate("pricesOf(block(), null)").count("<p") == 2
    page.fill("#price", "30")
    assert page.inner_text("#verdict") == ""


def test_players_without_a_record_are_told_as_one_group(page, simulator):
    page.set_content(simulator.html)
    _next(page, {**simulator.picks[0], "pid": "nobody", "name": "New Man"})
    new = page.evaluate("PLAN.unknown")
    told = page.inner_text("#block")
    assert f"{new['n']} players new to the league" in told
    assert "Not bought before." in told
    for price in ("5", "300"):  # whatever he costs
        page.fill("#price", price)
        assert page.inner_text("#verdict") == ""


def test_long_names_are_cut_to_the_two_words_he_is_known_by(page, simulator):
    page.set_content(simulator.html)
    told = {
        "Bruno Miguel Borges Fernandes": ["Bruno Fernandes", "B. Fernandes", "Fernandes"],
        "Joao Pedro Junqueira de Jesus": ["Joao Pedro", "J. Pedro", "Joao Pedro"],  # known by his second name
        "Virgil van Dijk": ["Virgil van Dijk", "V. van Dijk", "van Dijk"],  # short enough as he is
        "Konstantinos Mavropanos": ["Konstantinos Mavropanos", "K. Mavropanos", "Mavropanos"],
        "Alisson": ["Alisson", "Alisson", "Alisson"],
    }
    assert page.evaluate("names => names.map(n => [brief(n), short(n), last(n)])", list(told)) == list(told.values())


def test_the_share_of_better_players_still_to_come_is_read_between_the_stages_as_python_does(page, simulator):
    page.set_content(simulator.html)
    going = page.evaluate("PLAN.going")
    stages = [0.0, *going["parts"], *np.linspace(0.02, 1.2, 40)]
    assert page.evaluate("all => all.map(still)", stages) == pytest.approx(
        list(np.interp(stages, going["parts"], going["still"]))
    )


def test_the_coach_says_who_can_outbid_you_and_who_is_low_on_cash_and_no_more(page, simulator):
    page.set_content(simulator.html)
    assert page.evaluate("tips()") == [page.evaluate("whoCanOutbid(rivals())")]  # everybody still has it all
    spend = (
        "([m, n, left]) => { STATE.managers[m] = {money: left, squad: Array.from({length: n}, () => ({pos: 'M'}))}; }"
    )
    you, one, two = page.evaluate("[USER, ...others().slice(0, 2)]")
    usual = page.evaluate("sum(MANAGERS.map(money)) / seatsLeft()")
    assert usual > 50
    page.evaluate(spend, [one, 8, 100])
    page.evaluate(spend, [two, 8, 500])
    [outbid, low] = page.evaluate("tips()")
    assert "outbid you" in outbid and low == f"<b>Running low on cash:</b> {one} ($100 for 10 places)."
    page.evaluate(spend, [you, 17, 5])
    assert page.evaluate("tips()")[1].startswith("<b>Running low on cash:</b> you ($5 for 1 place), ")
    page.evaluate(spend, [you, 18, 5])
    assert page.evaluate("tips()")[0] == "<b>Your squad is full.</b>"


def test_a_keeper_is_an_idea_like_any_other_once_he_is_what_you_need(page, simulator):
    page.set_content(simulator.html)
    page.evaluate("""() => { squad(USER).push(...[...'DDDMMMF'].map(pos => ({pos, price: 1, id: pos, player: pos})));
                             draw(); }""")
    first = page.evaluate("document.querySelector('#ideas button').dataset.id")
    assert page.evaluate("id => STATE.pool[id].pos[0]", first) == "G"


def test_his_own_record_is_what_the_files_say_and_no_more(page, simulator):
    page.set_content(simulator.html)
    steady, out = page.evaluate("""() => ['steady', 'out'].map(k => Object.keys(PLAN.players).find(id =>
      STATE.pool[id] && PLAN.players[id][k] && PLAN.players[id].games.length === 3))""")
    for pid, words in ((steady, "steady, his weeks lie close"), (out, "Out now: no game for")):
        page.evaluate("id => putUp(id)", pid)
        games = page.evaluate("id => PLAN.players[id].games.map(g => Math.round(g.share * 100) + '%').join(', ')", pid)
        told = page.inner_text("#block")
        assert f"His own record: played {games} of games" in told and words in told
        assert "injur" not in told.lower()


LISTED = """table => Object.fromEntries([...document.querySelectorAll(table)].flatMap(t => {
  const heads = [...t.querySelectorAll('th')].map(h => (h.dataset.head || h.textContent).replace('#', '').trim());
  const said = (c, head) => head === 'Ladder'
    ? [...c.querySelectorAll('.step')].map(s => `${s.title} ${s.textContent}`).join(', ')
    : c.textContent.replace(/\\s+/g, ' ').trim();
  return [...t.querySelectorAll('tbody tr')].map(r =>
    [r.dataset.id, Object.fromEntries(heads.map((h, i) => [h, said(r.cells[i], h)]))]);
}))"""


def test_both_tabs_show_the_same_cost_worth_ladder_and_names(page, simulator, page_boards, lg):
    """Before the first sale. Everybody with a record is on both; the guide lists everybody else on the list too."""
    page.set_content(tab("auction", page_boards, lg))
    auction = page.evaluate(LISTED, "table.prices")
    page.set_content(simulator.html)
    guide = page.evaluate(LISTED, "#browseList table")
    assert len(guide) == page.evaluate("POOL.length") and set(auction) == set(
        page.evaluate("Object.keys(PLAN.players)")
    )
    both = auction.keys() & guide.keys()
    assert len(both) > 0.95 * len(auction)
    assert {guide[pid]["Type"] for pid in guide.keys() - auction.keys()} == {"Unknown"}
    for pid in both:
        ours, theirs = auction[pid], guide[pid]
        assert ours["Type"] == theirs["Type"] and ours["Ladder"] == theirs["Ladder"], ours["Player"]
        assert ours["Worth"].split()[0] == theirs["Worth"], ours["Player"]
        (cost, *phase), (same, *then) = ours["Cost"].split(), theirs["Cost"].split()
        assert abs(int(cost[1:]) - int(same[1:])) <= 1 and phase == then, ours["Player"]


def test_nobody_is_good_to_name_now_and_good_later_too(page, simulator):
    page.set_content(simulator.html)
    judged = """() => { board.at = -1; const start = bargainsStart(); return Object.fromEntries(onOffer().map(x =>
      [x.p.id, [x.now, namedAt(x.p, start), goodTo(x.v), anyPrice(x.v)]])); }"""

    def good(row):
        now, _, worth, always = row
        return always or round(now) <= worth

    def later(row):
        _, then, worth, _ = row
        return not good(row) and then is not None and round(then) <= worth

    # two to buy now, two who come within their worth later, two never worth it, and nobody else left
    told = page.evaluate(judged)
    kinds = (good, later, lambda r: not good(r) and not later(r))
    kept = [pid for kind in kinds for pid in [p for p, r in told.items() if kind(r)][:2]]
    assert len(kept) == 6
    page.evaluate("ids => { free().forEach(p => { p.sold = !ids.includes(p.id); }); draw(); }", kept)
    lists = page.evaluate("""() => { const out = {}; let name = '';
      for (const x of el('ideas').children) {
        if (x.tagName === 'H3') out[name = x.textContent] = [];
        else out[name].push(...[...x.querySelectorAll('.put-up')].map(b => b.dataset.id));
      }
      return out; }""")
    left = page.evaluate(judged)
    ours, waiting = set(lists["Name for you"]), set(lists["Too dear now, good later"])
    most = page.evaluate("most(USER)")
    assert ours == {p for p, r in left.items() if good(r) and r[0] <= most} and not ours & waiting
    assert waiting == {p for p, r in left.items() if later(r)}
    page.evaluate("MANAGERS.forEach(m => { STATE.managers[m].money *= 0.15; }); draw()")  # the bargains have started
    assert "Too dear now" not in page.inner_text("#ideas") and "Name for you" in page.inner_text("#ideas")


def test_the_price_list_is_narrowed_by_position_type_and_name(page, page_boards, lg):
    page.set_content(tab("auction", page_boards, lg))
    shown = "() => [...document.querySelectorAll('.prices tbody tr:not([hidden])')].map(r => r.dataset.pos)"
    everybody = page.evaluate(shown)
    assert len(everybody) == len(page_boards["auction_prices"]["players"]) + len(
        page_boards["auction_prices"]["keepers"]
    )
    page.click('.players-pick [data-pos="G"]')
    assert set(page.evaluate(shown)) == {"G"} and "keepers" not in page.inner_text(".players-pick span")
    page.click('.players-pick [data-pos=""]')
    page.click('.players-pick [data-label="star"]')
    stars = sum(r["type"] == "star" for r in page_boards["auction_prices"]["players"])
    assert len(page.evaluate(shown)) == stars and page.inner_text(".players-pick span").startswith(f"{stars} player")
    page.click('.players-pick [data-label=""]')
    page.fill(".players-pick input", page_boards["auction_prices"]["players"][0]["name"])
    assert len(page.evaluate(shown)) == 1


def test_the_price_list_tells_the_buyer_from_the_owner_and_yours_are_those_you_have_now(page, page_boards, lg):
    page.set_content(tab("auction", page_boards, lg))
    listed = page.evaluate(LISTED, "table.prices")
    rows = [r for k in ("players", "keepers") for r in page_boards["auction_prices"][k]]
    for r in rows:
        bought, owner = (next(v for k, v in listed[r["pid"]].items() if k.startswith(w)) for w in ("Auction", "Owner"))
        assert owner == ("free" if r["owner"] == "wire" else r["owner"])
        paid = r["last_price"]
        assert bought == "\u2014" if paid is None else bought.startswith(f"${paid:.0f} ") and r["last_owner"] in bought
    assert any(r["last_owner"] and r["owner"] not in ("wire", r["last_owner"]) for r in rows)  # traded or claimed since
    page.evaluate("who => { document.documentElement.dataset.viewer = who; }", lg.user_team)
    page.evaluate("document.querySelector('[data-who=mine]').hidden = false")
    page.click(".players-pick [data-who=mine]")
    mine = page.evaluate(
        "() => [...document.querySelectorAll('.prices tbody tr:not([hidden])')].map(r => r.dataset.id)"
    )
    assert set(mine) == {r["pid"] for r in rows if r["owner"] == lg.user_team} and mine


def test_the_block_asks_why_nobody_has_bought_a_player_of_a_large_worth(page, simulator):
    page.set_content(simulator.html)
    find = """bought => Object.keys(PLAN.players).find(id => STATE.pool[id] && !anyPrice(PLAN.players[id]) &&
      goodTo(PLAN.players[id]) >= PLAN.held.big && Boolean(PLAN.bought[id]) === bought)"""
    for bought in (False, True):
        page.evaluate("id => putUp(id)", page.evaluate(find, bought))
        told = page.inner_text("#block")
        assert ("Ask why nobody has bought him" in told) is not bought
        assert "if the room buys him; in past auctions it was" in told


def test_a_range_under_the_price_is_told_as_one(page, simulator):
    page.set_content(simulator.html)
    said = """n => { STATE.log = Array.from({length: n}, (_, i) => ({n: i, id: 'x' + i, price: 1}));
                     return landsUnder(); }"""
    assert page.evaluate(said, 0) is False and page.evaluate(said, 175) is True


def test_worth_stands_beside_the_price_now_in_the_guide(page, simulator):
    page.set_content(simulator.html)
    assert page.evaluate("[...document.querySelectorAll('#browseList th')].slice(0, 5).map(h => h.dataset.head)") == [
        "", "Player", "#Cost now", "#Worth", "Ladder",
    ]  # fmt: skip
    cells = page.evaluate("unknownCells({p: {id: 'nobody'}}, columns().map(([head]) => head))")
    assert len(cells) == page.evaluate("columns().length") and "Unknown" in cells[3]
