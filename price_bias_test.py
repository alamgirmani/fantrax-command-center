#!/usr/bin/env python3
"""Price-bias test: do managers start the player they paid more for over a same-position
bench player who then outscores him? Re-runnable weekly (house-rules #5: a tilt to monitor,
not a verdict). Pairs = (benched b, started s), same position, same manager-week, both prices
known and different. Price = what THAT manager paid: auction bid (draft-day owner == manager)
or their waiver bid (claim_pairs addPid). Starters = week-end snapshot (lock), so mid-week
swaps are not captured. Output: dict, also printed.
"""
import sys, json, csv, random
sys.path.insert(0, '/home/claude/fantrax')
import live_pipeline as lp
from collections import defaultdict

def run(state=None, upto=None, verbose=True, exclude_dnp=True):
    state = state or lp.load_state(json_path='/home/claude/fantrax/live-season-state.json')
    pl = lp.load_players_index_reconciled(state)
    POS = {p: v.get('pos') for p, v in pl.items()}
    elig = lambda p_: set((pl.get(p_) or {}).get('posEligible') or str(POS.get(p_) or '').split(','))
    draft = {}
    for r in csv.DictReader(open('/home/claude/fantrax/current_rosters_v2.csv')):
        pid = r.get('PlayerID') or (r.get('ID') or '').strip('*')
        try: b = float(r.get('Bid'))
        except Exception: continue
        draft[pid] = (lp.canon_mgr(r.get('CurrentTeam')), b)
    claim = {}
    for c in sorted(state['claim_pairs'], key=lambda c: c['dt']):
        if c.get('addPid') and c.get('bid') is not None:
            claim[(c['manager'], c['addPid'])] = c['bid']
    pw = state['player_weeks']
    def delta(pid, i):
        r = pw[i]['stats'].get(pid)
        if r is None: return 0.0
        prev = pw[i-1]['stats'].get(pid, {}).get('FPts', 0.0) if i > 0 else 0.0
        return r['FPts'] - prev
    def gp(pid, i):
        r = pw[i]['stats'].get(pid)
        if r is None: return None
        try:
            cur = float(r['raw'].get('GP'))
            prow = pw[i-1]['stats'].get(pid) if i > 0 else None
            return cur - (float(prow['raw'].get('GP')) if prow else 0.0)
        except Exception:
            return None
    def price(mgr, pid):
        if (mgr, pid) in claim: return claim[(mgr, pid)]
        d = draft.get(pid)
        if d and d[0] == mgr: return d[1]
        return None
    pairs = []
    n = len(pw) if upto is None else upto
    for i in range(n):
        g = f'GW{i+1}'
        if g not in state['team_rosters'] or g not in state['starting_xi']: continue
        for mgr, ro in state['team_rosters'][g].items():
            xi = set(state['starting_xi'][g].get(mgr, []))
            # autosub (user rule 2026-10-25): 0-game starter replaced by the best SAME-position bench player
            dnp_s = [p_ for p_ in ro if p_ in xi and gp(p_, i) == 0]
            used = set()
            for d_ in dnp_s:
                c_ = [b_ for b_ in ro if b_ not in xi and b_ not in used and (gp(b_, i) or 0) > 0 and (elig(b_) & elig(d_))]
                if c_: used.add(max(c_, key=lambda b_: delta(b_, i)))
            for b in ro:
                if b in xi or b in used: continue
                for s in ro:
                    if s not in xi or POS.get(s) != POS.get(b): continue
                    if exclude_dnp and gp(s, i) == 0: continue  # autosub: a non-playing starter is replaced at end of GW, not a lineup choice
                    pb, ps = price(mgr, b), price(mgr, s)
                    if pb is None or ps is None or pb == ps: continue
                    db, ds = delta(b, i), delta(s, i)
                    if db == ds: continue
                    pricier_started = ps > pb
                    pricier_scored_more = (ds > db) if pricier_started else (db > ds)
                    pairs.append(dict(gw=i+1, mgr=mgr, pricier_started=pricier_started, pricier_wins=pricier_scored_more))
    def tilt(ps):
        if not ps: return None
        a = sum(p['pricier_started'] for p in ps)/len(ps)*100
        w = sum(p['pricier_wins'] for p in ps)/len(ps)*100
        return dict(n=len(ps), start_pricier=round(a, 1), pricier_outscores=round(w, 1), tilt=round(a-w, 1))
    out = {'all': tilt(pairs)}
    out['by_gw_block'] = {}
    mx = max(p['gw'] for p in pairs)
    for lo in range(1, mx+1, 3):
        out['by_gw_block'][f'GW{lo}-{min(lo+2, mx)}'] = tilt([p for p in pairs if lo <= p['gw'] <= lo+2])
    out['by_gw'] = {f'GW{g}': tilt([p for p in pairs if p['gw'] == g]) for g in range(1, mx+1)}
    out['by_mgr'] = {m: tilt([p for p in pairs if p['mgr'] == m]) for m in sorted({p['mgr'] for p in pairs})}
    random.seed(1)
    bs = []
    for _ in range(2000):
        s = [random.choice(pairs) for _ in pairs]
        bs.append(tilt(s)['tilt'])
    bs.sort(); out['boot95'] = (bs[50], bs[1950])
    if verbose: print(json.dumps(out, indent=1, ensure_ascii=False))
    return out, pairs

if __name__ == '__main__':
    run()
