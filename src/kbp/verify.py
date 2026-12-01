"""Browser check: load the built shell, click every tab, fail on any console or page error.

Playwright is a development dependency, so it is imported when the check runs, not when the package loads."""

from pathlib import Path

from kbp.records import Log

MIN_TABS = 7
TAB_SELECTOR = "[role=tab]"


def browse(path: Path) -> tuple[int, list[str]]:
    """Open the page, click each tab, and return (tabs found, console and page errors)."""
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(Path(path).resolve().as_uri())
        page.wait_for_timeout(400)
        tabs = page.query_selector_all(TAB_SELECTOR)
        for tab in tabs:
            tab.click()
            page.wait_for_timeout(300)
        browser.close()
    return len(tabs), errors


def verify(path: Path, log: Log = print) -> bool:
    found, errors = browse(path)
    if found < MIN_TABS:
        log(f"FAIL: expected {MIN_TABS} nav tabs, found {found}")
        return False
    if errors:
        log("FAIL: console/page errors found:")
        for e in errors:
            log(f" - {e}")
        return False
    log(f"PASS: {found} tabs clicked, zero console/page errors")
    return True
