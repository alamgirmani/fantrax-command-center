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

        # build a minimal shell around the fragment using the shared CSS, same
        # pattern as verify_swot_behavior.py
        import build_command_center as bcc
        shared = bcc.extract_shared_css()
        frag = open('tab_fairvalue_efficiency.html').read()
        # the fragment has `hidden` baked onto its outer <section id="tab-fairvalue">;
        # strip that one occurrence so it's visible for this standalone check.
        frag = frag.replace('<section id="tab-fairvalue" class="main-tab-panel" hidden>',
                             '<section id="tab-fairvalue" class="main-tab-panel">', 1)
        html = f'<!DOCTYPE html><html><head><meta charset="UTF-8"><style>{shared}</style></head><body><div class="cc-shell">{frag}</div></body></html>'
        open('_test_fairvalue_efficiency.html', 'w').write(html)

        page.goto(f'file://{FANTRAX_DIR}/_test_fairvalue_efficiency.html')
        page.wait_for_timeout(300)
        page.evaluate("window.initTab_fairvalue && window.initTab_fairvalue()")
        page.wait_for_timeout(300)

        print('=== KPI row ===')
        print(page.eval_on_selector('#fv-kpi-row', 'el => el.innerText')[:300])
        print('\n=== player table row count ===')
        print(page.eval_on_selector_all('#fv-player-table tbody tr', 'els => els.length'))
        print('\n=== Starting XI card ===')
        txt = page.evaluate("() => { const cards = [...document.querySelectorAll('#tab-fairvalue h2')].map(h=>h.textContent); return cards; }")
        print(txt)

        page.screenshot(path=f'{FANTRAX_DIR}/verify_fairvalue_efficiency.png', full_page=True)
        browser.close()
    print('\n=== ERRORS ===')
    print(errors if errors else 'No console errors or page errors.')

if __name__ == '__main__':
    run()
