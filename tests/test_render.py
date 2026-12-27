import re

import pytest
from jinja2 import UndefinedError

from kbp.paths import DESIGN_CSS
from kbp.render import charts, jinja_env
from kbp.render.jinja_env import ENV, dpp, fmt0, money


def test_the_number_filters():
    assert [ENV.filters["signed1"](v) for v in (-0.04, 0.0, -0.06)] == ["+0.0", "+0.0", "-0.1"]
    # dpp keeps cents where money rounds to zero
    # the bug this guards: $/pt columns used money() and showed $0.04 as "$0"
    assert str(money(0.04)) == "$0"
    assert str(dpp(0.04)) == "$0.04"
    assert str(dpp(0.924)) == "$0.92"

    # missing numbers render as a dash
    assert str(dpp(None)) == "&mdash;" and str(money(None)) == "&mdash;" and str(fmt0(None)) == "&mdash;"

    # signed money shows the sign and a dash for zero
    from kbp.render.jinja_env import signed_money

    assert (str(signed_money(12.4)), str(signed_money(-7))) == ("+$12", "-$7")
    assert str(signed_money(0)) == "&mdash;" and str(signed_money(None)) == "&mdash;"

    # pos badge escapes and drops the displayed position from the extras
    from kbp.render.jinja_env import pos_badge

    assert str(pos_badge("M")) == "M" and str(pos_badge("F", ["M", "F"])) == "F/M"
    assert str(pos_badge("M", ["F", "M"])) == "M/F"  # never the self-referencing "F/F"
    assert str(pos_badge("<b>")) == "&lt;b&gt;"


def test_a_template_escapes_names_and_waits_for_data():
    # template escapes player names
    board = {
        "teams": [],
        "any_overspent": False,
        "concerns": [],
        "rules": {"top_n": 15, "big_bid": 50, "waiver_base_budget": 500},
        "steals": [
            {
                "name": "<script>x</script>",
                "owner": "A&B",
                "pool": "Auction",
                "bid": 5,
                "fpts": 10,
                "dollars_per_pt": 0.5,
            }
        ],
    }
    html = ENV.get_template("efficiency.html.j2").render(board=board)
    assert "<script>" not in html and "&lt;script&gt;" in html and "A&amp;B" in html
    assert "$0.50" in html  # $/pt shown with cents

    # empty board shows the waiting message
    assert "No live gameweek data" in ENV.get_template("efficiency.html.j2").render(board=None)


def _contrast(one: str, other: str) -> float:
    """WCAG's contrast ratio of two #rrggbb colours."""

    def light(colour: str) -> float:
        parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    low, high = sorted((light(one), light(other)))
    return (high + 0.05) / (low + 0.05)


def test_small_print_can_be_read_in_both_themes():
    css = DESIGN_CSS.read_text(encoding="utf-8")
    for block in (css.split("@media", 1)[0], css.split(':root[data-theme="dark"] {', 1)[1].split("}", 1)[0]):
        colour = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-f]{6})\b", block))
        for ink in ("text-primary", "text-secondary", "text-muted", "status-good", "status-critical"):
            for surface in ("surface-1", "page-plane"):
                assert _contrast(colour[ink], colour[surface]) >= 4.5, (ink, surface)
    assert _contrast("#ffffff", re.findall(r"--accent-fill:\s*(#[0-9a-f]{6})", css)[0]) >= 4.5


def test_a_field_no_board_has_stops_the_page_instead_of_printing_nothing():
    for template in ("{{ b.pionts }}", "{% if b.pionts %}x{% endif %}", "{% for r in b.pionts %}x{% endfor %}"):
        with pytest.raises(UndefinedError, match="pionts"):
            ENV.from_string(template).render(b={"points": 3})
    with pytest.raises(KeyError, match="pionts"):
        charts.bars([{"name": "A", "points": 3}], "name", "pionts", "Points")
    assert charts.field({"range": None}, "range.low") is None  # a gap in the data is not a mistake


def test_a_row_is_found_by_what_it_says_or_is_none():
    rows = [{"m": "a", "n": 1}, {"m": "b", "n": 2}, {"m": "b", "n": 3}]
    assert jinja_env.row_with(rows, "m", "b") == rows[1] and jinja_env.row_with(rows, "m", "c") is None


def test_the_shell_remembers_the_team_and_opens_where_it_belongs(lg):
    """No team opens on the league's tab, a team on its next opponent; the choice, none included, outlives a reload.
    Served as from a site: Chromium now and then forgets what a page opened from a file has kept."""
    import dataclasses

    from playwright.sync_api import sync_playwright

    from kbp.render import command_center as cc

    page_of = cc._head("", cc._nav_html()) + "<main></main>" + cc._tail()
    first, chosen, served = lg.managers[0], lg.managers[4], {"team": None}
    now = "[document.documentElement.dataset.viewer || '', document.querySelector('.main-tab-btn.active').dataset.tab]"

    def answer(route):
        html = cc._named(page_of, dataclasses.replace(lg, user_team=served["team"]))
        route.fulfill(body=html, content_type="text/html; charset=utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.route("**/*", answer)

        def opened(team):
            served["team"] = team
            page.goto("http://kbp.test/")
            return page.evaluate(now)

        assert opened(None) == ["", cc.NEUTRAL_TAB] and opened(first) == [first, cc.DEFAULT_TAB]
        page.select_option("#ccViewer", chosen)
        assert page.evaluate(now) == [chosen, cc.DEFAULT_TAB]  # the tab that is open stays open
        assert opened(None) == [chosen, cc.DEFAULT_TAB] and opened(first) == [chosen, cc.DEFAULT_TAB]
        page.select_option("#ccViewer", "")
        assert opened(first) == ["", cc.NEUTRAL_TAB]
        page.evaluate("key => localStorage.setItem(key, 'left the league')", f"kbp-viewer-{lg.league_id}")
        assert opened(first) == [first, cc.DEFAULT_TAB]
        browser.close()
