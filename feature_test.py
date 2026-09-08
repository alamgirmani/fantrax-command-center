import json
from playwright.sync_api import sync_playwright

errors = []
findings = {}
dialogs_seen = []

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
    page = browser.new_page()
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    def handle_dialog(dialog):
        dialogs_seen.append({'type': dialog.type, 'message': dialog.message})
        dialog.accept()
    page.on('dialog', handle_dialog)
    page.goto('file:///home/claude/fantrax/live_auction_app.html')
    page.wait_for_timeout(300)

    # ---- 1. Dark mode toggle ----
    page.click('#themeToggle')
    page.wait_for_timeout(200)
    theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
    findings['theme_after_toggle'] = theme
    page.screenshot(path='/tmp/ft_dark.png')
    page.click('#themeToggle')  # toggle back
    page.wait_for_timeout(150)
    theme2 = page.evaluate("document.documentElement.getAttribute('data-theme')")
    findings['theme_after_toggle_back'] = theme2

    # ---- 2. Manager bias editor: free-text notes affecting predicted bid ----
    baseline = page.evaluate("""() => {
        const utd = Object.values(STATE.pool).find(p => p.team==='MUN' && p.status==='available');
        const other = Object.values(STATE.pool).find(p => p.team!=='MUN' && p.status==='available' && p.pos && p.pos.includes('M'));
        return {
            utdPlayer: utd ? utd.player : null,
            utdBase: utd ? predictedMaxBid('Red Pichu1117', utd) : null,
            otherPlayer: other ? other.player : null,
            otherBase: other ? predictedMaxBid('Red Pichu1117', other) : null
        };
    }""")
    findings['bias_baseline'] = baseline

    page.locator('#sec-managers').scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    cards = page.locator('#sec-managers .mgr-card').all()
    target_idx = None
    for i, c in enumerate(cards):
        head = c.inner_text().split('\n')[0]
        if 'Red Pichu1117' in head:
            target_idx = i
            break
    findings['red_pichu_card_found'] = target_idx is not None
    if target_idx is not None:
        textarea = cards[target_idx].locator('textarea')
        textarea.fill('like Bruno/Haaland/Saka, will try to underpay, like Man United/Chelsea/Spurs/Arsenal')
        textarea.dispatch_event('input')
        page.wait_for_timeout(200)

    after = page.evaluate("""(names) => {
        const utd = Object.values(STATE.pool).find(p => p.player===names.utdPlayer);
        const other = Object.values(STATE.pool).find(p => p.player===names.otherPlayer);
        return {
            utdAfter: utd ? predictedMaxBid('Red Pichu1117', utd) : null,
            otherAfter: other ? predictedMaxBid('Red Pichu1117', other) : null,
            storedNotes: STATE.managers['Red Pichu1117'].bias.customNotes
        };
    }""", baseline)
    findings['bias_after'] = after

    # ---- 3. Export state ----
    with page.expect_download() as dl_info:
        page.click('text=Export state')
    download = dl_info.value
    export_path = '/tmp/exported_state.json'
    download.save_as(export_path)
    with open(export_path) as f:
        exported = json.load(f)
    findings['export_ok'] = True
    findings['export_keys'] = list(exported.keys()) if isinstance(exported, dict) else str(type(exported))
    findings['export_has_red_pichu_notes'] = 'underpay' in json.dumps(exported)

    # ---- 4. Nominate, then reset auction (confirm dialog auto-accepted), confirm cleared but bias kept ----
    page.evaluate("""() => {
        const id = Object.keys(STATE.pool).find(k => STATE.pool[k].status==='available');
        nominate(id);
    }""")
    page.wait_for_timeout(100)
    page.click('#resetBtn')
    page.wait_for_timeout(300)
    after_reset = page.evaluate("""() => ({
        picksMade: Object.values(STATE.pool).filter(p=>p.status!=='available').length,
        current: STATE.current,
        redPichuNotesKept: STATE.managers['Red Pichu1117'].bias.customNotes
    })""")
    findings['after_reset'] = after_reset
    findings['dialogs_after_reset'] = list(dialogs_seen)

    # ---- 5. Import state round-trip ----
    import_path = '/tmp/import_test_state.json'
    with open(import_path, 'w') as f:
        json.dump(exported, f)
    file_input = page.locator('#importState')
    findings['import_input_found'] = file_input.count()
    if file_input.count() > 0:
        file_input.set_input_files(import_path)
        page.wait_for_timeout(300)
    after_import = page.evaluate("""() => ({
        picksMade: Object.values(STATE.pool).filter(p=>p.status!=='available').length,
        redPichuNotes: STATE.managers['Red Pichu1117'].bias.customNotes
    })""")
    findings['after_import'] = after_import

    # ---- 6. Load new-season CSV ----
    dialogs_before_csv = len(dialogs_seen)
    page.click('#resetBtn')
    page.wait_for_timeout(200)
    csv_input = page.locator('#csvFile')
    findings['csv_input_found'] = csv_input.count()
    if csv_input.count() > 0:
        try:
            csv_input.set_input_files('/home/claude/fantrax/projected_2627_fantrax.csv')
            page.wait_for_timeout(500)
        except Exception as e:
            findings['csv_load_error'] = str(e)
    findings['csv_load_dialog'] = dialogs_seen[dialogs_before_csv:]
    after_csv = page.evaluate("""() => ({
        poolSize: Object.keys(STATE.pool).length,
        sampleBruno: (() => { const b = Object.values(STATE.pool).find(p=>p.player && p.player.includes('Bruno Fernandes')); return b ? {player:b.player, anchor:b.anchor_price!==undefined?b.anchor_price:b.anchorPrice, traits:b.traits} : null; })()
    })""")
    findings['after_csv_load'] = after_csv

    page.screenshot(path='/tmp/ft_final.png', full_page=True)
    findings['console_errors'] = errors[:30]
    findings['n_errors'] = len(errors)

    browser.close()

with open('/tmp/feature_test_findings.json', 'w') as f:
    json.dump(findings, f, indent=2, default=str)
print(json.dumps(findings, indent=2, default=str))
