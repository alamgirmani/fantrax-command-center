"""The assembled command-center page: accessibility wiring, theme control, no dead hooks, labelled statistics."""

import re

import pytest

from kbp import build


@pytest.fixture(scope="module")
def page():
    build.build_targets(log=lambda *_: None)
    build.stamp_shell()
    return build.SHELL_PATH.read_text(encoding="utf-8")


def test_tabs_follow_the_aria_tab_pattern(page):
    buttons = re.findall(r'<button class="main-tab-btn"[^>]*>', page)
    assert len(buttons) == 6
    assert 'role="tablist"' in page
    for b in buttons:
        key = re.search(r'data-tab="(\w+)"', b).group(1)
        assert 'role="tab"' in b and f'id="tabbtn-{key}"' in b and f'aria-controls="tab-{key}"' in b
        assert 'aria-selected="false"' in b  # the script selects the landing tab
        panel = re.search(rf'<section id="tab-{key}"[^>]*>', page).group(0)
        assert 'role="tabpanel"' in panel and f'aria-labelledby="tabbtn-{key}"' in panel


def test_tabs_are_keyboard_navigable(page):
    for key in ("ArrowRight", "ArrowLeft", "Home", "End"):
        assert f"'{key}'" in page


def test_theme_button_names_the_mode_it_switches_to_from_the_real_theme(page):
    assert '<button class="btn" id="ccThemeToggle" type="button" aria-pressed="false"></button>' in page
    assert "prefers-color-scheme: dark" in page  # the label follows the system theme, not a fixed string
    assert "syncToggle()" in page


def test_no_empty_tab_init_hooks_remain(page):
    assert "initTab_" not in page and "INIT_FN" not in page


def test_both_p_values_are_labelled(page):
    assert ">p-value<" in page
    assert "How to read a p-value here" in page
    rows = re.findall(r"<tr><td>(Do teams differ[^<]*|Spread of wins[^<]*)</td>(.*?)</tr>", page)
    assert len(rows) == 2
    for _, cells in rows:
        assert re.search(r'<td class="num">0\.\d\d</td>', cells)


def test_verify_passes_the_built_shell_and_reports_each_failure(tmp_path):
    from kbp import verify

    page = tmp_path / "good.html"
    page.write_text("<html><body>" + "<button role=tab>t</button>" * 6 + "</body></html>", encoding="utf-8")
    lines: list[str] = []
    assert verify.verify(page, log=lines.append)
    assert "PASS: 6 tabs" in lines[-1]

    page = tmp_path / "broken.html"
    page.write_text(
        "<html><body><button role=tab>one</button><script>throw new Error('boom')</script></body></html>",
        encoding="utf-8",
    )
    lines.clear()
    assert not verify.verify(page, log=lines.append)
    assert "expected 6 nav tabs, found 1" in lines[0]

    page.write_text(
        "<html><body>" + "<button role=tab>t</button>" * 6 + "<script>throw new Error('boom')</script></body></html>",
        encoding="utf-8",
    )
    lines.clear()
    assert not verify.verify(page, log=lines.append)
    assert any("boom" in line for line in lines)
