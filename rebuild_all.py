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

# ---------------------------------------------------------------------------
# REGRESSION_GUARD / UNIQUE_CARD_TITLES -- reconstructed 2026-09-30 onto the
# Sep 9-10 baseline, per house-rules.md rule #7: "If a bug is fixed, a card
# is cut, or a methodology is reverted, add one entry to rebuild_all.py's
# REGRESSION_GUARD (for a forbidden string) or UNIQUE_CARD_TITLES (for a
# card that must never duplicate) list -- whichever fits." Both lists below
# are populated from what this reconstruction round actually did, plus the
# one entry (Copycat watch) documented in fxea-api-integration-notes.md as
# already cut in a prior (lost) session. UNIQUE_CARD_TITLES was verified
# directly against a real rebuilt shell (33 <h2> titles, all appearing
# exactly once) before being written here, not just assumed.
# ---------------------------------------------------------------------------

REGRESSION_GUARD = [
    ("Bias Map is now live &mdash; testing archetypes, not restating projections", "cut outright 2026-11-03 (user: only dynamic content) -- intro prose, static"),
    ("Category leak scorecard &mdash; discipline &amp; clean sheets", "cut outright 2026-11-03 (user: only dynamic content) -- Edge Lab: yellow cards repeat at r -0.01, clean sheets at r 0.2-0.3; ranking managers on them tracks noise"),
    ("Clean-sheet fix &mdash; who's leaking, and who's actually available", "cut outright 2026-11-03 (user: only dynamic content) -- chased last month's clean sheets, which the Edge Lab shows do not repeat; superseded by the Wire board"),
    ("Cost vs. fair value &mdash; market-calibrated hybrid model (v3)", "cut outright 2026-11-03 (user: only dynamic content) -- static auction explainer; the full report is the stashed auction_fair_value_v3.html"),
    ("Early-season bid timing &mdash; who pays the panic tax", "cut outright 2026-11-03 (user: only dynamic content) -- GW1-9 window closed, frozen"),
    ("Full movement log &mdash; every player who's actually churned", "cut outright 2026-11-03 (user: only dynamic content) -- reference log, not an insight card"),
    ("Full player list: cost vs. fair value", "cut outright 2026-11-03 (user: only dynamic content) -- static draft-day reference; lives in the stashed auction report"),
    ("Hidden gems &mdash; is the same type still in FA/waivers?", "cut outright 2026-11-03 (user: only dynamic content) -- superseded by the Wire board (authoritative FA/WW status, repeatable points)"),
    ("Manager verdicts", "cut outright 2026-11-03 (user: only dynamic content) -- static draft-day report card; lives in the stashed auction report"),
    ("Net value by manager: bid minus fair value", "cut outright 2026-11-03 (user: only dynamic content) -- static draft-day report card; lives in the stashed auction report"),
    ("Player movement, right from auction", "cut outright 2026-11-03 (user: only dynamic content) -- intro prose, static"),
    ("The pre-gameweek decision brief", "cut outright 2026-11-03 (user: only dynamic content) -- intro prose, static"),
    ("Trade behavior", "cut outright 2026-11-03 (user: only dynamic content) -- user: trades are rare/irrelevant (house rule 11); 3 events all season"),
    ("Undervalued on-pitch metrics", "cut outright 2026-11-03 (user: only dynamic content) -- overlaps the Edge Lab points-DNA card (which tests repeatability); static scoring weights"),
    ("Waiver pool value finder", "cut outright 2026-11-03 (user: only dynamic content) -- replaced by the Wire board (total FP/G chase -> repeatable points, real WW/FA status)"),
    ("SWOT &mdash; season read", "retired 2026-11-03 -- user: SWOT reads as static, gives no new information. Replaced by Edge Lab (edge_lab.py); build_page_legacy_swot() kept defined but never called"),
    ("Projected vs. live rank", "cut outright 2026-11-03 -- preseason projection table is static reference; belongs to the end-of-season look-back, not the live zone"),
    ("Standings &amp; gap to the leader", "cut outright 2026-11-03 -- duplicate of Fantrax's own standings; the KPI row carries the gap"),
    ("Copycat watch", "cut outright 2026-09-15/17 -- user's call, \"doesn't hold up for me\" -- must not silently come back"),
    ("Drop-pattern personality", "cut outright 2026-09-30 (\"trim the fat\" reconstruction) -- genuine duplicate of Player Movement's canonical build_scorecard(); its cold-hold count is now computed directly inside Bias Map's own build_scorecard() instead"),
    ("Reactive-pickup tendency", "cut outright 2026-09-30 -- genuine duplicate of Player Movement's canonical build_reactive_pickups()"),
    ("Live vs. projected trajectory", "cut outright 2026-09-30 -- genuine duplicate of SWOT's canonical build_proj_vs_live(); SWOT is the sole home for this table"),
    ("Real schedule luck &mdash; who's winning despite their numbers", "cut outright 2026-09-30 -- genuine duplicate of SWOT's canonical build_schedule_luck_table()"),
    ("Manager behavior &mdash; live pace vs. 2-season history", "cut outright 2026-09-30 -- the one duplicate pair with a genuine DIVERGENCE risk (two independent pace-vs-archetype implementations against two different profile sources); Bias Map's Archetype scorecard is now the sole home, with the raw counts this table used to show preserved in its tooltip instead"),
    ("Misses &mdash; bids that lost", "cut outright 2026-09-30 -- genuine duplicate of Bias Map's canonical build_bidloss_card(), which also covers the repeat-rival tell this card never had"),
]

UNIQUE_CARD_TITLES = [
    "Archetype scorecard &mdash; all 10 managers",
    "Auction $ vs waiver $: live cross-check",
    "Bid-loss pattern &mdash; who keeps losing, and to whom",
    "Engine vs. archetype &mdash; does the label match what's actually producing?",
    "Wire board &mdash; best unowned players by expected points",
    "Is the table skill or noise? &mdash; and what a point is worth",
    "Where outfield points come from &mdash; what repeats and what is luck",
    "Does last week's score predict next week?",
    "Which stretch of games predicts next week? &mdash; windows, shrinkage and the pre-season model",
    "Club and player &mdash; do they move together, and can you use it?",
    "Who actually adds value on the wire? &mdash; claim alpha",
    "Defender and keeper reality check",
    "Holding-too-long watch",
    "Live cost-points list &amp; auction/waiver efficiency",
    "Manager drop-pattern scorecard",
    "Manager engines &mdash; who's gaining points using what type of players",
    "Outcome-flipping decisions &mdash; lineup calls that changed a result",
    "Patient hunters &mdash; free-agent snipes vs. paid bids",
    "Player traits &mdash; streamer / game-changer / workhorse",
    "Reactive pickups &mdash; paid a premium for proven production",
    "Season budget remaining",
    "Schedule luck &mdash; real head-to-head",
    "The regret list &mdash; biggest let-go's league-wide",
    "This week's sharpest findings",
]


def check_guards():
    """Regression-string guard + unique-card-title guard. Reads the just-
    rebuilt shell and fails loudly (returns False, printed reasons) rather
    than silently, per house-rules.md rule #7 -- a cut card or reverted bug
    fix is protected here so it can't come back unnoticed."""
    import re
    html = open(SHELL_PATH).read()
    ok = True

    for forbidden, note in REGRESSION_GUARD:
        if forbidden in html:
            print(f'FAIL (regression guard): found forbidden string {forbidden!r} -- {note}')
            ok = False

    titles = re.findall(r'<h2>(.*?)</h2>', html, re.S)
    seen = {}
    for t in titles:
        seen[t] = seen.get(t, 0) + 1
    dupes = {t: n for t, n in seen.items() if n > 1}
    if dupes:
        print(f'FAIL (unique-title guard): duplicate <h2> titles found: {dupes}')
        ok = False
    missing = [t for t in UNIQUE_CARD_TITLES if t not in seen]
    if missing:
        print(f'FAIL (unique-title guard): expected titles not found in rebuilt shell: {missing}')
        ok = False
    unexpected = [t for t in seen if t not in UNIQUE_CARD_TITLES]
    if unexpected:
        print(f'NOTE (unique-title guard): new <h2> titles not yet in UNIQUE_CARD_TITLES -- add them the same rebuild they were written, not after a future audit finds them missing: {unexpected}')

    if ok:
        print(f'  guards clean ({len(seen)} unique titles, {len(REGRESSION_GUARD)} regression strings checked)')
    return ok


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
    guards_ok = check_guards()
    verify_ok = verify()
    if not (guards_ok and verify_ok):
        print('=== rebuild_all: FAILED verification -- do not deliver this file ===')
        sys.exit(1)
    print('=== rebuild_all: all 5 tabs + shell rebuilt and verified clean ===')
