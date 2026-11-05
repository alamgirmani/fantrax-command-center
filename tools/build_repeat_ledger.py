import pandas as pd, numpy as np, json, unicodedata

def norm(s):
    return unicodedata.normalize('NFKD', str(s)).encode('ascii','ignore').decode().lower().strip()

MGR_FIX = {'BlackMamba':'TrustTheProcessFC', 'LiverBird':"Goal Digger's XI"}
def fix_mgr(m):
    m = str(m).replace('’', "'")
    return MGR_FIX.get(m, m)

draft = pd.read_csv('combined_manager.csv')
draft['Manager'] = draft['Manager'].apply(fix_mgr)
draft['PlayerID'] = draft['PlayerID'].astype(str)
draft['player_norm'] = draft['Player'].apply(norm)

p2425 = pd.read_csv('players_2425.csv')
p2526 = pd.read_csv('players_2526.csv')
fpts_by_pid = {}
fpg_by_pid = {}
for _, r in p2425.iterrows():
    fpts_by_pid[('2024-25', r['PlayerID'])] = r['FPts']; fpg_by_pid[('2024-25', r['PlayerID'])] = r['FP/G']
for _, r in p2526.iterrows():
    fpts_by_pid[('2025-26', r['PlayerID'])] = r['FPts']; fpg_by_pid[('2025-26', r['PlayerID'])] = r['FP/G']

draft['FPts'] = draft.apply(lambda r: fpts_by_pid.get((r['Season'], r['PlayerID'])), axis=1)
LEAGUE_MEDIAN_DPFPT = {'2024-25': 0.16, '2025-26': 0.129}

# ============ 1. DRAFT-TO-DRAFT REPEATS (same manager, PlayerID, 2+ auctions) ============
repeat_events = []
for (mgr, pid), g in draft.groupby(['Manager','PlayerID']):
    if len(g) < 2: continue
    g = g.sort_values('Season', key=lambda s: s.map({'2024-25':0,'2025-26':1,'2026-27':2}))
    rows = g.to_dict('records')
    for i in range(1, len(rows)):
        prev, cur = rows[i-1], rows[i]
        repeat_events.append({
            'manager': mgr, 'player': cur['Player'], 'pos': cur['Pos'], 'team': cur['Team'],
            'channel': 'draft repeat',
            'prior_season': prev['Season'], 'prior_bid': prev['Bid'], 'prior_fpts': prev['FPts'],
            'new_season': cur['Season'], 'new_bid': cur['Bid'], 'new_fpts': cur['FPts'],
        })

# ============ 2. BOOMERANGS (divested via trade-out or waiver-drop, later re-drafted) ============
tl = pd.read_csv('trade_ledger.csv')
trade_out = tl[(tl['asset']=='PLAYER') & (tl['from'].notna())].copy()
trade_out['manager'] = trade_out['from'].apply(fix_mgr)
trade_out['player_norm'] = trade_out['player'].apply(norm)
trade_out['SeasonIdx'] = trade_out['season'].map({'2024-25':0,'2025-26':1,'2026-27':2})
trade_out['channel'] = 'traded away, later re-drafted'

def load_drops(path, season):
    df = pd.read_csv(path)
    df['GWblank'] = df['Gameweek'].isna() | (df['Gameweek'].astype(str).str.strip()=='')
    df = df[~df['GWblank']]
    d = df[df['Type']=='Drop'].copy()
    d['manager'] = d['Team.1'].apply(fix_mgr)
    d['player_norm'] = d['Player'].apply(norm)
    d['season'] = season
    d['SeasonIdx'] = {'2024-25':0,'2025-26':1,'2026-27':2}[season]
    d['channel'] = 'dropped on waivers, later re-drafted'
    return d[['manager','player_norm','season','SeasonIdx','channel']]

divested = pd.concat([
    trade_out[['manager','player_norm','season','SeasonIdx','channel']],
    load_drops('claims_2425.csv','2024-25'), load_drops('claims_2526.csv','2025-26'),
], ignore_index=True)

draft['SeasonIdx'] = draft['Season'].map({'2024-25':0,'2025-26':1,'2026-27':2})
draft_by_mgr = {m: g for m, g in draft.groupby('Manager')}

boomerang_events = []
seen = set()
for _, d in divested.iterrows():
    mgr = d['manager']
    if mgr not in draft_by_mgr: continue
    later = draft_by_mgr[mgr][(draft_by_mgr[mgr]['player_norm']==d['player_norm']) & (draft_by_mgr[mgr]['SeasonIdx']>d['SeasonIdx'])]
    for _, pick in later.iterrows():
        key = (mgr, d['player_norm'], d['season'], pick['Season'], d['channel'])
        if key in seen: continue
        seen.add(key)
        boomerang_events.append({
            'manager': mgr, 'player': pick['Player'], 'pos': pick['Pos'], 'team': pick['Team'],
            'channel': d['channel'],
            'prior_season': d['season'], 'prior_bid': None, 'prior_fpts': None,
            'new_season': pick['Season'], 'new_bid': pick['Bid'], 'new_fpts': pick['FPts'],
        })

all_events = pd.DataFrame(repeat_events + boomerang_events)

# ============ GRADE where new_season has known FPts (2024-25 or 2025-26) ============
def grade(row):
    if row['new_season'] == '2026-27' or pd.isna(row['new_fpts']):
        return 'ungraded (2026-27, season not played)'
    dpfpt = row['new_bid'] / row['new_fpts'] if row['new_fpts'] > 0 else np.inf
    median = LEAGUE_MEDIAN_DPFPT[row['new_season']]
    good_value = dpfpt <= median
    if row['channel'] == 'draft repeat' and row['prior_fpts'] and row['prior_fpts'] > 0:
        fpts_chg_pct = (row['new_fpts'] - row['prior_fpts']) / row['prior_fpts'] * 100
        price_chg_pct = (row['new_bid'] - row['prior_bid']) / row['prior_bid'] * 100 if row['prior_bid'] else 0
        discount = price_chg_pct <= -25
        declined = fpts_chg_pct <= -15
        if discount and not declined: return 'bargain rebound (smart buy)'
        if discount and declined: return 'cheap punt that missed'
        if (not discount) and not declined: return 'conviction paid off (smart buy)'
        return 'sunk-cost mistake'
    else:
        return 'good value redraft (smart buy/punt)' if good_value else 'poor value redraft (mistake)'

all_events['classification'] = all_events.apply(grade, axis=1)
all_events.to_csv('repeat_ledger_full.csv', index=False)

print('TOTAL EVENTS:', len(all_events))
print(all_events['classification'].value_counts())
print()
print('=== by manager ===')
print(pd.crosstab(all_events['manager'], all_events['classification']))
print()
print('=== graded only, by manager ===')
graded = all_events[~all_events['classification'].str.startswith('ungraded')]
print(pd.crosstab(graded['manager'], graded['classification']))
