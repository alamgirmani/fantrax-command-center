import pandas as pd, numpy as np, json, unicodedata
from datetime import datetime

pd.set_option('display.width', 160)

def norm(s):
    return unicodedata.normalize('NFKD', str(s)).encode('ascii','ignore').decode().lower().strip()

draft = pd.read_csv('combined_manager.csv')
draft['Manager'] = draft['Manager'].str.replace('’', "'", regex=False)
draft['Bid'] = draft['Bid'].astype(float)

p2425 = pd.read_csv('players_2425.csv')
p2526 = pd.read_csv('players_2526.csv')

fpts = {}
fpg = {}
for _, r in p2425.iterrows():
    fpts[('2024-25', r['PlayerID'])] = r['FPts']
    fpg[('2024-25', r['PlayerID'])] = r['FP/G']
for _, r in p2526.iterrows():
    fpts[('2025-26', r['PlayerID'])] = r['FPts']
    fpg[('2025-26', r['PlayerID'])] = r['FP/G']

draft['PlayerID'] = draft['PlayerID'].astype(str)
draft['FPts'] = draft.apply(lambda r: fpts.get((r['Season'], r['PlayerID']), np.nan), axis=1)
draft['FPG'] = draft.apply(lambda r: fpg.get((r['Season'], r['PlayerID']), np.nan), axis=1)

SEASON_ORDER = {'2024-25':0, '2025-26':1, '2026-27':2}
draft['SeasonIdx'] = draft['Season'].map(SEASON_ORDER)

print("=== rows per season ===")
print(draft['Season'].value_counts())
print("=== $/FPt sanity (2025-26) ===")
sub = draft[draft['Season']=='2025-26'].copy()
sub['dpfpt'] = sub['Bid']/sub['FPts']
print(sub['dpfpt'].describe())

# ---------- REPEAT-BUY DETECTION ----------
repeats = []
for (mgr, pid), g in draft.groupby(['Manager','PlayerID']):
    if len(g) < 2:
        continue
    g = g.sort_values('SeasonIdx')
    rows = g.to_dict('records')
    for i in range(1, len(rows)):
        prev = rows[i-1]
        cur = rows[i]
        gap = cur['SeasonIdx'] - prev['SeasonIdx']  # 1 = consecutive, 2 = skipped a season
        graded = not (pd.isna(prev['FPts']) or cur['Season']=='2026-27')
        price_chg = cur['Bid'] - prev['Bid']
        price_chg_pct = (price_chg / prev['Bid'] * 100) if prev['Bid'] else np.nan
        fpts_chg_pct = None
        cls = 'ungraded'
        if graded and not pd.isna(cur['FPts']) and prev['FPts'] not in (0, None) and not pd.isna(prev['FPts']):
            fpts_chg_pct = (cur['FPts'] - prev['FPts']) / prev['FPts'] * 100
            discount = price_chg_pct <= -25
            declined = fpts_chg_pct <= -15
            if discount and not declined:
                cls = 'bargain_rebound'
            elif discount and declined:
                cls = 'cheap_punt_miss'
            elif (not discount) and not declined:
                cls = 'conviction_pays_off'
            else:
                cls = 'sunk_cost_mistake'
        repeats.append({
            'manager': mgr, 'player': cur['Player'], 'team': cur['Team'], 'pos': cur['Pos'],
            'prev_season': prev['Season'], 'prev_bid': prev['Bid'], 'prev_fpts': prev['FPts'],
            'cur_season': cur['Season'], 'cur_bid': cur['Bid'], 'cur_fpts': cur['FPts'],
            'gap_seasons': int(gap), 'price_chg_pct': round(price_chg_pct,1) if not pd.isna(price_chg_pct) else None,
            'fpts_chg_pct': round(fpts_chg_pct,1) if fpts_chg_pct is not None else None,
            'classification': cls,
        })

rep_df = pd.DataFrame(repeats)
print("\n=== repeat events total ===", len(rep_df))
print(rep_df['classification'].value_counts())
print("\n=== by manager x classification ===")
print(pd.crosstab(rep_df['manager'], rep_df['classification']))

rep_df.to_csv('repeat_buys.csv', index=False)
print("\nWrote repeat_buys.csv")

# quick look at EU specifically
print("\n=== Emperors United repeats ===")
print(rep_df[rep_df['manager']=='Emperors United'].to_string(index=False))
