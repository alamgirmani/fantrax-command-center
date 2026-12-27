"""The shared charts (kbp.render.charts) and the script every page carries (templates/page.js)."""

import itertools
import random
import re

from kbp.analytics import behaviour_board as bb
from kbp.render import charts
from kbp.render.jinja_env import TEMPLATES

ROWS = [
    {"n": "A&B", "v": 4.0, "w": {"lo": 1, "hi": 6}},
    {"n": "Me", "v": -2.0, "w": {"lo": -3, "hi": 0}},
    {"n": "none", "v": None, "w": None},
]


def test_bars_ranges_and_pairs_draw_what_the_rows_say():
    html = charts.bars(ROWS, "n", "v", "Title", pick=True)
    assert (
        "A&amp;B: 4.0" in html
        and "none" not in html
        and html.count('data-mgr="Me"') == 1
        and 'data-mgr="A&amp;B"' in html
    )
    assert "left:33.3%;width:66.7%" in html and 'ch-bar down" style="left:0.0%;width:33.3%' in html  # one shared zero
    band = charts.ranges(ROWS, "n", "w.lo", "v", "w.hi", "T")
    assert "most likely 1 to 6" in band and band.count("ch-band") == 2 and "ch-likely" not in band
    inner = charts.ranges(ROWS, "n", "w.lo", "v", "w.hi", "T", likely=("v", "w.hi"))
    assert "4 to 6 half the time, 1 to 6 four times in five" in inner and inner.count("ch-likely") == 2
    two = [{"n": "x", "a": 2.0, "b": 5.0}]
    assert ">+3.0<" in charts.pairs(two, "n", "a", "b", ("a", "b"), "T")
    assert ">-3.0<" in charts.pairs(two, "n", "a", "b", ("a", "b"), "T", lead=True)
    assert ">+0<" in charts.pairs([{"n": "x", "a": 2.2, "b": 2.0}], "n", "a", "b", ("a", "b"), "T", fmt="0")  # never -0
    split = charts.shares([{"n": "g", "x": 0.95, "y": 0.05}], "n", [("x", "win"), ("y", "loss")], "T")
    assert ">95%<" in split and ">5%<" not in split and "loss 5%" in split  # too thin for its number: pointing tells it


def test_names_keep_clear_of_each_other_and_of_every_dot():
    """Fourteen players anywhere on the plot: hardly ever is there no free place near a dot, and all stay inside."""
    rng, over = random.Random(0), 0
    for _ in range(200):
        spots = [
            (round(rng.uniform(46, 700), 1) + 8, round(rng.uniform(14, 268), 1) + 4, f"Player {i}") for i in range(14)
        ]
        names = [box for box, _end in charts._beside(spots)]
        over += sum(charts._over(a, b) for a, b in itertools.combinations(names, 2))
        over += sum(charts._over(name, charts._dot(x, y)) for name in names for x, y, _who in spots)
        assert all(charts.PLOT[0] <= a and b <= charts.PLOT[1] + 6 for a, _y, b in names)
    assert over <= 4


def test_one_point_is_drawn():
    """The first gameweek of a season: one value each way, and still an axis to put it on."""
    html = charts.lines([{"name": "Me", "points": [(1, 3)]}], "gameweek", "points", "T", pick=True)
    assert html.count("ch-point") == 1 and "nan" not in html
    for v in (0.0, 1.0, 3.0, 87.25):
        ticks = charts._ticks(v, v)
        assert len(ticks) >= 2 and ticks[0] <= v <= ticks[-1]


def test_lines_and_scatters_keep_every_mark_inside_and_labels_apart():
    told = [{"name": n, "points": [(1, 0), (2, k)]} for k, n in enumerate(("a", "Me", "c"), 1)]
    html = charts.lines(told, "week", "points", "T", pick=True)
    assert html.count("ch-line ch-rest") == 3 and html.count("<g data-mgr=") == 3
    assert charts.lines(told, "week", "points", "T").count("<polyline") == 3
    dots = [{"n": f"club {k}", "x": 1 + k / 1000, "y": 1.0} for k in range(4)] + [{"n": "far", "x": 9, "y": 9}]
    html = charts.scatter(dots, "n", "x", "y", "x", "y", "T", middle=(5, 5), corners=["p", "q", "r", "s"])
    places = re.findall(r'class="ch-who" x="([\d.]+)"[^>]* y="([\d.]+)"', html)[:4]
    assert len(set(places)) == 4 and html.count("ch-corner") == 4
    assert all(charts.PLOT[0] <= float(x) <= charts.PLOT[1] for x in re.findall(r'ch-spot" cx="([\d.]+)"', html))


def test_the_name_of_a_quarter_makes_way_for_a_name_in_its_corner():
    def corners(low):
        dots = [{"n": "Somebody", "x": low, "y": low}, {"n": "a", "x": 0, "y": 9}, {"n": "b", "x": 9, "y": 0}]
        html = charts.scatter(dots, "n", "x", "y", "x", "y", "T", middle=(5, 5), corners=["p", "q", "little", "s"])
        name = float(re.findall(r'class="ch-who" [^>]*y="([\d.]+)"[^>]*>Somebody', html)[0])
        return name, float(re.findall(r'y="([\d.]+)"[^>]*class="ch-corner">little', html)[0])

    (name, corner), (_, alone) = corners(0.0), corners(4.0)
    assert alone == charts.PLOT[3] - 6 and corner < alone and abs(name - corner) >= charts.CLOSE


def test_nothing_to_draw_draws_nothing():
    calls = [
        charts.bars([], "n", "v", "T"),
        charts.ranges([], "n", "a", "b", "c", "T"),
        charts.lines([], "x", "y", "T"),
        charts.pairs([], "n", "a", "b", ("a", "b"), "T"),
        charts.shares([], "n", [("a", "a")], "T"),
        charts.scatter([], "n", "x", "y", "x", "y", "T"),
    ]
    assert set(calls) == {""} and charts.wash(0) == charts.wash(None) == "" and "--dn:55%" in charts.wash(-1)


def test_the_managers_fall_into_four_kinds_at_the_leagues_middle():
    rows = [
        {"manager": m, "moves": v, "paid": p, "average": a}
        for m, v, p, a in (("a", 40, 0.9, 100), ("b", 30, 0.1, 90), ("c", 5, 0.8, 80), ("d", 4, 0.2, 70))
    ]
    k = bb.kinds(rows)
    assert [g["managers"] for g in k["groups"]] == [["a"], ["b"], ["c"], ["d"]] and k["groups"][0]["average"] == 100
    assert bb.kinds([])["groups"] == []


PAGE = """<div class="card"><div class="views"><button class="chip-btn on" data-view="one">1</button>
<button class="chip-btn" data-view="two">2</button></div>
<p data-panel="one">one</p><p data-panel="two" hidden>two</p></div>
<div class="ch"><b data-tip="the details">mark</b></div>
<table class="data-table" id="t"><thead><tr><th>Name</th><th>Money</th><th>Change</th></tr></thead><tbody>
<tr><td>GW10</td><td>$1,200</td><td>-3.5</td></tr><tr><td>GW9</td><td>$90</td><td>+2</td></tr>
<tr><td>GW1</td><td>&mdash;</td><td>\u22124</td></tr></tbody></table>
<table class="data-table" id="odd"><thead><tr><th>A</th><th>B</th></tr></thead>
<tbody><tr><td colspan="2">x</td></tr><tr><td>1</td><td>2</td></tr>
<tr><td>3</td><td>4</td></tr></tbody></table>"""


def test_the_page_turns_to_whichever_team_is_chosen():
    """One attribute says who is looking: what is theirs stands out, what is another's is hidden, nothing stays."""
    from playwright.sync_api import sync_playwright

    race = [{"name": n, "points": [(1, k), (2, k + 1)]} for k, n in enumerate(("Goal Digger's XI", "B", "C"))]
    parts = "".join(f'<p data-for="{m}" hidden>{m}</p>' for m in ("*", "Goal Digger's XI", "B"))
    race_drawn = charts.lines(race, "gameweek", "points", "Race", pick=True)
    page_of = f'{race_drawn}<p data-for="">nobody</p>{parts}'
    shown = "Array.from(document.querySelectorAll('p[data-for]:not(.ch-key):not([hidden])'), e => e.dataset.for)"
    mine = "Array.from(document.querySelectorAll('.me'), e => e.dataset.mgr)"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(f"{page_of}<script>{(TEMPLATES / 'page.js').read_text(encoding='utf-8')}</script>")
        assert page.evaluate(shown) == [""] and page.evaluate(mine) == [] and not page.is_visible(".ch-key")
        for who in ("Goal Digger's XI", "B"):
            page.evaluate("who => { document.documentElement.dataset.viewer = who; }", who)
            assert page.evaluate(shown) == ["*", who] and page.evaluate(mine) == [who]
            assert page.inner_text("[data-viewer-name]") == who
            assert page.evaluate("document.querySelector('g:last-of-type').dataset.mgr") == who  # drawn over the rest
        page.evaluate("document.body.insertAdjacentHTML('beforeend', '<b data-mgr=\"B\">later</b>')")
        assert page.evaluate(mine) == ["B", "B"]  # what is drawn later is marked too
        page.evaluate("delete document.documentElement.dataset.viewer")
        assert page.evaluate(shown) == [""] and page.evaluate(mine) == []
        browser.close()


def test_a_heading_sorts_its_table_and_a_button_changes_the_view():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(f"{PAGE}<script>{(TEMPLATES / 'page.js').read_text(encoding='utf-8')}</script>")
        order = "[...document.querySelectorAll('#t tbody tr')].map(r => r.cells[0].textContent)"
        for heading, first, second in (
            (1, ["GW10", "GW9", "GW1"], ["GW9", "GW10", "GW1"]),
            (2, ["GW9", "GW10", "GW1"], ["GW1", "GW10", "GW9"]),
            (0, ["GW1", "GW9", "GW10"], ["GW10", "GW9", "GW1"]),
        ):
            page.locator("#t th").nth(heading).click()
            assert page.evaluate(order) == first  # numbers from the highest, names from A; a blank stays last
            page.locator("#t th").nth(heading).press("Enter")
            assert page.evaluate(order) == second
        assert page.locator("[data-sorts]").count() == 1  # a table with a joined cell is left alone
        page.click("[data-view=two]")
        assert page.locator("[data-panel=two]").is_visible() and not page.locator("[data-panel=one]").is_visible()
        page.hover("[data-tip]")
        assert page.inner_text(".ch-tip") == "the details"
        browser.close()
