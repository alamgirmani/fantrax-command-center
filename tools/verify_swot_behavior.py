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
        page.goto(f'file://{FANTRAX_DIR}/_test_swot_behavior.html')
        page.wait_for_timeout(300)
        print(page.eval_on_selector('#tab-swot', 'el => el.innerText')[:1500])
        page.screenshot(path=f'{FANTRAX_DIR}/verify_swot_behavior.png', full_page=True)
        browser.close()
    print('\n=== ERRORS ===')
    print(errors if errors else 'No console errors or page errors.')

if __name__ == '__main__':
    run()
