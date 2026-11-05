from playwright.sync_api import sync_playwright

errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
    page = browser.new_page(viewport={'width': 1280, 'height': 1000})
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.goto('file:///home/claude/fantrax/live_auction_app.html')
    page.wait_for_timeout(300)

    # single-page layout now — no tabs. Expand methodology, then capture the whole page.
    page.click('#sec-help summary')
    page.wait_for_timeout(150)
    page.screenshot(path='/tmp/final_full_light.png', full_page=True)

    page.click('#themeToggle')
    page.wait_for_timeout(150)
    page.screenshot(path='/tmp/final_full_dark.png', full_page=True)

    print('errors:', errors)
    browser.close()
