import pandas as pd, numpy as np, json

fv = pd.read_csv('fair_value_v3_full.csv')
mgr = pd.read_csv('fair_value_v3_manager_summary.csv')
with open('fair_value_v3_fits.json') as f:
    fits = json.load(f)

MGR_ORDER = ['Emperors United', 'Feviquick 11', "Goal Digger's XI", 'Grey Wardens', 'Masters xi',
             'Pontifex ⚜️', 'Red Pichu1117', 'Sutta_Vada_London', 'TrustTheProcessFC', 'Building Contrect']

VERDICT_LABELS = ['significant overpay', 'overpaid', 'fair value', 'underpaid / good value', 'absolute steal', 'negligible']
ct = pd.crosstab(fv['Manager'], fv['verdict'])
for c in VERDICT_LABELS:
    if c not in ct.columns:
        ct[c] = 0
ct = ct[VERDICT_LABELS].reset_index()

mgr = mgr.merge(ct, on='Manager')
mgr['net'] = mgr['net'].round(1)
mgr['total_fair'] = mgr['total_fair'].round(1)

NOTES = {
    "Goal Digger's XI": "Best net value in the league under v3 (-$46, the only manager net UNDER fair value) — the one manager whose reputation holds up across all three fair-value passes now run (v1, v2, v3). No single headline steal this time; a broad, even spread of sensible prices across all 18 picks.",
    'Pontifex ⚜️': "2nd-best net value (+$99, essentially break-even) — Bukayo Saka ($400 vs $309 fair) is their one real premium buy, offset by Amad Diallo ($71 vs $132 fair) as a genuine steal.",
    'Red Pichu1117': "3rd-best (+$147) — Alexander Isak is still flagged an overpay ($250 vs $145 fair, a real but moderate premium once his price history and 2024-25 health are weighted in properly) but Viktor Gyokeres ($86 vs $200 fair) is the single best value pick in the entire draft under this model, more than offsetting it.",
    'Emperors United': "4th-best (+$147, essentially tied with Red Pichu1117). Kai Havertz is a real, moderate overpay ($105 vs $57 fair) — the market-anchor model confirms this isn't just a points story: his own price history (peak $220, discount buy at $41) says $57 was the sensible price, and $105 is paying up into a decline again, exactly the repeat-acquisition case study on file. Jeremy Doku ($241 vs $114 fair) is the bigger single overpay, a bet on a breakout that neither his price history nor his production curve support yet. Benjamin Sesko ($86 vs $147 fair) is a real find — the market paid $300 for equivalent production from this exact player last year.",
    'Building Contrect': "Mid-table (+$222) — Florian Wirtz ($304 vs $202 fair) is the headline premium buy for a newly-arrived Liverpool signing with no price history to anchor against, so this reading leans more heavily on the hedonic curve alone.",
    'Feviquick 11': "Slightly below average (+$297) — no single catastrophic decision, a broad pattern of paying a bit over the line across the roster.",
    'Sutta_Vada_London': "+$345 — driven by two marquee buys: Erling Haaland ($465 vs $291 fair) and Gabriel Magalhaes ($200 vs $25 fair, the single largest dollar overpay of any defender in the draft).",
    'TrustTheProcessFC': "+$355 — Bruno Fernandes ($476 vs $273 fair) and Antoine Semenyo ($302 vs $147 fair) together account for more than the entire net gap; the rest of their 18 picks are close to fairly priced.",
    'Masters xi': "2nd-worst (+$413) — Joao Pedro is the single largest overpay of the entire auction by any manager ($398 vs $184 fair, a name whose price has risen over 1000% in three years), plus Morgan Rogers ($220 vs $97 fair) compounding it.",
    'Grey Wardens': "Worst net value under v3 (+$441, consistent with v2's read) — Rayan Cherki ($273 vs $101 fair) and Patrick Dorgu ($139 vs $27 fair) are both large premiums with little price history or production to support them yet.",
}
mgr['note'] = mgr['Manager'].map(NOTES)
valid_order = [m for m in MGR_ORDER if m in mgr['Manager'].values]
mgr = mgr.set_index('Manager').loc[valid_order].reset_index()

def safe(x, digits=None):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    return round(x, digits) if digits is not None else x

players = fv.copy()
player_rows = []
for _, r in players.sort_values('delta', ascending=False).iterrows():
    player_rows.append({
        'player': r['Player'], 'pos': r['Pos'], 'team': r['Team'], 'manager': r['Manager'],
        'pick': int(r['Pick']), 'bid': int(r['Bid']), 'proj_points': round(r['proj_Points'], 1),
        'v2_points': safe(r['v2_Points'], 1), 'confidence': r['confidence'],
        'anchor_price': safe(r['anchor_price'], 1), 'hedonic_price': safe(r['hedonic_price'], 1),
        'fair_value': round(r['fair_value'], 1), 'delta': round(r['delta'], 1),
        'signal': r['signal'], 'verdict': r['verdict'],
        'bid_2425': safe(r['bid_2425']), 'bid_2526': safe(r['bid_2526']),
    })

data = {
    'leagueKpi': {'totalPool': int(fv['Bid'].sum())},
    'fits': fits,
    'managerSummary': mgr.to_dict('records'),
    'players': player_rows,
}
with open('fair_value_v3_data.json', 'w') as f:
    json.dump(data, f, indent=2, allow_nan=False)
print('Wrote fair_value_v3_data.json,', len(player_rows), 'players')
