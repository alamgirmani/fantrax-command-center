import pandas as pd, numpy as np, json

# ============================================================================
# Fair-value model v3 — market-calibrated hybrid (anchor + hedonic)
#
# v1 (linear VORP) and v2 (remaining-budget curve fit on % terms) were both
# PRESCRIPTIVE models: they derived a "should cost" number from a theoretical
# points-above-replacement formula, or from a curve fit in percentage-space
# that gets compressed when multiplied back out. Both badly understated what
# premium players actually go for -- Bruno Fernandes came out ~$150-200
# "fair" against a real $476 bid, which isn't a useful benchmark for judging
# whether $476 was a good decision, because no real bidder in this league
# was ever going to get him for $150-200.
#
# v3 is DESCRIPTIVE instead: it tries to model what the market actually pays,
# using two independent signals, then blends them:
#
#  (A) Market-memory anchor: this exact player's own most recent real
#      auction price in this league, adjusted for how much their points
#      output has moved since the season that justified that price (using a
#      recency-weighted 2-season points baseline to avoid a single
#      injury/fluke season distorting the read, and a tight ratio cap so a
#      crazy single-season swing can't produce an absurd extrapolation).
#      This is literally "keep abreast of market valuation" -- it anchors to
#      what this league has actually shown it's willing to pay for that
#      specific player.
#  (B) Hedonic curve: log(Bid) ~ log(points) + log(remaining budget) +
#      log(roster spots left), fit PER POSITION directly against this
#      year's real bids (not a theoretical VORP allocation) -- so the curve
#      itself is calibrated to the real dollar scale of this auction, and
#      still respects "remaining budget as the whole" from the v2 request.
#      ~68-90% of players have no price history (rookies, transfers,
#      players new to this league) -- hedonic is their only signal.
#
#  Fair value = geometric mean of (A) and (B) where both exist, else
#  whichever is available. The geometric mean means a real outlier on
#  either side (an inflated old price, or a hedonic curve blind to name
#  value) gets pulled back toward the other signal rather than dominating.
# ============================================================================

draft = pd.read_csv('projections_2627_v2.csv')
draft['Manager'] = draft['Fantasy Team'].str.replace('’', "'", regex=False)
hist = pd.read_csv('fair_value_with_history.csv')[['PlayerID', 'bid_2425', 'bid_2526']]
draft = draft.merge(hist, on='PlayerID', how='left')
draft = draft.sort_values('Pick').reset_index(drop=True)

draft['use_points'] = pd.Series(np.where(draft['v2_Points'].notna(), draft['v2_Points'], draft['proj_Points'])).clip(lower=5).values

# ---- sequential remaining budget context (kept from v2, feeds the hedonic curve) ----
draft['cum_spend_before'] = draft.groupby('Manager')['Bid'].cumsum() - draft['Bid']
draft['remaining_before'] = 1000 - draft['cum_spend_before']
draft['pick_in_team'] = draft.groupby('Manager').cumcount() + 1
ROSTER_SIZE = int(draft.groupby('Manager')['pick_in_team'].max().max())
draft['picks_left'] = (ROSTER_SIZE + 1 - draft['pick_in_team']).clip(lower=1)

# ---- (A) market-memory anchor ----
RATIO_CAP = (0.6, 1.8)

def anchor_calc(row):
    p25, p26 = row['FPts_2425'], row['FPts_2526']
    b25, b26 = row['bid_2425'], row['bid_2526']
    have25 = pd.notna(b25) and p25 and p25 > 10
    have26 = pd.notna(b26) and p26 and p26 > 10
    if not have25 and not have26:
        return np.nan
    recent_price = b26 if have26 else b25
    if have25 and have26:
        pts_baseline = 0.7 * p26 + 0.3 * p25   # recency-weighted, smooths a one-off injury/fluke season
    else:
        pts_baseline = p26 if have26 else p25
    ratio = float(np.clip(row['use_points'] / pts_baseline, *RATIO_CAP))
    return recent_price * ratio

draft['anchor_price'] = draft.apply(anchor_calc, axis=1)

# ---- (B) hedonic curve, fit per position directly on real 2026-27 bids ----
POSITIONS = ['F', 'M', 'D', 'G']
fits = {}
for pos in POSITIONS:
    sub = draft[draft['Pos'] == pos]
    X = np.column_stack([np.log(sub['use_points']), np.log(sub['remaining_before']), np.log(sub['picks_left']), np.ones(len(sub))])
    y = np.log(sub['Bid']).values
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ coef
    ss_res = np.sum((y - pred) ** 2)
    ss_tot = np.sum((y - y.mean()) ** 2)
    r2 = 1 - ss_res / ss_tot
    fits[pos] = {'b_points': coef[0], 'b_remaining': coef[1], 'b_picksleft': coef[2], 'const': coef[3], 'r2': round(r2, 3), 'n': len(sub)}
    print(f"{pos}: n={len(sub):3d}  hedonic R²={r2:.3f}")

def hedonic_calc(row):
    c = fits[row['Pos']]
    return float(np.exp(c['b_points'] * np.log(row['use_points']) + c['b_remaining'] * np.log(row['remaining_before'])
                         + c['b_picksleft'] * np.log(row['picks_left']) + c['const']))

draft['hedonic_price'] = draft.apply(hedonic_calc, axis=1)

# ---- blend: geometric mean where both signals exist ----
draft['fair_value'] = np.where(draft['anchor_price'].notna(),
                                np.sqrt(draft['anchor_price'] * draft['hedonic_price']),
                                draft['hedonic_price']).round(1)

draft['delta'] = (draft['Bid'] - draft['fair_value']).round(1)
draft['delta_pct'] = np.where(draft['fair_value'] > 0, draft['delta'] / draft['fair_value'] * 100, np.nan)

# ---- reputation-vs-form divergence flag (where we have both signals) ----
def signal(row):
    if pd.isna(row['anchor_price']):
        return 'no price history'
    ratio = row['anchor_price'] / row['hedonic_price']
    if ratio >= 1.8:
        return 'priced on reputation'      # market memory far above what current output alone would fetch
    if ratio <= 0.55:
        return 'undervalued by history'    # current output far ahead of what past price would suggest
    return 'aligned'

draft['signal'] = draft.apply(signal, axis=1)
print('\nSignal breakdown:')
print(draft['signal'].value_counts())

print('\nDelta stats:')
print(draft['delta'].describe())
print(draft['delta'].quantile([.05, .1, .25, .5, .75, .9, .95]))

def classify(row):
    if row['Bid'] <= 3 and row['fair_value'] <= 6:
        return 'negligible'
    d = row['delta']
    if d >= 80:
        return 'significant overpay'
    if d >= 25:
        return 'overpaid'
    if d <= -40:
        return 'absolute steal'
    if d <= -15:
        return 'underpaid / good value'
    return 'fair value'

draft['verdict'] = draft.apply(classify, axis=1)
print('\n' + str(draft['verdict'].value_counts()))

out_cols = ['PlayerID', 'Player', 'Pos', 'Team', 'Manager', 'Pick', 'Bid', 'proj_Points', 'v2_Points', 'use_points',
            'confidence', 'remaining_before', 'picks_left', 'anchor_price', 'hedonic_price', 'fair_value',
            'delta', 'delta_pct', 'signal', 'verdict', 'bid_2425', 'bid_2526']
draft[out_cols].sort_values('delta', ascending=False).to_csv('fair_value_v3_full.csv', index=False)
print('\nWrote fair_value_v3_full.csv')

mgr = draft.groupby('Manager').agg(total_bid=('Bid', 'sum'), total_fair=('fair_value', 'sum'), n_players=('Player', 'count')).reset_index()
mgr['net'] = (mgr['total_bid'] - mgr['total_fair']).round(1)
mgr['total_fair'] = mgr['total_fair'].round(1)
mgr = mgr.sort_values('net')
print('\n=== Manager net (bid - fair value), negative = value gained ===')
print(mgr.to_string(index=False))
mgr.to_csv('fair_value_v3_manager_summary.csv', index=False)

print('\n=== Top 15 steals ===')
print(draft.sort_values('delta').head(15)[['Player', 'Manager', 'Bid', 'fair_value', 'delta', 'verdict']].to_string(index=False))
print('\n=== Top 15 overpays ===')
print(draft.sort_values('delta', ascending=False).head(15)[['Player', 'Manager', 'Bid', 'fair_value', 'delta', 'verdict']].to_string(index=False))

with open('fair_value_v3_fits.json', 'w') as f:
    json.dump(fits, f, indent=2)
print('\nWrote fair_value_v3_fits.json')
