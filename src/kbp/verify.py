"""Browser check: load the built shell, click every tab, fail on any console or page error."""

import subprocess
import sys

SCRIPT = """
from playwright.sync_api import sync_playwright
import pathlib, sys

path = pathlib.Path(sys.argv[1])
errors = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(f"file://{path}")
    page.wait_for_timeout(400)
    buttons = page.query_selector_all("nav button, .tab-btn, [role=tab]")
    if len(buttons) < 5:
        print(f"FAIL: expected 5 nav tabs, found {len(buttons)}")
        sys.exit(1)
    for b in buttons:
        b.click()
        page.wait_for_timeout(300)
    browser.close()
if errors:
    print("FAIL: console/page errors found:")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("PASS: 5 tabs clicked, zero console/page errors")
"""


def verify(path) -> bool:
    return subprocess.run([sys.executable, "-c", SCRIPT, str(path)]).returncode == 0
