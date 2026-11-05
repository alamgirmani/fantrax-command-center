"""
v3: same weekly lineup-optimization simulation as before, but scoring engine
swapped to Fantrax's own 2026-27 projected FPts/FP-G (uploaded by the user),
which the comparison against our historical-blend v2 model shows is far better
informed for players with little/no 2024-26 track record (new-to-EPL signings,
promoted-club players, breakouts) - see analysis in chat.
"""
import pandas as pd, numpy as np, json

np.random.seed(42)

fx = pd.read_csv('projected_2627_fantrax.csv')
fx['PlayerID'] = fx['ID'].str.strip('*')
fx = fx.rename(columns={'FPts':'fx_FPts','FP/G':'fx_FPG'})

cur = pd.read_csv('current_rosters_v2.csv')
df = cur.merge(fx[['PlayerID','fx_FPts','fx_FPG']], on='PlayerID', how='left')

# derive proj games from fx (fx_FPts / fx_FPG), safe divide
df['fx_games'] = np.where(df['fx_FPG']>0, df['fx_FPts']/df['fx_FPG'], 0.0)
df['fx_games'] = df['fx_games'].clip(upper=38)
df['fx_FPG'] = df['fx_FPG'].fillna(0.0)
df['fx_FPts'] = df['fx_FPts'].fillna(0.0)

TEAMS = sorted(df['CurrentTeam'].unique())
N_WEEKS = 38
N_SIM = 400
CV = 0.45
sigma = np.sqrt(np.log(1 + CV**2))

POS_MIN = {'G':1, 'D':3, 'M':3, 'F':1}
POS_MAX = {'G':1, 'D':5, 'M':5, 'F':3}
TOTAL_STARTERS = 11

rosters = {}
for team in TEAMS:
    sub = df[df['CurrentTeam']==team]
    players = []
    for _, r in sub.iterrows():
        elig = [p for p in str(r['Position']).split(',') if p in POS_MIN]
        if not elig:
            continue
        players.append({
            'player': r['Player'], 'elig': elig,
            'fpg': float(r['fx_FPG']), 'games': float(r['fx_games']),
        })
    rosters[team] = players

def select_lineup(avail_players):
    order = sorted(range(len(avail_players)), key=lambda i: -avail_players[i]['score'])
    counts = {'G':0,'D':0,'M':0,'F':0}
    chosen = []
    for i in order:
        if len(chosen) >= TOTAL_STARTERS:
            break
        elig = avail_players[i]['elig']
        below_min = [p for p in elig if counts[p] < POS_MIN[p]]
        if below_min:
            target = min(below_min, key=lambda p: counts[p]-POS_MIN[p])
        else:
            under_max = [p for p in elig if counts[p] < POS_MAX[p]]
            if not under_max:
                continue
            target = max(under_max, key=lambda p: POS_MAX[p]-counts[p])
        counts[target] += 1
        chosen.append(i)
    return chosen, counts

def round_robin_schedule(teams, n_weeks):
    t = list(teams)
    if len(t) % 2 == 1:
        t.append(None)
    n = len(t)
    rounds = []
    rest = t[1:]
    fixed = t[0]
    for r in range(n-1):
        arr = [fixed] + rest
        half = n//2
        pr = []
        for i in range(half):
            a, b = arr[i], arr[n-1-i]
            if a is not None and b is not None:
                pr.append((a,b))
        rounds.append(pr)
        rest = [rest[-1]] + rest[:-1]
    sched = []
    i = 0
    while len(sched) < n_weeks:
        sched.append(rounds[i % len(rounds)])
        i += 1
    return sched[:n_weeks]

schedule = round_robin_schedule(TEAMS, N_WEEKS)

player_starts = {team: {p['player']: 0 for p in rosters[team]} for team in TEAMS}
player_points = {team: {p['player']: 0.0 for p in rosters[team]} for team in TEAMS}
team_season_points = {team: [] for team in TEAMS}
team_wins = {team: [] for team in TEAMS}

for sim in range(N_SIM):
    wins = {team: 0 for team in TEAMS}
    season_total = {team: 0.0 for team in TEAMS}

    for wk in range(N_WEEKS):
        week_team_score = {}
        for team in TEAMS:
            roster = rosters[team]
            avail = []
            idx_map = []
            for pi, p in enumerate(roster):
                if p['games'] <= 0:
                    continue
                if np.random.random() < (p['games']/N_WEEKS):
                    shock = np.random.lognormal(mean=-0.5*sigma**2, sigma=sigma)
                    score = p['fpg'] * shock
                    avail.append({'elig': p['elig'], 'score': score})
                    idx_map.append(pi)
            chosen, counts = select_lineup(avail)
            wk_score = sum(avail[i]['score'] for i in chosen)
            week_team_score[team] = wk_score
            season_total[team] += wk_score
            for i in chosen:
                pname = roster[idx_map[i]]['player']
                player_starts[team][pname] += 1
                player_points[team][pname] += avail[i]['score']
        for (a, b) in schedule[wk]:
            if week_team_score[a] > week_team_score[b]:
                wins[a] += 1
            elif week_team_score[b] > week_team_score[a]:
                wins[b] += 1

    for team in TEAMS:
        team_season_points[team].append(season_total[team])
        team_wins[team].append(wins[team])

results = {}
for team in TEAMS:
    pts = np.array(team_season_points[team])
    wns = np.array(team_wins[team])
    results[team] = {
        'meanSeasonPoints': round(float(pts.mean()),1),
        'meanWins': round(float(wns.mean()),2),
        'winPct': round(float(wns.mean())/N_WEEKS*100,1),
        'leaguePoints': round(float(wns.mean())*3,1),
    }

ranks_accum = {team: [] for team in TEAMS}
for s in range(N_SIM):
    snap = sorted(TEAMS, key=lambda t: (-team_wins[t][s], -team_season_points[t][s]))
    for rank, team in enumerate(snap, start=1):
        ranks_accum[team].append(rank)

for team in TEAMS:
    ranks = np.array(ranks_accum[team])
    results[team]['meanRank'] = round(float(ranks.mean()),2)
    results[team]['modeRank'] = int(np.bincount(ranks).argmax())
    results[team]['rankP10'] = int(np.percentile(ranks, 10))
    results[team]['rankP90'] = int(np.percentile(ranks, 90))

player_summary = {}
for team in TEAMS:
    plist = []
    for p in rosters[team]:
        name = p['player']
        exp_starts = player_starts[team][name] / N_SIM
        exp_pts = player_points[team][name] / N_SIM
        plist.append({
            'player': name, 'pos': '/'.join(p['elig']), 'projFPG': round(p['fpg'],2),
            'projGames': round(p['games'],1), 'rawSeasonProj': round(p['fpg']*p['games'],1),
            'expStarts': round(exp_starts,1), 'expPoints': round(exp_pts,1),
            'benchLoss': round(p['fpg']*p['games'] - exp_pts, 1),
        })
    plist.sort(key=lambda x: -x['expPoints'])
    player_summary[team] = plist

with open('sim_results_v3.json','w') as f:
    json.dump({'results': results, 'players': player_summary, 'nSim': N_SIM, 'nWeeks': N_WEEKS}, f)

print("=== TEAM STANDINGS v3 (Fantrax's own projections, mean of", N_SIM, "sims) ===")
order = sorted(TEAMS, key=lambda t: results[t]['meanRank'])
for t in order:
    r = results[t]
    print(f"{t:20s} meanRank={r['meanRank']:.2f} (mode {r['modeRank']}, p10-p90 {r['rankP10']}-{r['rankP90']})  "
          f"W={r['meanWins']:.1f}/38  pts={r['leaguePoints']:.0f}  seasonFPts={r['meanSeasonPoints']:.0f}")

print()
print("=== EMPERORS UNITED PLAYER BREAKDOWN v3 ===")
for p in player_summary['Emperors United']:
    print(f"{p['player']:22s} {p['pos']:6s} rawProj={p['rawSeasonProj']:7.1f}  expStarts={p['expStarts']:5.1f}/38  expPoints={p['expPoints']:7.1f}  benchLoss={p['benchLoss']:6.1f}")
