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

        page.goto(f'file://{FANTRAX_DIR}/historical_draft_analysis.html')
        page.wait_for_timeout(400)
        print('=== Draft Tracker (default tab) budget meters ===')
        print(page.eval_on_selector('#dashboard-budget-meters', 'el => el.innerText')[:200])

        page.click('.main-tab-btn[data-tab="bias"]')
        page.wait_for_timeout(400)
        print('\n=== Bias Map mgr grid (first card) ===')
        print(page.eval_on_selector('#bias-mgr-grid', 'el => el.innerText')[:300])
        print('\n=== Bias Map: threat chart card should be GONE ===')
        print('bias-threat-chart present?', page.eval_on_selector('body', "el => !!document.getElementById('bias-threat-chart')"))

        page.click('.main-tab-btn[data-tab="intel"]')
        page.wait_for_timeout(400)
        print('\n=== Intel trade chart ===')
        print('intel-trade-chart present?', page.eval_on_selector('body', "el => !!document.getElementById('intel-trade-chart')"))
        print('intel-mgr-grid present (should be gone)?', page.eval_on_selector('body', "el => !!document.getElementById('intel-mgr-grid')"))
        print('intel-marquee-table present (should be gone)?', page.eval_on_selector('body', "el => !!document.getElementById('intel-marquee-table')"))

        page.screenshot(path=f'{FANTRAX_DIR}/verify_historical_dashboard.png', full_page=True)
        page.click('.main-tab-btn[data-tab="bias"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_historical_bias.png', full_page=True)
        page.click('.main-tab-btn[data-tab="intel"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_historical_intel.png', full_page=True)

        browser.close()

    print('\n=== ERRORS ===')
    if errors:
        for e in errors:
            print(e)
    else:
        print('No console errors or page errors.')

if __name__ == '__main__':
    run()
