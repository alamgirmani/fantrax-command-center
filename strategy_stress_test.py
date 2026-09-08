import json
from playwright.sync_api import sync_playwright

with open('/tmp/real_draft_2627.json') as f:
    picks = json.load(f)
for pk in picks:
    pk['Manager'] = pk['Manager'].replace('’', "'")

errors = []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
    page = browser.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.goto('file:///home/claude/fantrax/live_auction_app.html')
    page.wait_for_timeout(300)

    # replay 160 picks - enough for urgency/hold-back thresholds to actually trigger
    for pk in picks[:160]:
        page.evaluate("(id) => { nominate(id); }", pk['PlayerID'])
        page.evaluate("(a) => { sellCurrent(a.mgr, a.price); }", {'mgr': pk['Manager'], 'price': int(pk['Bid'])})

    page.locator('#sec-strategy').scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    page.screenshot(path='/tmp/strategy_160picks_newui.png', full_page=True)

    counts = page.evaluate("""() => ({
        suggestions: nominationSuggestions().length,
        holdbacks: holdBackSuggestions().length
    })""")
    print('counts:', counts, 'errors:', errors)
    browser.close()
