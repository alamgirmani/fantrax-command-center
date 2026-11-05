"""
Verification script for tab_manager.html / the Manager Analysis tab.

Builds small synthetic "2026-27" transaction files that exactly mirror the real
Fantrax claims/trades export format already validated in this project
(claims_2425.csv / trades_2425.csv column layout), using real rostered/FA
players from this project's own pool so fair-value/season-FPts cross-referencing
has something real to match against. Also builds a synthetic matchup-results
file in the long format the tab's parser targets, to confirm the happy path,
plus a deliberately-malformed one to confirm the diagnostic fallback fires.

Run after any regeneration of tab_manager.html / kappa_beta_phi_command_center.html:
  python3 verify_manager.py
"""
import csv
import os
from playwright.sync_api import sync_playwright

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))


def write_claims():
    path = f'{FANTRAX_DIR}/synthetic_claims_2627.csv'
    rows = [
        ["Player","Team","Position","Type","Team","Bid","Pr","Grp/Max","Date (CEST)","Gameweek"],
        ["Archie Gray","LEE","M","Claim","Emperors United","24.00","1","1/99","Mon Aug 24, 2026, 6:30PM","3"],
        ["Piero Hincapie","ARS","D","Drop","Emperors United","","1","1/99","Mon Aug 24, 2026, 6:30PM","3"],
        ["Conor Gallagher","ATL","M","Claim","Grey Wardens","18.00","1","1/99","Mon Aug 24, 2026, 6:30PM","3"],
        ["Kobbie Mainoo","MUN","M","Drop","Grey Wardens","","1","1/99","Mon Aug 24, 2026, 6:30PM","3"],
        ["Jack Grealish","EVE","M","Claim","TrustTheProcessFC","5.00","1","1/99","Tue Aug 25, 2026, 6:30PM",""],
    ]
    with open(path, 'w', newline='') as f:
        csv.writer(f).writerows(rows)
    return path


def write_trades():
    path = f'{FANTRAX_DIR}/synthetic_trades_2627.csv'
    rows = [
        ["Player","Team","Position","From","To","# Obj","Date (CEST)","Gameweek"],
        ["Benjamin Sesko","MUN","F","Emperors United","Masters xi","0","Wed Aug 26, 2026, 2:00AM","3"],
        ["Budget Amount: $30.00","","","Masters xi","Emperors United","0","Wed Aug 26, 2026, 2:00AM","3"],
        ["Jeremy Doku","MCI","M","Emperors United","Pontifex ⚜️","0","Fri Aug 28, 2026, 2:00AM",""],
        ["Rayan Cherki","MCI","M","Pontifex ⚜️","Emperors United","0","Fri Aug 28, 2026, 2:00AM",""],
    ]
    with open(path, 'w', newline='') as f:
        csv.writer(f).writerows(rows)
    return path


def real_standings_gw1():
    # the user's actual first real upload — copied into the working dir already
    return f'{FANTRAX_DIR}/real_standings_gw1.csv'


def write_standings_bad():
    path = f'{FANTRAX_DIR}/synthetic_standings_bad.csv'
    rows = [["Week#","Franchise","Result"], ["1","Emperors United","W 55-40"]]
    with open(path, 'w', newline='') as f:
        csv.writer(f).writerows(rows)
    return path


def write_standings_gw2_synthetic():
    # a second week, derived from the real GW1 file by nudging every numeric cell up a bit,
    # to exercise week-over-week deltas / implied-strength / re-upload-same-label logic
    # without needing a second real export yet.
    import re
    src = real_standings_gw1()
    with open(src, encoding='utf-8') as f:
        text = f.read()
    lines = text.split('\n')
    out_lines = []
    for line in lines:
        parts = line.split(',')
        new_parts = []
        for p in parts:
            pl = p.strip('"')
            if re.fullmatch(r'-?\d+(\.\d+)?', pl) and pl not in ('', '-'):
                v = round(float(pl) * 1.1 + 2, 2)
                new_parts.append('"' + str(v) + '"')
            else:
                new_parts.append(p)
        out_lines.append(','.join(new_parts))
    path = f'{FANTRAX_DIR}/synthetic_standings_gw2.csv'
    with open(path, 'w') as f:
        f.write('\n'.join(out_lines))
    return path


def run():
    claims_path = write_claims()
    trades_path = write_trades()
    gw1 = real_standings_gw1()
    gw2 = write_standings_gw2_synthetic()
    bad_standings = write_standings_bad()

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        page = browser.new_page()
        page.on('console', lambda msg: errors.append(f'CONSOLE {msg.type}: {msg.text}') if msg.type == 'error' else None)
        page.on('pageerror', lambda exc: errors.append(f'PAGEERROR: {exc}'))

        page.goto(f'file://{FANTRAX_DIR}/kappa_beta_phi_command_center.html')
        page.wait_for_timeout(300)
        page.click('.main-tab-btn[data-tab="manager"]')
        page.wait_for_timeout(300)

        page.set_input_files('#mgrClaimsFile', claims_path)
        page.click('#mgrClaimsLoadBtn')
        page.wait_for_timeout(300)
        print('Claims status:', page.eval_on_selector('#mgrClaimsStatus', 'el => el.textContent'))

        page.set_input_files('#mgrTradesFile', trades_path)
        page.click('#mgrTradesLoadBtn')
        page.wait_for_timeout(300)
        print('Trades status:', page.eval_on_selector('#mgrTradesStatus', 'el => el.textContent'))

        # GW1 — the user's real uploaded file
        page.set_input_files('#mgrStandingsFile', gw1)
        page.wait_for_timeout(100)
        auto_label = page.eval_on_selector('#mgrStandingsWeekLabel', 'el => el.value')
        print('Auto-detected GW label from filename:', auto_label)
        page.click('#mgrStandingsLoadBtn')
        page.wait_for_timeout(300)
        print('Standings status (real GW1 file):', page.eval_on_selector('#mgrStandingsStatus', 'el => el.textContent'))

        waiver_html = page.eval_on_selector('#mgrWaiverTable', 'el => el.innerText')
        print('\nWaiver ledger:\n', waiver_html[:500])

        trade_html = page.eval_on_selector('#mgrTradeTable', 'el => el.innerText')
        print('\nTrade ledger:\n', trade_html[:500])

        behavior_html = page.eval_on_selector('#mgrBehaviorTable', 'el => el.innerText')
        print('\nBehavior board:\n', behavior_html[:600])

        standings_html = page.eval_on_selector('#mgrStandingsWrap', 'el => el.innerText')
        print('\nStandings (after GW1):\n', standings_html[:1400])

        failed_html = page.eval_on_selector('#mgrFailedWrap', 'el => el.innerText')
        print('\nWhat didn\'t happen:\n', failed_html[:300])

        breakdown_html = page.eval_on_selector('#mgrBreakdownWrap', 'el => el.innerText')
        print('\nRoster & scoring profile (Emperors United, after GW1 standings):\n', breakdown_html[:800])

        page.screenshot(path=f'{FANTRAX_DIR}/manager_tab_loaded.png', full_page=True)

        # GW2 (synthetic, derived from the real file) — exercise week-over-week deltas
        page.set_input_files('#mgrStandingsFile', gw2)
        page.fill('#mgrStandingsWeekLabel', 'GW2')
        page.click('#mgrStandingsLoadBtn')
        page.wait_for_timeout(300)
        print('\nStandings status (GW2):', page.eval_on_selector('#mgrStandingsStatus', 'el => el.textContent'))
        standings_html2 = page.eval_on_selector('#mgrStandingsWrap', 'el => el.innerText')
        print('\nStandings (after GW2, should show week-over-week delta):\n', standings_html2[:1400])

        # re-upload GW1 under the same label — should replace, not duplicate
        page.set_input_files('#mgrStandingsFile', gw1)
        page.fill('#mgrStandingsWeekLabel', 'GW1')
        page.click('#mgrStandingsLoadBtn')
        page.wait_for_timeout(300)
        kpi_html = page.eval_on_selector('#mgrKpiRow', 'el => el.innerText')
        print('\nKPI row after re-uploading GW1 under the same label (should still say 2 weeks):\n', kpi_html)

        # now test the malformed-file diagnostic path
        page.set_input_files('#mgrStandingsFile', bad_standings)
        page.click('#mgrStandingsLoadBtn')
        page.wait_for_timeout(300)
        bad_status = page.eval_on_selector('#mgrStandingsStatus', 'el => el.textContent')
        bad_wrap = page.eval_on_selector('#mgrStandingsWrap', 'el => el.innerText')
        print('\nStandings status (bad file):', bad_status)
        print('Standings wrap on bad file:\n', bad_wrap[:400])

        # test the roster scoring breakdown cross-tab read: load Season Analysis tab first
        page.click('.main-tab-btn[data-tab="season"]')
        page.wait_for_timeout(300)
        page.fill('#seasonWeekLabel', 'GW3')
        page.set_input_files('#seasonOutfieldFile', f'{FANTRAX_DIR}/stats_2627/outfield_2526.csv')
        page.set_input_files('#seasonGkFile', f'{FANTRAX_DIR}/stats_2627/gk_2526.csv')
        page.click('#seasonLoadBtn')
        page.wait_for_timeout(500)

        page.click('.main-tab-btn[data-tab="manager"]')
        page.wait_for_timeout(300)
        breakdown_html = page.eval_on_selector('#mgrBreakdownWrap', 'el => el.innerText')
        print('\nRoster scoring breakdown (after loading Season tab data):\n', breakdown_html[:500])

        page.select_option('#mgrBreakdownSelect', 'Grey Wardens')
        page.wait_for_timeout(200)
        breakdown_html2 = page.eval_on_selector('#mgrBreakdownWrap', 'el => el.innerText')
        print('\nRoster scoring breakdown (Grey Wardens):\n', breakdown_html2[:500])

        page.screenshot(path=f'{FANTRAX_DIR}/manager_tab_full.png', full_page=True)

        browser.close()

    for f in (claims_path, trades_path, gw2, bad_standings):
        if os.path.exists(f):
            os.remove(f)
    # gw1 (real_standings_gw1.csv) is left on disk deliberately — it's the user's real upload,
    # kept as a fixture for future verification runs rather than deleted after every check.

    print('\n=== ERRORS ===')
    if errors:
        for e in errors:
            print(e)
    else:
        print('No console errors or page errors.')


if __name__ == '__main__':
    run()
