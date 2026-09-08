import pandas as pd, numpy as np, json, unicodedata

def norm(s):
    return unicodedata.normalize('NFKD', str(s)).encode('ascii','ignore').decode().lower().strip()

MGR_FIX = {'BlackMamba':'TrustTheProcessFC', 'LiverBird':"Goal Digger's XI"}

def fix_mgr(m):
    m = str(m).replace('’', "'")
    return MGR_FIX.get(m, m)

# ---- draft picks (PlayerID-keyed, clean) ----
draft = pd.read_csv('combined_manager.csv')
draft['Manager'] = draft['Manager'].apply(fix_mgr)
draft['player_norm'] = draft['Player'].apply(norm)
SEASON_ORDER = {'2024-25':0, '2025-26':1, '2026-27':2}
draft['SeasonIdx'] = draft['Season'].map(SEASON_ORDER)

# ---- trade-out events (manager gave a player away) ----
tl = pd.read_csv('trade_ledger.csv')
trade_out = tl[(tl['asset']=='PLAYER') & (tl['from'].notna())].copy()
trade_out['manager'] = trade_out['from'].apply(fix_mgr)
trade_out['player_norm'] = trade_out['player'].apply(norm)
trade_out['dt'] = pd.to_datetime(trade_out['dt'])
trade_out['SeasonIdx'] = trade_out['season'].map(SEASON_ORDER)
trade_out['channel'] = 'traded away'

# ---- drop events (waiver drop), filtered to executed only (blank-GW = failed) ----
def load_drops(path, season):
    df = pd.read_csv(path)
    df['GWblank'] = df['Gameweek'].isna() | (df['Gameweek'].astype(str).str.strip()=='')
    df = df[~df['GWblank']]
    drops = df[df['Type']=='Drop'].copy()
    drops['manager'] = drops['Team.1'].apply(fix_mgr)
    drops['player_norm'] = drops['Player'].apply(norm)
    drops['season'] = season
    drops['SeasonIdx'] = SEASON_ORDER[season]
    drops['channel'] = 'dropped on waivers'
    return drops[['manager','player_norm','season','SeasonIdx','channel']]

drops_2425 = load_drops('claims_2425.csv', '2024-25')
drops_2526 = load_drops('claims_2526.csv', '2025-26')

divested = pd.concat([
    trade_out[['manager','player_norm','season','SeasonIdx','channel']],
    drops_2425, drops_2526,
], ignore_index=True)

print('divested events:', len(divested))

# ---- find boomerangs: divested by manager X at SeasonIdx S, then manager X drafts same player_norm at SeasonIdx > S ----
boomerangs = []
draft_by_mgr = {m: g for m, g in draft.groupby('Manager')}

for _, d in divested.iterrows():
    mgr = d['manager']
    if mgr not in draft_by_mgr:
        continue
    later_picks = draft_by_mgr[mgr][
        (draft_by_mgr[mgr]['player_norm'] == d['player_norm']) &
        (draft_by_mgr[mgr]['SeasonIdx'] > d['SeasonIdx'])
    ]
    for _, pick in later_picks.iterrows():
        boomerangs.append({
            'manager': mgr,
            'player': pick['Player'],
            'divested_season': d['season'],
            'divested_channel': d['channel'],
            'redrafted_season': pick['Season'],
            'redraft_bid': pick['Bid'],
            'redraft_pos': pick['Pos'],
        })

bdf = pd.DataFrame(boomerangs).drop_duplicates(subset=['manager','player','divested_season','divested_channel','redrafted_season'])
print('\nboomerang candidates:', len(bdf))
print(bdf.sort_values(['manager','player']).to_string(index=False))
bdf.to_csv('boomerangs.csv', index=False)
