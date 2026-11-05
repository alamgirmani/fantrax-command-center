#!/usr/bin/env python3
"""Autosub test (rule from user 2026-10-25, confirmed: 0 minutes, SAME position like for like):
if a starter does not play at all in the gameweek, the highest-scoring same-position bench player
replaces him at end of GW (batch job before GW closes). Use variant="samepos".
Compare snapshot-starters-sum with/without autosub to the real score, per team-week."""
import sys, json
sys.path.insert(0, '/home/claude/fantrax')
import live_pipeline as lp
st = lp.load_state(json_path='/home/claude/fantrax/live-season-state.json')
pl = lp.load_players_index_reconciled(st)
pw = st['player_weeks']
raw = {}
for w in pw:
    for pid, r in w['stats'].items(): raw[pid] = r['raw']
POS = lambda p: (pl.get(p) or {}).get('pos') or raw.get(p, {}).get('Position', '?')
ELIG = lambda p: set((pl.get(p) or {}).get('posEligible') or str(POS(p)).split(','))
NAME = lambda p: (pl.get(p) or {}).get('name') or raw.get(p, {}).get('Player', p)
def delta(pid, i):
    a = pw[i]['stats'].get(pid); b = pw[i-1]['stats'].get(pid, {}).get('FPts', 0.0) if i > 0 else 0.0
    return (a['FPts'] if a else b) - b
def gpd(pid, i):
    a = pw[i]['stats'].get(pid); b = pw[i-1]['stats'].get(pid, {}).get('GP', 0.0) if i > 0 else 0.0
    ra = (a['raw'].get('GP') if a else None)
    try: ra = float(ra)
    except Exception: return None
    try: b = float(pw[i-1]['stats'].get(pid, {}).get('raw', {}).get('GP', 0) or 0) if i > 0 else 0.0
    except Exception: b = 0.0
    return ra - b
def run(variant='any', verbose=False):
    ok0 = ok1 = n = 0; rows = []
    for i in range(len(pw)):
        g = f'GW{i+1}'
        if g not in st['matchups'] or g not in st['starting_xi']: continue
        for m in st['matchups'][g]:
            for side, k in (('away', 'awayFPts'), ('home', 'homeFPts')):
                mgr = m[side]; real = m[k]
                ro = st['team_rosters'][g][mgr]; xi = set(st['starting_xi'][g][mgr])
                starters = [p for p in ro if p in xi]; bench = [p for p in ro if p not in xi]
                base = sum(delta(p, i) for p in starters)
                dnp = [p for p in starters if (gpd(p, i) == 0)]
                used = set(); add = 0.0; subs = []
                for p in dnp:
                    cands = [b for b in bench if b not in used and gpd(b, i) not in (0, None)]
                    if variant == 'samepos': cands = [b for b in cands if ELIG(b) & ELIG(p)]
                    if not cands: continue
                    best = max(cands, key=lambda b: delta(b, i))
                    used.add(best); add += delta(best, i) - delta(p, i); subs.append((NAME(p), NAME(best), delta(best, i)))
                n += 1
                e0 = abs(base - real) < 0.01; e1 = abs(base + add - real) < 0.01
                ok0 += e0; ok1 += e1
                rows.append((g, mgr, real, round(base, 2), round(base + add, 2), subs))
    return n, ok0, ok1, rows
if __name__ == '__main__':
    for v in ('any', 'samepos'):
        n, a, b, rows = run(v)
        print(v, 'team-weeks', n, 'snapshot exact', a, 'with autosub exact', b)
    n, a, b, rows = run('any')
    for r in rows:
        if r[0] in ('GW8', 'GW7') : print(r)
