"""
One-off script (not a repeatable verify_*.py) that loads the user's real GW1 files
into the live kappa_beta_phi_command_center.html and captures the actual computed
output — the real KPIs, archetype tags, replacement suggestions, waiver ledger, and
standings — so those real findings can be written into the project docs, rather than
re-derived by hand or guessed at.

Inputs (already staged in this directory from the user's uploads):
  real_gk_gw1.csv, real_of_gw1.csv       -> Season Analysis tab (player stats)
  real_claims_gw1.csv                     -> Manager Analysis tab (waiver claims/drops)
  real_standings_gw1.csv                  -> Manager Analysis tab (team standings, GW1)

Run: python3 run_gw1_analysis.py
"""
import os
from playwright.sync_api import sync_playwright

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))


def run():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        page = browser.new_page()
        page.on('console', lambda msg: errors.append(f'CONSOLE {msg.type}: {msg.text}') if msg.type == 'error' else None)
        page.on('pageerror', lambda exc: errors.append(f'PAGEERROR: {exc}'))

        page.goto(f'file://{FANTRAX_DIR}/kappa_beta_phi_command_center.html')
        page.wait_for_timeout(300)

        # ---- Season Analysis: load real GW1 stats ----
        page.click('.main-tab-btn[data-tab="season"]')
        page.wait_for_timeout(300)
        page.fill('#seasonWeekLabel', 'GW1')
        page.set_input_files('#seasonOutfieldFile', f'{FANTRAX_DIR}/real_of_gw1.csv')
        page.set_input_files('#seasonGkFile', f'{FANTRAX_DIR}/real_gk_gw1.csv')
        page.click('#seasonLoadBtn')
        page.wait_for_timeout(600)

        print('=== SEASON ANALYSIS — GW1 real data ===')
        print('\n-- KPI row --')
        print(page.eval_on_selector('#seasonKpiRow', 'el => el.innerText'))

        print('\n-- Emperors United roster performance (full) --')
        print(page.eval_on_selector('#seasonTeamTable', 'el => el.innerText'))

        print('\n-- Replacement radar --')
        print(page.eval_on_selector('#seasonReplaceList', 'el => el.innerText'))

        print('\n-- League-wide breakouts & busts --')
        print(page.eval_on_selector('#seasonBreakoutBust', 'el => el.innerText'))

        print('\n-- Manager behavior & waiver-budget board --')
        print(page.eval_on_selector('#seasonMgrTable', 'el => el.innerText'))

        print('\n-- Forward predictions / standings --')
        print(page.eval_on_selector('#seasonStandingsTable', 'el => el.innerText'))

        page.screenshot(path=f'{FANTRAX_DIR}/gw1_season_real.png', full_page=True)

        # ---- Manager Analysis: load real claims + standings ----
        page.click('.main-tab-btn[data-tab="manager"]')
        page.wait_for_timeout(300)

        page.set_input_files('#mgrClaimsFile', f'{FANTRAX_DIR}/real_claims_gw1.csv')
        page.click('#mgrClaimsLoadBtn')
        page.wait_for_timeout(400)
        print('\n=== MANAGER ANALYSIS — GW1 real data ===')
        print('\n-- Claims status --')
        print(page.eval_on_selector('#mgrClaimsStatus', 'el => el.textContent'))

        page.set_input_files('#mgrStandingsFile', f'{FANTRAX_DIR}/real_standings_gw1.csv')
        page.click('#mgrStandingsLoadBtn')
        page.wait_for_timeout(400)
        print('\n-- Standings status --')
        print(page.eval_on_selector('#mgrStandingsStatus', 'el => el.textContent'))

        print('\n-- KPI row --')
        print(page.eval_on_selector('#mgrKpiRow', 'el => el.innerText'))

        print('\n-- Manager behavior board (full) --')
        print(page.eval_on_selector('#mgrBehaviorTable', 'el => el.innerText'))

        print('\n-- Waiver ledger (full, all GW1 moves) --')
        print(page.eval_on_selector('#mgrWaiverTable', 'el => el.innerText'))

        print('\n-- What didn\'t happen --')
        print(page.eval_on_selector('#mgrFailedWrap', 'el => el.innerText'))

        print('\n-- Live standings & PBL --')
        print(page.eval_on_selector('#mgrStandingsWrap', 'el => el.innerText'))

        print('\n-- Roster & scoring profile (Emperors United) --')
        print(page.eval_on_selector('#mgrBreakdownWrap', 'el => el.innerText'))

        page.screenshot(path=f'{FANTRAX_DIR}/gw1_manager_real.png', full_page=True)

        browser.close()

    print('\n=== ERRORS ===')
    if errors:
        for e in errors:
            print(e)
    else:
        print('No console errors or page errors.')


if __name__ == '__main__':
    run()
