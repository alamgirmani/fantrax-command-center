import os
from playwright.sync_api import sync_playwright

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))
TABS = ['swot', 'fairvalue', 'playerintel', 'playermovement', 'bias']


def run():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        page = browser.new_page()
        page.on('console', lambda msg: errors.append(f'CONSOLE {msg.type}: {msg.text}') if msg.type == 'error' else None)
        page.on('pageerror', lambda exc: errors.append(f'PAGEERROR: {exc}'))

        page.goto(f'file://{FANTRAX_DIR}/kappa_beta_phi_command_center.html')
        page.wait_for_timeout(400)

        for tab in TABS:
            page.click(f'.main-tab-btn[data-tab="{tab}"]')
            page.wait_for_timeout(350)
            visible = page.eval_on_selector(f'#tab-{tab}', 'el => !el.hidden')
            print(f'--- tab {tab}: visible={visible} ---')
            page.screenshot(path=f'{FANTRAX_DIR}/verify_gw2_{tab}.png', full_page=True)

        # Focused checks on the two tabs with new content
        page.click('.main-tab-btn[data-tab="swot"]')
        page.wait_for_timeout(300)
        swot_text = page.eval_on_selector('#tab-swot', 'el => el.innerText')
        print('\n=== SWOT schedule-luck section present? ===')
        print('Schedule luck' in swot_text)
        idx = swot_text.find('Schedule luck')
        print(swot_text[idx:idx+700] if idx != -1 else 'NOT FOUND')

        page.click('.main-tab-btn[data-tab="bias"]')
        page.wait_for_timeout(300)
        bias_text = page.eval_on_selector('#tab-bias', 'el => el.innerText')
        print('\n=== BIAS real-schedule-luck section present? ===')
        print('Real schedule luck' in bias_text)
        idx = bias_text.find('Real schedule luck')
        print(bias_text[idx:idx+700] if idx != -1 else 'NOT FOUND')

        browser.close()
    print('\n=== ERRORS ===')
    print(errors if errors else 'No console errors or page errors.')


if __name__ == '__main__':
    run()
