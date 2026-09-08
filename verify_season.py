"""
Verification script for tab_season.html / the Season Analysis tab in the Command
Center. Uses the REAL historical stat exports already in this project
(stats_2627/outfield_2526.csv, stats_2627/gk_2526.csv) as a stand-in for a
current-season upload, scaled down to simulate 3 progressive weekly-cumulative
snapshots (33% / 66% / 100% of each numeric stat + GP), so the classifier sees
believable, real per-category stat correlations rather than random noise, and
the variance-based Game changer path gets a genuine multi-week test.

Checks for console/page errors, exercises the two-file upload, starter
checkbox, budget edit, and snapshot export, and screenshots the result.

Run after any regeneration of tab_season.html / kappa_beta_phi_command_center.html:
  python3 verify_season.py
"""
import csv
import os
from playwright.sync_api import sync_playwright

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))
NON_STAT = {'ID', 'Player', 'Team', 'Position', 'RkOv', 'Status', 'Opponent', 'FPts', 'FP/G', 'Ros', '+/-', 'GP'}


def scale_rows(rows, header, frac):
    out = []
    for r in rows:
        r2 = dict(r)
        gp = float(r.get('GP') or 0)
        new_gp = max(0, round(gp * frac))
        r2['GP'] = str(new_gp)
        for h in header:
            if h in NON_STAT or h in ('GP',):
                continue
            try:
                v = float(r.get(h) or 0)
            except ValueError:
                continue
            r2[h] = str(round(v * frac))
        try:
            fpts = float(r.get('FPts') or 0)
        except ValueError:
            fpts = 0
        r2['FPts'] = str(round(fpts * frac, 1))
        r2['FP/G'] = str(round((fpts * frac) / new_gp, 2)) if new_gp > 0 else '0'
        out.append(r2)
    return out


def write_week(src_path, header, frac, out_path):
    with open(src_path) as f:
        rows = list(csv.DictReader(f))
    scaled = scale_rows(rows, header, frac)
    with open(out_path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(scaled)


def run():
    with open(f'{FANTRAX_DIR}/stats_2627/outfield_2526.csv') as f:
        out_header = next(csv.reader(f))
    with open(f'{FANTRAX_DIR}/stats_2627/gk_2526.csv') as f:
        gk_header = next(csv.reader(f))

    fracs = [0.33, 0.66, 1.0]
    for i, frac in enumerate(fracs, start=1):
        write_week(f'{FANTRAX_DIR}/stats_2627/outfield_2526.csv', out_header, frac, f'{FANTRAX_DIR}/synthetic_outfield_wk{i}.csv')
        write_week(f'{FANTRAX_DIR}/stats_2627/gk_2526.csv', gk_header, frac, f'{FANTRAX_DIR}/synthetic_gk_wk{i}.csv')

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        page = browser.new_page()
        page.on('console', lambda msg: errors.append(f'CONSOLE {msg.type}: {msg.text}') if msg.type == 'error' else None)
        page.on('pageerror', lambda exc: errors.append(f'PAGEERROR: {exc}'))

        page.goto(f'file://{FANTRAX_DIR}/kappa_beta_phi_command_center.html')
        page.wait_for_timeout(300)
        page.click('.main-tab-btn[data-tab="season"]')
        page.wait_for_timeout(300)
        page.screenshot(path=f'{FANTRAX_DIR}/season_preseason.png', full_page=True)

        for i in range(1, 4):
            page.fill('#seasonWeekLabel', f'GW{i}')
            page.set_input_files('#seasonOutfieldFile', f'{FANTRAX_DIR}/synthetic_outfield_wk{i}.csv')
            page.set_input_files('#seasonGkFile', f'{FANTRAX_DIR}/synthetic_gk_wk{i}.csv')
            page.click('#seasonLoadBtn')
            page.wait_for_timeout(500)

        page.screenshot(path=f'{FANTRAX_DIR}/season_wk3.png', full_page=True)

        weeks_info = page.eval_on_selector('#seasonWeeksInfo', 'el => el.innerText')
        print('Weeks info:', weeks_info)

        team_rows = page.eval_on_selector_all('#seasonTeamTable tbody tr', 'els => els.length')
        arch_chips = page.eval_on_selector_all('#seasonTeamTable .arch-chip', 'els => els.map(e => e.textContent)')
        print('Team rows:', team_rows)
        print('Archetype chips on Emperors United roster:', arch_chips)

        replace_text = page.eval_on_selector('#seasonReplaceList', 'el => el.innerText')
        print('\nReplacement radar (first 600 chars):\n', replace_text[:600])

        breakout_text = page.eval_on_selector('#seasonBreakoutBust', 'el => el.innerText')
        print('\nBreakout/bust (first 500 chars):\n', breakout_text[:500])

        # uncheck first starter checkbox, confirm replace list re-renders
        first_cb = page.query_selector('.starter-check')
        pid = first_cb.get_attribute('data-pid') if first_cb else None
        if first_cb:
            first_cb.click()
            page.wait_for_timeout(200)
            print(f'\nUnchecked starter for PlayerID {pid}; replace list should exclude them now if they were flagged.')

        page.eval_on_selector('.budget-input[data-mgr="Emperors United"]',
                               'el => { el.value = 42; el.dispatchEvent(new Event("change")); }')
        page.wait_for_timeout(200)

        with page.expect_download() as dl_info:
            page.click('#seasonExportBtn')
        dl_info.value.save_as(f'{FANTRAX_DIR}/season_snapshot_test.json')
        print('Snapshot export OK')

        browser.close()

    for f in (['synthetic_outfield_wk1.csv', 'synthetic_outfield_wk2.csv', 'synthetic_outfield_wk3.csv',
               'synthetic_gk_wk1.csv', 'synthetic_gk_wk2.csv', 'synthetic_gk_wk3.csv',
               'season_snapshot_test.json']):
        path = f'{FANTRAX_DIR}/{f}'
        if os.path.exists(path):
            os.remove(path)

    print('\n=== ERRORS ===')
    if errors:
        for e in errors:
            print(e)
    else:
        print('No console errors or page errors.')


if __name__ == '__main__':
    run()
