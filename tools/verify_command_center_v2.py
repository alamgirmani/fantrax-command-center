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
        page.wait_for_timeout(400)

        print('=== default tab (SWOT) visible? ===')
        print(page.eval_on_selector('#tab-swot', 'el => !el.hidden'))
        print(page.eval_on_selector('#tab-swot h1', 'el => el.innerText'))

        page.click('.main-tab-btn[data-tab="fairvalue"]')
        page.wait_for_timeout(300)
        print('\n=== fairvalue tab visible? ===')
        print(page.eval_on_selector('#tab-fairvalue', 'el => !el.hidden'))
        print(page.eval_on_selector('#tab-swot', 'el => el.hidden'), '(swot should now be hidden=True)')
        print(page.eval_on_selector('#fv-kpi-row', 'el => el.innerText')[:150])

        page.click('.main-tab-btn[data-tab="historical"]')
        page.wait_for_timeout(300)
        print('\n=== historical tab visible + link ===')
        print(page.eval_on_selector('#tab-historical', 'el => !el.hidden'))
        print(page.eval_on_selector('#tab-historical a', 'el => el.getAttribute("href")'))

        # go back to swot, confirm still populated (not blanked out from re-activation)
        page.click('.main-tab-btn[data-tab="swot"]')
        page.wait_for_timeout(300)
        print('\n=== back to swot ===')
        print(page.eval_on_selector('#tab-swot h1', 'el => el.innerText'))

        page.screenshot(path=f'{FANTRAX_DIR}/verify_cc_v2_swot.png', full_page=True)
        page.click('.main-tab-btn[data-tab="fairvalue"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_cc_v2_fairvalue.png', full_page=False)
        page.click('.main-tab-btn[data-tab="historical"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/verify_cc_v2_historical.png', full_page=False)

        browser.close()
    print('\n=== ERRORS ===')
    print(errors if errors else 'No console errors or page errors.')

if __name__ == '__main__':
    run()
