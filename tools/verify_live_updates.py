"""
Verifies the new weekly-update feature: loads real GW1 files (Season Analysis +
Manager Analysis), then visits Dashboard, SWOT, and Bias Map to confirm their new
"Live update" panels actually populate from the shared window.SEASON_TAB /
window.MANAGER_TAB references (not just showing the empty-state), and that
re-visiting the Manager Analysis tab still works. Zero console/page errors expected.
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

        print('=== Dashboard BEFORE any live data loaded (should show empty state) ===')
        print(page.eval_on_selector('#dashboard-live-body', 'el => el.innerText').strip()[:300])

        # ---- Load real GW1 data: Season Analysis, then Manager Analysis ----
        page.click('.main-tab-btn[data-tab="season"]')
        page.wait_for_timeout(300)
        page.fill('#seasonWeekLabel', 'GW1')
        page.set_input_files('#seasonOutfieldFile', f'{FANTRAX_DIR}/real_of_gw1.csv')
        page.set_input_files('#seasonGkFile', f'{FANTRAX_DIR}/real_gk_gw1.csv')
        page.click('#seasonLoadBtn')
        page.wait_for_timeout(600)

        print('\n=== Season Analysis: waiver value finder ===')
        print(page.eval_on_selector('#seasonWaiverFinder', 'el => el.innerText'))

        page.click('.main-tab-btn[data-tab="manager"]')
        page.wait_for_timeout(300)
        page.set_input_files('#mgrClaimsFile', f'{FANTRAX_DIR}/real_claims_gw1.csv')
        page.click('#mgrClaimsLoadBtn')
        page.wait_for_timeout(400)
        page.set_input_files('#mgrStandingsFile', f'{FANTRAX_DIR}/real_standings_gw1.csv')
        page.click('#mgrStandingsLoadBtn')
        page.wait_for_timeout(400)
        print('\n=== Manager Analysis loaded OK, standings status ===')
        print(page.eval_on_selector('#mgrStandingsStatus', 'el => el.textContent'))

        # ---- Now visit Dashboard, SWOT, Bias — each should pick up the live data
        # via the nav-click re-render listener, with no re-upload. ----
        page.click('.main-tab-btn[data-tab="dashboard"]')
        page.wait_for_timeout(400)
        print('\n=== Dashboard AFTER live data loaded ===')
        print(page.eval_on_selector('#dashboard-live-body', 'el => el.innerText'))

        page.click('.main-tab-btn[data-tab="swot"]')
        page.wait_for_timeout(400)
        print('\n=== SWOT live update ===')
        print(page.eval_on_selector('#swot-live-body', 'el => el.innerText'))

        page.click('.main-tab-btn[data-tab="bias"]')
        page.wait_for_timeout(400)
        print('\n=== Bias Map live evidence ===')
        print(page.eval_on_selector('#bias-live-body', 'el => el.innerText'))

        # ---- Re-visit Manager Analysis to confirm the earlier nav-listener fix
        # (renderBreakdown re-sync) still works alongside the new exports. ----
        page.click('.main-tab-btn[data-tab="manager"]')
        page.wait_for_timeout(300)
        print('\n=== Manager Analysis breakdown panel, re-visited ===')
        print(page.eval_on_selector('#mgrBreakdownWrap', 'el => el.innerText')[:400])

        page.screenshot(path=f'{FANTRAX_DIR}/verify_live_dashboard.png', full_page=False)
        page.click('.main-tab-btn[data-tab="dashboard"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_live_dashboard.png', full_page=True)
        page.click('.main-tab-btn[data-tab="swot"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_live_swot.png', full_page=True)
        page.click('.main-tab-btn[data-tab="bias"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_live_bias.png', full_page=True)

        browser.close()

    print('\n=== ERRORS ===')
    if errors:
        for e in errors:
            print(e)
    else:
        print('No console errors or page errors.')


if __name__ == '__main__':
    run()
