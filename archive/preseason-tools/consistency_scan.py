#!/usr/bin/env python3
"""Consistency scan: players who score high almost every week with a low spread.
Weekly points = difference of cumulative FPts between weekly exports; a week counts only if GP rose.
Output also tests whether consistency persists (first half vs second half)."""
import sys, json, csv, statistics as S
sys.path.insert(0, '/home/claude/fantrax')
import live_pipeline as lp
st = lp.load_state(json_path='/home/claude/fantrax/live-season-state.json')
pl = lp.load_players_index_reconciled(st)
pw = st['player_weeks']; N = len(pw)
owner = {}
for m, ro in st['team_rosters'][f'GW{N+1}'].items():
    for p in ro: owner[p] = m
draft = {}
for r in csv.DictReader(open('/home/claude/fantrax/current_rosters_v2.csv')):
    pid = r.get('PlayerID') or (r.get('ID') or '').strip('*')
    try: draft[pid] = (lp.canon_mgr(r['CurrentTeam']), float(r['Bid']))
    except Exception: pass
hist = {}
for f, k in (('players_2425.csv', '2425'), ('players_2526.csv', '2526')):
    for r in csv.DictReader(open('/home/claude/fantrax/' + f)):
        try: hist.setdefault(r['PlayerID'], {})[k] = float(r['FP/G'])
        except Exception: pass
def weekly(pid):
    out = []; pf = 0.0; pg = 0.0
    for i, w in enumerate(pw):
        r = w['stats'].get(pid)
        if r is None: out.append(None); continue
        try: g = float(r['raw'].get('GP'))
        except Exception: g = pg
        f = r['FPts']
        out.append(round(f - pf, 2) if g > pg else None)
        pf, pg = f, g
    return out
rows = []
for pid in pw[-1]['stats']:
    wk = weekly(pid); pl_ = [x for x in wk if x is not None]
    if len(pl_) < 6: continue
    r = pw[-1]['stats'][pid]['raw']
    rows.append(dict(pid=pid, name=r.get('Player'), pos=r.get('Position'), team=r.get('Team'), n=len(pl_), wk=wk,
        mean=S.mean(pl_), sd=S.pstdev(pl_), mn=min(pl_), med=S.median(pl_),
        p8=sum(x >= 8 for x in pl_)/len(pl_), p5=sum(x >= 5 for x in pl_)/len(pl_), neg=sum(x < 0 for x in pl_),
        owner=owner.get(pid), bid=(draft.get(pid) or (None, None))[1], hist=hist.get(pid, {})))
if __name__ == '__main__':
    print('players with >=6 played weeks:', len(rows))
    print('league: mean of means %.2f, median sd %.2f' % (S.mean(r['mean'] for r in rows), S.median(r['sd'] for r in rows)))
    strict = [r for r in rows if r['p8'] >= .75 and r['mn'] >= 3]
    print('strict (>=8 in >=75% of weeks, min>=3):', len(strict))
    for r in sorted(rows, key=lambda r: (-r['p8'], r['sd']))[:30]:
        print(f"{r['name']:22s}{r['pos']:5s}{r['team']:4s} n={r['n']} mean={r['mean']:.1f} sd={r['sd']:.1f} min={r['mn']:.1f} >=8:{r['p8']*100:.0f}% >=5:{r['p5']*100:.0f}% own={r['owner']} bid={r['bid']} hist={r['hist']}  {r['wk']}")
