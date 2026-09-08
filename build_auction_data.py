import pandas as pd, numpy as np, json

pd.set_option('display.width', 200)

ledger = pd.read_csv('repeat_ledger_full.csv')

MGR_ORDER = ['Emperors United','Feviquick 11',"Goal Digger's XI",'Grey Wardens','Masters xi',
             'Pontifex ⚜️','Red Pichu1117','Sutta_Vada_London','TrustTheProcessFC','Building Contrect']

# ---------- 1. repeat/boomerang summary per manager ----------
CLASS_LABELS = {
    'bargain rebound (smart buy)': 'smart',
    'conviction paid off (smart buy)': 'smart',
    'good value redraft (smart buy/punt)': 'smart',
    'sunk-cost mistake': 'mistake',
    'poor value redraft (mistake)': 'mistake',
    'ungraded (2026-27, season not played)': 'ungraded',
}
ledger['bucket'] = ledger['classification'].map(CLASS_LABELS)

summary = {}
for m in MGR_ORDER:
    sub = ledger[ledger['manager']==m]
    summary[m] = {
        'total': int(len(sub)),
        'smart': int((sub['bucket']=='smart').sum()),
        'mistake': int((sub['bucket']=='mistake').sum()),
        'ungraded': int((sub['bucket']=='ungraded').sum()),
    }

# ---------- 2. full ledger rows for table ----------
ledger_rows = []
for _, r in ledger.sort_values(['manager','new_season']).iterrows():
    ledger_rows.append({
        'manager': r['manager'], 'player': r['player'], 'pos': r['pos'],
        'channel': r['channel'],
        'prior_season': r['prior_season'], 'prior_bid': None if pd.isna(r['prior_bid']) else r['prior_bid'],
        'prior_fpts': None if pd.isna(r['prior_fpts']) else round(r['prior_fpts'],1),
        'new_season': r['new_season'], 'new_bid': r['new_bid'],
        'new_fpts': None if pd.isna(r['new_fpts']) else round(r['new_fpts'],1),
        'classification': r['classification'],
        'bucket': r['bucket'],
    })

# ---------- 3. club concentration (all 3 drafts, draft spend only) ----------
draft = pd.read_csv('combined_manager.csv')
draft['Manager'] = draft['Manager'].str.replace('’', "'", regex=False)
draft['Bid'] = draft['Bid'].astype(float)
draft['primary_club'] = draft['Team'].str.split('/').str[0]
club_spend = draft.groupby(['Manager','primary_club'])['Bid'].sum().reset_index()
total_spend = draft.groupby('Manager')['Bid'].sum().rename('total')
club_spend = club_spend.merge(total_spend, on='Manager')
club_spend['pct'] = club_spend['Bid'] / club_spend['total'] * 100
top_club = club_spend.sort_values('pct', ascending=False).groupby('Manager').first().reset_index()
club_conc = []
for _, r in top_club.iterrows():
    if r['Manager'] not in MGR_ORDER:
        continue
    club_conc.append({'manager': r['Manager'], 'club': r['primary_club'], 'pct': round(r['pct'],1), 'spend': int(r['Bid']), 'total': int(r['total'])})
club_conc.sort(key=lambda x: -x['pct'])

# ---------- 4. marquee tier ($250+) best-to-worst value ----------
p2425 = pd.read_csv('players_2425.csv'); p2526 = pd.read_csv('players_2526.csv')
fpts = {}
for _, r in p2425.iterrows(): fpts[('2024-25', str(r['PlayerID']))] = r['FPts']
for _, r in p2526.iterrows(): fpts[('2025-26', str(r['PlayerID']))] = r['FPts']
draft['PlayerID'] = draft['PlayerID'].astype(str)
draft['FPts'] = draft.apply(lambda r: fpts.get((r['Season'], r['PlayerID'])), axis=1)
draft['dpfpt'] = draft['Bid']/draft['FPts'].replace(0,np.nan)

marquee = {}
for season in ['2024-25','2025-26']:
    sub = draft[(draft['Season']==season) & (draft['Bid']>=250)].copy().sort_values('dpfpt')
    marquee[season] = [
        {'player': row['Player'], 'manager': row['Manager'], 'bid': int(row['Bid']),
         'fpts': round(row['FPts'],1), 'dpfpt': round(row['dpfpt'],3)}
        for _, row in sub.iterrows()
    ]

# ---------- 5. budget pacing by pick-order quartile ----------
draft['pick_quartile'] = draft.groupby('Season')['Pick'].transform(lambda s: pd.qcut(s, 4, labels=['Q1','Q2','Q3','Q4']))
pacing = draft.groupby(['Manager','pick_quartile'], observed=True)['Bid'].sum().unstack(fill_value=0)
pacing_pct = pacing.div(pacing.sum(axis=1), axis=0)*100
budget_pacing = []
for m in MGR_ORDER:
    if m not in pacing_pct.index: continue
    row = pacing_pct.loc[m]
    budget_pacing.append({'manager': m, 'Q1': round(row.get('Q1',0),1), 'Q2': round(row.get('Q2',0),1),
                           'Q3': round(row.get('Q3',0),1), 'Q4': round(row.get('Q4',0),1)})
budget_pacing.sort(key=lambda x: -x['Q1'])

# ---------- 6. case studies (hand-verified) ----------
case_studies = [
    {
        'title': 'Kevin Schade — churned five times, sold once, bought back',
        'player': 'Kevin Schade (BRF)',
        'summary': "EU has touched Schade more than any manager in the league: claimed him three separate times in 2024-25 (GW1, GW3, GW14) and dropped him twice (GW2, GW4) before his production was obvious — he finished that season with 318.5 FPts, one of the bigger breakouts in the league that year, most of which happened after EU had already cut him loose twice. In 2025-26, Building Contrect drafted him for $41 and EU acquired him by trade four days later (Aug 25, 2025). He delivered 278.5 FPts and 7.96 FP/G all season — then EU sold him to Grey Wardens for just $70 cash, no player back, in Dec 2025. Eight months later, EU paid $76 to re-draft the same player in the 2026-27 auction.",
        'verdict': "The 2024-25 waiver churn and the 2025-26 cash sale both happened before the payoff was visible in the rear-view mirror — the pattern is impatience with an asset that kept proving itself right after being let go, not one bad read. The 2026-27 re-buy is unproven; watch whether it's third time lucky or a third round-trip.",
        'timeline': [
            {'when':'2024-25 GW1','what':'EU claims Schade'}, {'when':'2024-25 GW2','what':'EU drops Schade'},
            {'when':'2024-25 GW3','what':'EU claims Schade again'}, {'when':'2024-25 GW4','what':'EU drops Schade again'},
            {'when':'2024-25 GW6-10','what':'Feviquick 11, then Red Pichu1117, each claim and drop him'},
            {'when':'2024-25 GW14','what':'EU claims Schade a third time, keeps him the rest of the season'},
            {'when':'2024-25 final','what':'Schade finishes the season with 318.5 FPts'},
            {'when':'2025-26 draft','what':'Building Contrect drafts Schade for $41'},
            {'when':'Aug 25, 2025','what':'EU trades for Schade (Buendia + $79 to Building Contrect)'},
            {'when':'2025-26 final','what':'Schade delivers 278.5 FPts, 7.96 FP/G for EU'},
            {'when':'Dec 5, 2025','what':'EU sells Schade to Grey Wardens for $70 cash only, no player back'},
            {'when':'2026-27 draft','what':'EU re-drafts Schade for $76'},
        ],
    },
    {
        'title': 'Ryan Gravenberch — dropped right before every breakout',
        'player': 'Ryan Gravenberch (LIV)',
        'summary': "The starkest case in the league. EU claimed and dropped Gravenberch three separate times in 2024-25 (GW1-2, GW4-9, GW20-24) while he quietly built a 216.0-FPts season. EU then drafted him for $2 in the 2025-26 auction — a steal reflecting exactly how little the league trusted him — but dropped him again just 2 gameweeks later (Aug 21, 2025). Building Contrect picked him up 8 days after and got the benefit: Gravenberch went on to post 270.5 FPts / 7.51 FP/G, his best season yet (this is the same Gravenberch pickup credited in Building Contrect's 'fast start' waiver profile). EU paid $16 to re-draft him again for 2026-27.",
        'verdict': "Five separate claim/drop or draft/drop cycles on one player across two seasons, and in every single instance the drop preceded a run of good form. The $2 buy-back in 2025-26 is graded a clear smart move on the numbers (270.5 FPts for $2). The Aug 2025 drop that gave Building Contrect the pickup for free is the actual mistake here, not the repeated re-drafting.",
        'timeline': [
            {'when':'2024-25 GW1-2','what':'EU claims then drops Gravenberch'},
            {'when':'2024-25 GW4-9','what':'EU claims then drops him again'},
            {'when':'2024-25 GW13-16','what':'BlackMamba claims then drops him'},
            {'when':'2024-25 GW20-24','what':'EU claims then drops him a third time'},
            {'when':'2024-25 final','what':'Gravenberch finishes with 216.0 FPts'},
            {'when':'2025-26 draft','what':'EU drafts Gravenberch for $2'},
            {'when':'Aug 21, 2025','what':'EU drops him again, 2 gameweeks into the season'},
            {'when':'Aug 29, 2025','what':'Building Contrect claims him off waivers'},
            {'when':'2025-26 final','what':'Gravenberch delivers a career-best 270.5 FPts, 7.51 FP/G'},
            {'when':'2026-27 draft','what':'EU re-drafts Gravenberch for $16'},
        ],
    },
    {
        'title': 'Kai Havertz — bought the dip, then chased the reputation',
        'player': 'Kai Havertz (ARS)',
        'summary': "Masters xi paid $220 for Havertz in the 2024-25 draft; he returned 196.0 FPts, a mediocre return at that price. EU bought him for $41 in 2025-26 — a fair discount reflecting the down year — but his production kept falling, to just 72.5 FPts (6.04 FP/G), his worst season. Despite that continued decline, EU paid $105 for him again in the 2026-27 auction — 2.56&times; the prior price for a player who has now delivered a worse season every single year EU has owned or watched him.",
        'verdict': "The $41 buy was a reasonable discount play on name recognition, even though it didn't pay off (72.5 FPts is a poor return in absolute terms, though cheap enough that the downside was small). The $105 re-buy is the concerning one: paying up significantly for a player on a two-year decline is the closest thing in this dataset to pure reputation-chasing rather than a read on current form. Outcome unknown until the season plays out — flagged as a watch item, not yet a verdict.",
        'timeline': [
            {'when':'2024-25 draft','what':'Masters xi drafts Havertz for $220'},
            {'when':'2024-25 final','what':'Havertz delivers 196.0 FPts'},
            {'when':'2025-26 draft','what':'EU drafts Havertz for $41 (an 81% discount)'},
            {'when':'2025-26 final','what':'Havertz delivers just 72.5 FPts, 6.04 FP/G — his worst season'},
            {'when':'2026-27 draft','what':'EU re-drafts Havertz for $105, 2.56&times; the 2025-26 price'},
        ],
    },
]

data = {
    'leagueKpi': {
        'totalRepeatEvents': int(len(ledger)),
        'gradedEvents': int((ledger['bucket']!='ungraded').sum()),
        'smartCount': int((ledger['bucket']=='smart').sum()),
        'mistakeCount': int((ledger['bucket']=='mistake').sum()),
        'ungradedCount': int((ledger['bucket']=='ungraded').sum()),
    },
    'repeatSummary': summary,
    'repeatLedger': ledger_rows,
    'clubConcentration': club_conc,
    'marqueeTier': marquee,
    'budgetPacing': budget_pacing,
    'caseStudies': case_studies,
}

with open('auction_data.json','w') as f:
    json.dump(data, f, indent=2)
print('Wrote auction_data.json')
print(json.dumps(data['leagueKpi'], indent=2))
print(json.dumps(summary, indent=2))
