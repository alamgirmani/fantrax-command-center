"""
Real per-player stat trait engine — upgrades the trait tagging from position-based
proxies to actual counting stats, using the granular per-category Fantrax exports
the user supplied (goals, assists, key passes, tackles won, interceptions,
clearances, aerials, discipline, GK saves/claims/penalty-saves) for the 2024-25 and
2025-26 seasons.

Blended per-game rate stats (recency-weighted 70% recent / 30% prior season, same
scheme already used for the fair-value v3 anchor price) are computed per PlayerID,
then converted to within-position percentiles, then embedded as a permanent,
PlayerID-keyed lookup (real_stats_lookup.json) — the same "market memory" pattern
already used for auction price history, so this survives into any future season's
plain-FPts CSV upload without needing a fresh stat export every time.
"""
import pandas as pd, numpy as np, json, unicodedata

def norm(s):
    if pd.isna(s):
        return ''
    return unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode('ascii').lower().strip()

def load(path):
    d = pd.read_csv(path)
    d['PlayerID'] = d['ID'].astype(str).str.replace('*', '', regex=False)
    return d

out26 = load('stats_2627/outfield_2526.csv')
out25 = load('stats_2627/outfield_2425.csv')
gk26 = load('stats_2627/gk_2526.csv')
gk25 = load('stats_2627/gk_2425.csv')

MIN_GP = 5  # ignore samples with fewer than 5 games played, too noisy

def outfield_rates(row):
    gp = row['GP']
    if gp < MIN_GP:
        return None
    # "Defensive actions" = tackles + interceptions + clearances for defenders/
    # midfielders, where all three genuinely reflect defensive work. For forwards,
    # clearances are mostly incidental (heading clear at a corner, covering a back
    # post) rather than ball-winning/pressing work, and can dominate the combined
    # rate for tall strikers who see little of the ball defensively otherwise —
    # e.g. Haaland's raw sample is 15 tackles+interceptions vs 64 clearances across
    # two seasons. Excluding clearances for forwards keeps the trait reading as
    # genuine pressing/tackling, not aerial/set-piece duty.
    primary_pos = str(row['Position']).split(',')[0].strip()[:1]
    if primary_pos == 'F':
        def_actions = row['TkW'] + row['Int']
    else:
        def_actions = row['TkW'] + row['Int'] + row['CLR']
    return {
        'gp': int(gp),
        'goals_pg': row['G'] / gp,
        'assists_pg': row['AT'] / gp,
        'kp_pg': row['KP'] / gp,
        'sot_pg': row['SOT'] / gp,
        'def_actions_pg': def_actions / gp,
        'tkw_pg': row['TkW'] / gp,
        'int_pg': row['Int'] / gp,
        'clr_pg': row['CLR'] / gp,
        'aer_pg': row['AER'] / gp,
        'bcm_pg': row['BCM'] / gp,
        'dis_pg': row['DIS'] / gp,
        'cs_rate': row['CS'] / gp,
        'cards_pg': (row['YC'] + 2*row['RC']) / gp,
        'goals_total': int(row['G']),
        'assists_total': int(row['AT']),
    }

def gk_rates(row):
    gp = row['GP']
    if gp < MIN_GP:
        return None
    return {
        'gp': int(gp),
        'sv_pg': row['Sv'] / gp,
        'ga_pg': row['GA'] / gp,
        'cs_rate': row['CS'] / gp,
        'hcs_pg': row['HCS'] / gp,
        'sm_pg': row['Sm'] / gp,
        'save_pct': row['Sv'] / max(1, row['Sv'] + row['GA']),
        'pks_total': int(row['PKS']),
        'cards_pg': (row['YC'] + 2*row['RC']) / gp,
    }

def blend(recent, prior):
    """Recency-weighted 70/30 blend, falling back to whichever season exists."""
    if recent and prior:
        out = {}
        for k in recent:
            if k in ('gp', 'goals_total', 'assists_total', 'pks_total'):
                out[k] = recent[k] + prior.get(k, 0)  # totals: sum across seasons
            else:
                out[k] = 0.7*recent[k] + 0.3*prior.get(k, recent[k])
        out['seasons_used'] = 2
        return out
    elif recent:
        out = dict(recent); out['seasons_used'] = 1; return out
    elif prior:
        out = dict(prior); out['seasons_used'] = 1; return out
    return None

# ---- outfield: merge on PlayerID, keep primary position from most recent season ----
out26_idx = out26.set_index('PlayerID')
out25_idx = out25.set_index('PlayerID')
all_ids = set(out26_idx.index) | set(out25_idx.index)

outfield_blended = {}
pos_lookup = {}
outfield_trend = {}  # season-over-season trend, only when both seasons have a real sample
for pid in all_ids:
    r26 = out26_idx.loc[pid] if pid in out26_idx.index else None
    r25 = out25_idx.loc[pid] if pid in out25_idx.index else None
    rr26 = outfield_rates(r26) if r26 is not None else None
    rr25 = outfield_rates(r25) if r25 is not None else None
    b = blend(rr26, rr25)
    if b:
        outfield_blended[pid] = b
        pos_row = r26 if r26 is not None else r25
        pos_lookup[pid] = str(pos_row['Position']).split(',')[0].strip()[:1]
        # Trend: is his attacking output (goals+assists per game) rising or falling
        # season over season, not just what it averages out to blended. Needs a
        # real sample in BOTH seasons and a non-trivial prior baseline (else a tiny
        # prior denominator makes the ratio meaningless/noisy).
        if rr26 and rr25:
            prior_rate = rr25['goals_pg'] + rr25['assists_pg']
            recent_rate = rr26['goals_pg'] + rr26['assists_pg']
            if prior_rate >= 0.12:
                outfield_trend[pid] = {'ratio': round(recent_rate / prior_rate, 3),
                                        'recent_rate': round(recent_rate, 3), 'prior_rate': round(prior_rate, 3)}

gk26_idx = gk26.set_index('PlayerID')
gk25_idx = gk25.set_index('PlayerID')
all_gk_ids = set(gk26_idx.index) | set(gk25_idx.index)

gk_blended = {}
gk_trend = {}
for pid in all_gk_ids:
    r26 = gk26_idx.loc[pid] if pid in gk26_idx.index else None
    r25 = gk25_idx.loc[pid] if pid in gk25_idx.index else None
    rr26 = gk_rates(r26) if r26 is not None else None
    rr25 = gk_rates(r25) if r25 is not None else None
    b = blend(rr26, rr25)
    if b:
        gk_blended[pid] = b
        pos_lookup[pid] = 'G'
        if rr26 and rr25 and rr25['save_pct'] >= 0.10:
            gk_trend[pid] = {'ratio': round(rr26['save_pct'] / rr25['save_pct'], 3),
                              'recent_rate': round(rr26['save_pct'], 3), 'prior_rate': round(rr25['save_pct'], 3)}

print('Outfield players with real rate stats:', len(outfield_blended))
print('GKs with real rate stats:', len(gk_blended))

# ---- percentile ranks, within position, over the blended rate stats ----
def percentiles_for(blended_dict, pos_map, fields):
    # group PlayerIDs by position
    by_pos = {}
    for pid, pos in pos_map.items():
        if pid in blended_dict:
            by_pos.setdefault(pos, []).append(pid)
    pct = {pid: {} for pid in blended_dict}
    for pos, pids in by_pos.items():
        for field in fields:
            vals = sorted((blended_dict[p][field], p) for p in pids)
            n = len(vals)
            for i, (v, p) in enumerate(vals):
                # pct rank = fraction of players at or below this value
                rank = sum(1 for vv, _ in vals if vv <= v) / n
                pct[p][field] = round(rank, 3)
    return pct

OUTFIELD_FIELDS = ['goals_pg', 'assists_pg', 'kp_pg', 'sot_pg', 'def_actions_pg', 'tkw_pg', 'int_pg', 'clr_pg',
                    'aer_pg', 'bcm_pg', 'dis_pg', 'cs_rate', 'cards_pg']
outfield_pct = percentiles_for(outfield_blended, pos_lookup, OUTFIELD_FIELDS)

GK_FIELDS = ['sv_pg', 'ga_pg', 'cs_rate', 'hcs_pg', 'cards_pg', 'save_pct', 'sm_pg']
gk_pct = percentiles_for(gk_blended, {pid: 'G' for pid in gk_blended}, GK_FIELDS)

# ---- assemble final lookup ----
real_stats_lookup = {}
for pid, rates in outfield_blended.items():
    entry = {'pos_group': pos_lookup[pid], 'kind': 'outfield', 'rates': {k: round(v, 3) if isinstance(v, float) else v for k, v in rates.items()}, 'pct': outfield_pct[pid]}
    if pid in outfield_trend:
        entry['trend'] = outfield_trend[pid]
    real_stats_lookup[pid] = entry
for pid, rates in gk_blended.items():
    entry = {'pos_group': 'G', 'kind': 'gk', 'rates': {k: round(v, 3) if isinstance(v, float) else v for k, v in rates.items()}, 'pct': gk_pct[pid]}
    if pid in gk_trend:
        entry['trend'] = gk_trend[pid]
    real_stats_lookup[pid] = entry

print('Total real-stat profiles:', len(real_stats_lookup))

with open('real_stats_lookup.json', 'w') as f:
    json.dump(real_stats_lookup, f)
import os
print('Wrote real_stats_lookup.json,', os.path.getsize('real_stats_lookup.json')/1024, 'KB')

# sanity spot-checks
for name, pid in [('Bruno Fernandes', '05gcr'), ('Haaland', '061vq'), ('James Garner (def mid)', None)]:
    if pid and pid in real_stats_lookup:
        print(name, json.dumps(real_stats_lookup[pid], indent=None))
