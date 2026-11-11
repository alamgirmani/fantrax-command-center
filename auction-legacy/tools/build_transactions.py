import pandas as pd, numpy as np, re, json, unicodedata
from datetime import datetime

def norm_name(s):
    return unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower().strip()

RENAME = {"BlackMamba":"TrustTheProcessFC", "LiverBird":"Goal Digger's XI"}
def canon(m):
    return RENAME.get(m, m)

def parse_date(s):
    return datetime.strptime(s, "%a %b %d, %Y, %I:%M%p")

def load_claims(path, season):
    df = pd.read_csv(path)
    df.columns = ['Player','PlayerTeam','Position','Type','Manager','Bid','Pr','Grp','Date','GW']
    df['dt'] = df['Date'].apply(parse_date)
    df['Bid'] = pd.to_numeric(df['Bid'], errors='coerce').fillna(0)
    df['Season'] = season
    df['GWblank'] = df['GW'].isna() | (df['GW'].astype(str).str.strip()=='')
    return df

def load_trades(path, season):
    df = pd.read_csv(path)
    df.columns = ['Player','PlayerTeam','Position','From','To','Obj','Date','GW']
    df['dt'] = df['Date'].apply(parse_date)
    df['Season'] = season
    df['GWblank'] = df['GW'].isna() | (df['GW'].astype(str).str.strip()=='')
    return df

c25 = load_claims('claims_2425.csv', '2024-25')
c26 = load_claims('claims_2526.csv', '2025-26')
t25 = load_trades('trades_2425.csv', '2024-25')
t26 = load_trades('trades_2526.csv', '2025-26')

claims_raw = pd.concat([c25, c26], ignore_index=True)
n_before = len(claims_raw)
# drop failed/unexecuted claim attempts (blank Gameweek = did not actually process)
claims_all = claims_raw[~claims_raw['GWblank']].copy()
failed_claims = claims_raw[claims_raw['GWblank']].copy()
print(f'Filtered out {n_before-len(claims_all)} failed-bid rows (blank GW) of {n_before}')

trades_raw = pd.concat([t25, t26], ignore_index=True)
n_trades_before = len(trades_raw)
# Same flag applies to trades: blank Gameweek = proposed but never executed/vetoed/superseded.
# Verified against end-of-season roster ownership (players_2425/2526.csv 'Status' field) for
# the Welbeck-for-Rodri, Welbeck-for-Bernardo-Silva, Kudus+Porro-for-Palmer, and Wirtz-for-
# Kolo-Muani trades: in every case the blank-GW version never actually moved the players.
trades_all = trades_raw[~trades_raw['GWblank']].copy()
failed_trades_raw = trades_raw[trades_raw['GWblank']].copy()
print(f'Filtered out {n_trades_before-len(trades_all)} failed-trade rows (blank GW) of {n_trades_before}')

p24 = pd.read_csv('players_2425.csv')
p25 = pd.read_csv('players_2526.csv')
lookup = {}
lookup_norm = {}
for _, r in p24.iterrows():
    lookup[('2024-25', r['Player'])] = (r['FPts'], r['FP/G'])
    lookup_norm[('2024-25', norm_name(r['Player']))] = (r['FPts'], r['FP/G'])
for _, r in p25.iterrows():
    lookup[('2025-26', r['Player'])] = (r['FPts'], r['FP/G'])
    lookup_norm[('2025-26', norm_name(r['Player']))] = (r['FPts'], r['FP/G'])

def get_stats(season, player):
    # exact match first, then fall back to a diacritic-insensitive match (the transaction
    # log and the player-points export don't always agree on accents, e.g. "João Palhinha"
    # vs "Joao Palhinha" - without this fallback those rows silently lose their FPts value).
    if (season, player) in lookup:
        return lookup[(season, player)]
    return lookup_norm.get((season, norm_name(player)), (np.nan, np.nan))

pairs = []
unmatched = []
for (season, manager), g in claims_all.groupby(['Season','Manager']):
    g = g.sort_values('dt')
    claims = g[g['Type']=='Claim'].to_dict('records')
    drops = g[g['Type']=='Drop'].to_dict('records')
    n = min(len(claims), len(drops))
    for i in range(n):
        pairs.append({
            'Season': season, 'Manager': manager,
            'AddPlayer': claims[i]['Player'], 'AddTeam': claims[i]['PlayerTeam'], 'AddPos': claims[i]['Position'],
            'Bid': claims[i]['Bid'], 'GW': claims[i]['GW'], 'dt': claims[i]['dt'],
            'DropPlayer': drops[i]['Player'], 'DropTeam': drops[i]['PlayerTeam'], 'DropPos': drops[i]['Position'],
        })
    for i in range(n, len(claims)):
        unmatched.append({'Season':season,'Manager':manager,'Type':'Claim-only','Player':claims[i]['Player'],'Bid':claims[i]['Bid'],'dt':claims[i]['dt']})
    for i in range(n, len(drops)):
        unmatched.append({'Season':season,'Manager':manager,'Type':'Drop-only','Player':drops[i]['Player'],'dt':drops[i]['dt']})

pairs = pd.DataFrame(pairs)
unmatched = pd.DataFrame(unmatched)
print('Paired moves:', len(pairs), 'Unmatched standalone:', len(unmatched))

pairs['AddFPts'], pairs['AddFPG'] = zip(*pairs.apply(lambda r: get_stats(r['Season'], r['AddPlayer']), axis=1))
pairs['DropFPts'], pairs['DropFPG'] = zip(*pairs.apply(lambda r: get_stats(r['Season'], r['DropPlayer']), axis=1))
pairs['DeltaFPts'] = pairs['AddFPts'] - pairs['DropFPts']
pairs['DeltaFPG'] = pairs['AddFPG'] - pairs['DropFPG']
pairs['ManagerCanon'] = pairs['Manager'].apply(canon)

pairs.to_csv('waiver_pairs.csv', index=False)
unmatched.to_csv('waiver_unmatched.csv', index=False)

miss_add = pairs['AddFPts'].isna().sum()
miss_drop = pairs['DropFPts'].isna().sum()
print('missing add stats:', miss_add, '/', len(pairs), 'missing drop stats:', miss_drop, '/', len(pairs))

# sanity: bid distribution now
print(pairs['Bid'].describe())
print(pairs.groupby('ManagerCanon').size().sort_values(ascending=False))

# ---------------- TRADES ----------------
def canon_side(x):
    return canon(x) if x not in ('(Drop)',) else x

trades_all['FromC'] = trades_all['From'].apply(canon_side)
trades_all['ToC'] = trades_all['To'].apply(canon_side)

events = []
for (season, dt), g in trades_all.groupby(['Season','dt']):
    teams = sorted(set(g['FromC']) | set(g['ToC']) - {'(Drop)'})
    players = sorted(g[g['Player'].str.startswith('Budget')==False]['Player'].tolist())
    events.append({'season':season,'dt':dt,'teams':teams,'players':players,'rows':g})

# dedupe near-identical events (same teams+players within 3 days) - keep latest
events_sorted = sorted(events, key=lambda e: e['dt'])
kept = []
for e in events_sorted:
    dup = False
    for k in kept:
        if k['season']==e['season'] and k['teams']==e['teams'] and k['players']==e['players'] and abs((e['dt']-k['dt']).total_seconds()) < 3*24*3600:
            dup = True
            # replace with the later one
            kept.remove(k)
            kept.append(e)
            break
    if not dup:
        kept.append(e)

print(f'Trade events: {len(events)} raw -> {len(kept)} deduped')

trade_rows = []
for e in kept:
    g = e['rows']
    for _, r in g.iterrows():
        if str(r['Player']).startswith('Budget Amount'):
            amt = float(re.search(r'[\d.]+', r['Player']).group())
            trade_rows.append({'season':e['season'],'dt':e['dt'],'asset':'BUDGET','amount':amt,
                                'from':r['FromC'],'to':r['ToC'],'player':None,'playerTeam':None,'pos':None})
        else:
            trade_rows.append({'season':e['season'],'dt':e['dt'],'asset':'PLAYER','amount':None,
                                'from':r['FromC'],'to':r['ToC'],'player':r['Player'],'playerTeam':r['PlayerTeam'],'pos':r['Position']})

trade_df = pd.DataFrame(trade_rows)
trade_df['FPts'] = trade_df.apply(lambda r: get_stats(r['season'], r['player'])[0] if r['asset']=='PLAYER' else np.nan, axis=1)
trade_df['FPG'] = trade_df.apply(lambda r: get_stats(r['season'], r['player'])[1] if r['asset']=='PLAYER' else np.nan, axis=1)
trade_df.to_csv('trade_ledger.csv', index=False)
print(trade_df.head(20))

# event id for grouping
trade_df['event_id'] = trade_df.groupby(['season','dt']).ngroup()
trade_df.to_csv('trade_ledger.csv', index=False)
print('unique events:', trade_df['event_id'].nunique())

# ---------------- FAILED TRADES (proposed, never executed) ----------------
failed_trades_raw['FromC'] = failed_trades_raw['From'].apply(canon_side)
failed_trades_raw['ToC'] = failed_trades_raw['To'].apply(canon_side)

ft_events = []
for (season, dt), g in failed_trades_raw.groupby(['Season','dt']):
    teams = sorted(set(g['FromC']) | set(g['ToC']) - {'(Drop)'})
    players = sorted(g[g['Player'].str.startswith('Budget')==False]['Player'].tolist())
    ft_events.append({'season':season,'dt':dt,'teams':teams,'players':players,'rows':g})

failed_trade_rows = []
for e in ft_events:
    g = e['rows']
    assets = []
    for _, r in g.iterrows():
        if str(r['Player']).startswith('Budget Amount'):
            amt = float(re.search(r'[\d.]+', r['Player']).group())
            assets.append({'type':'budget','amount':amt,'from':r['FromC'],'to':r['ToC']})
        else:
            fpts, _ = get_stats(e['season'], r['Player'])
            assets.append({'type':'player','player':r['Player'],'team':r['PlayerTeam'],'fpts':fpts,'from':r['FromC'],'to':r['ToC']})
    # was this ever renegotiated into a real trade between the same two teams, sharing at
    # least one of the same players, within 30 days? (team-pair alone is too loose - Emperors
    # United and Feviquick 11 traded again in Dec 2025 over entirely different players than
    # the failed Nov 2025 Wirtz/Kolo Muani proposal, which was never actually redone.)
    e_players = set(a.get('player') for a in assets if a['type']=='player')
    superseded = False
    for k in kept:
        if k['season']==e['season'] and set(k['teams'])==set(e['teams']) and 0 <= (k['dt']-e['dt']).total_seconds() <= 30*24*3600:
            k_players = set(k['players'])
            if e_players & k_players:
                superseded = True
    failed_trade_rows.append({'season':e['season'],'date':str(e['dt']),'teams':e['teams'],'assets':assets,'renegotiated':superseded})

with open('failed_trades.json','w') as f:
    json.dump(failed_trade_rows, f, indent=2, default=str)
print(f'Failed trade events: {len(failed_trade_rows)}')
for ft in failed_trade_rows:
    print(' ', ft['date'], ft['teams'], '-> renegotiated later:' if ft['renegotiated'] else '-> NEVER redone:',
          [(a.get('player') or f"${a.get('amount')}") for a in ft['assets']])

# ---------------- FAILED BIDS (waiver claims that lost, blank GW) ----------------
# Reconstruct, where possible, who actually won the same player around the same time,
# so a failed bid can be read as "lost a bidding war to X" rather than just noise.
failed_bids = failed_claims[failed_claims['Type']=='Claim'].copy()
failed_bids['ManagerCanon'] = failed_bids['Manager'].apply(canon)
failed_bids['FPts'], failed_bids['FPG'] = zip(*failed_bids.apply(lambda r: get_stats(r['Season'], r['Player']), axis=1))

won_by_player = {}
for _, r in pairs.iterrows():
    won_by_player.setdefault((r['Season'], r['AddPlayer']), []).append({'winner': r['ManagerCanon'], 'bid': r['Bid'], 'dt': r['dt']})

def find_winner(season, player, dt):
    cands = won_by_player.get((season, player), [])
    if not cands:
        return None
    # closest in time
    best = min(cands, key=lambda c: abs((c['dt']-dt).total_seconds()))
    if abs((best['dt']-dt).total_seconds()) <= 21*24*3600:
        return best
    return None

winners = failed_bids.apply(lambda r: find_winner(r['Season'], r['Player'], r['dt']), axis=1)
failed_bids['WonBy'] = [w['winner'] if w else None for w in winners]
failed_bids['WinningBid'] = [w['bid'] if w else None for w in winners]
failed_bids['BidGap'] = failed_bids['WinningBid'] - failed_bids['Bid']

failed_bids_out = failed_bids[['Season','ManagerCanon','Player','PlayerTeam','Position','Bid','FPts','dt','WonBy','WinningBid','BidGap']]
failed_bids_out.to_csv('failed_bids.csv', index=False)
print(f'Failed bid rows: {len(failed_bids_out)}, identified winner for {failed_bids_out["WonBy"].notna().sum()}')
print(failed_bids_out.groupby('ManagerCanon').size().sort_values(ascending=False))
