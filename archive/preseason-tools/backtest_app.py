import json, re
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

    # sanity: pool keyed by id, matches real draft PlayerIDs
    missing = page.evaluate("""(ids) => ids.filter(id => !STATE.pool[id])""", [pk['PlayerID'] for pk in picks])
    print('Missing from pool:', len(missing), missing[:10])

    results = []
    for pk in picks:
        pid = pk['PlayerID']
        exists = page.evaluate("(id) => !!STATE.pool[id]", pid)
        if not exists:
            results.append({**pk, 'skipped': True})
            continue
        pred = page.evaluate("""(id) => {
            const p = STATE.pool[id];
            const mkt = predictedMarket(p);
            return {
                fv: fairValue(p),
                predWinner: mkt.winner ? mkt.winner.mgr : null,
                predPrice: mkt.predictedPrice,
                predMaxBid: mkt.winner ? mkt.winner.maxBid : null
            };
        }""", pid)
        # record actual outcome
        page.evaluate("(id) => { nominate(id); }", pid)
        page.evaluate("(a) => { sellCurrent(a.mgr, a.price); }", {'mgr': pk['Manager'], 'price': int(pk['Bid'])})
        results.append({**pk, **pred, 'skipped': False})

    # final state check
    final = page.evaluate("""() => {
        const out = {};
        MGR_ORDER.forEach(m => { out[m] = {budget: remainingBudget(m), picks: picksMade(m)}; });
        return out;
    }""")

    print('Console/page errors during full replay:', len(errors))
    if errors:
        print(errors[:20])

    with open('/tmp/backtest_results.json', 'w') as f:
        json.dump({'results': results, 'final': final}, f)

    page.click('#sec-help summary')
    page.wait_for_timeout(150)
    page.screenshot(path='/tmp/backtest_full.png', full_page=True)

    browser.close()

print('Done. Results written to /tmp/backtest_results.json')
