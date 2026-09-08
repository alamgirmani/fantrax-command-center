"""
rebuild_all.py — the ONE command for rebuilding the live Command Center.
Added 2026-09-09 per the user's direct architectural instruction:

  "every analysis has to trigger a rebuild since every output is a function
  of every input. That is the architecture and hence my push for some
  leanness in the system earlier."

Why this exists: the same day, a real bug shipped because that invariant
was being enforced by memory instead of by a script. `holding_too_long_watch()`
was redesigned in `build_player_movement.py`, that tab was rebuilt and
delivered — but `build_bias_map_live.py` independently imported the same
function and was never rebuilt in the same pass. Because `build_command_center.py`
only READS the already-written `tab_*.html` files off disk rather than
re-running each builder's `build_page()`, the shell kept silently serving a
stale Bias Map fragment even after the "fix" had shipped elsewhere. Every
live tab is downstream of `live-season-state.json` AND of `live_pipeline.py`
(the shared analysis module every builder imports) AND of its own
build_*.py file — a change to ANY of those three is a change to the
inputs of ALL FIVE tabs, full stop, no exceptions carved out because "this
builder doesn't obviously use that function." Selective/partial rebuilds are
exactly what let two copies of the same judgment silently diverge.

This script removes the judgment call entirely: it always rebuilds all 5
live tabs plus the shell, in the one correct order, in a single process (not
five separate `python3 build_X.py` shells — one process means one import of
`live_pipeline`/`build_live_state`/`build_command_center`, and a
mid-rebuild exception stops the whole run instead of silently leaving some
tabs stale and others fresh). It then does a Playwright pass over the
rebuilt shell and asserts zero console/page errors across all 5 tabs before
declaring success.

USE THIS EVERY TIME, for every change, no exceptions:
  - live-season-state.json changed (new GW files, new claims, anything)
  - live_pipeline.py changed (shared logic — touches every builder that
    imports it, which is all of them)
  - any single build_*.py file changed (even one that "looks self-contained")

    python3 rebuild_all.py

Do not hand-chain individual `python3 build_X.py` calls anymore, and do not
reason about which tabs "actually" depend on a given change — the DAG
philosophy this whole project runs on means the honest answer is always
"all of them," and reasoning about it manually is exactly the failure mode
this script exists to remove.
"""
import os
import subprocess
import sys

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))

# (module name, build_page() -> html str, output filename)
TAB_BUILDERS = [
    ('build_swot_behavior', 'tab_swot_behavior.html'),
    ('build_fairvalue_efficiency', 'tab_fairvalue_efficiency.html'),
    ('build_player_intelligence', 'tab_player_intelligence.html'),
    ('build_player_movement', 'tab_player_movement.html'),
    ('build_bias_map_live', 'tab_bias.html'),
]

SHELL_PATH = os.path.join(FANTRAX_DIR, 'kappa_beta_phi_command_center.html')


def rebuild():
    import importlib

    print('=== rebuild_all: rebuilding all 5 live tabs + shell ===')
    for mod_name, out_file in TAB_BUILDERS:
        mod = importlib.import_module(mod_name)
        html = mod.build_page()
        out_path = os.path.join(FANTRAX_DIR, out_file)
        with open(out_path, 'w') as f:
            f.write(html)
        print(f'  {mod_name}.build_page() -> {out_file} ({os.path.getsize(out_path)/1024:.1f} KB)')

    import build_command_center
    build_command_center.build()
    print(f'  build_command_center.build() -> kappa_beta_phi_command_center.html ({os.path.getsize(SHELL_PATH)/1024:.1f} KB)')


def verify():
    """Playwright pass: load the rebuilt shell, click every tab, assert zero
    console/page errors. Fails loudly (nonzero exit) rather than silently."""
    script = f"""
from playwright.sync_api import sync_playwright
import pathlib, sys

path = pathlib.Path({SHELL_PATH!r})
errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
    page = browser.new_page()
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(f"file://{{path}}")
    page.wait_for_timeout(400)
    buttons = page.query_selector_all("nav button, .tab-btn, [role=tab]")
    if len(buttons) < 5:
        print(f"FAIL: expected 5 nav tabs, found {{len(buttons)}}")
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
    result = subprocess.run([sys.executable, '-c', script], cwd=FANTRAX_DIR)
    return result.returncode == 0


if __name__ == '__main__':
    rebuild()
    ok = verify()
    if not ok:
        print('=== rebuild_all: FAILED verification -- do not deliver this file ===')
        sys.exit(1)
    print('=== rebuild_all: all 5 tabs + shell rebuilt and verified clean ===')
