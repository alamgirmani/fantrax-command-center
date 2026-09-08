"""GW2 weekly update driver — mirrors run_gw1_team_rosters.py's pattern.
Folds this week's OF/GK stats, claims/drops (cumulative through the GW3
waiver window per Fantrax's export convention), the detailed Standings
export, and all 10 real Team Roster exports into the running state."""
import json
import os
import live_pipeline as lp
from build_live_state import run_weekly_update, FANTRAX_DIR, STATE_PATH

ROSTER_DIR = os.path.join(FANTRAX_DIR, 'uploads_gw2_rosters')

SLUG_TO_MGR = {
    'buildingcontrect': 'Building Contrect',
    'emperorsunited': 'Emperors United',
    'feviquick': 'Feviquick 11',
    'goaldiggers': "Goal Digger's XI",
    'greywardens': 'Grey Wardens',
    'masters': 'Masters xi',
    'pontifex': 'Pontifex ⚜️',
    'redpichu': 'Red Pichu1117',
    'suttavadalondon': 'Sutta_Vada_London',
    'trusttheprocess': 'TrustTheProcessFC',
}

team_roster_paths = {}
for fname in os.listdir(ROSTER_DIR):
    stem = fname.rsplit('.', 1)[0]
    slug = stem.split('KappaBetaPhi', 1)[1]
    mgr = SLUG_TO_MGR.get(slug)
    if not mgr:
        raise SystemExit(f"no manager mapping for slug {slug!r} (file {fname})")
    team_roster_paths[mgr] = os.path.join(ROSTER_DIR, fname)

assert set(team_roster_paths.keys()) == set(lp.MGR_ORDER), \
    f"missing managers: {set(lp.MGR_ORDER) - set(team_roster_paths.keys())}"

state, computed = run_weekly_update(
    'GW2',
    of_csv_path=os.path.join(FANTRAX_DIR, 'real_of_gw2.csv'),
    gk_csv_path=os.path.join(FANTRAX_DIR, 'real_gk_gw2.csv'),
    claims_csv_path=os.path.join(FANTRAX_DIR, 'real_claims_thru_gw3waivers.csv'),
    standings_csv_path=os.path.join(FANTRAX_DIR, 'real_standings_gw2.csv'),
    team_roster_paths=team_roster_paths,
    matchups_csv_path=os.path.join(FANTRAX_DIR, 'real_standings_gw2_matchups.csv'),
)

print('weeks_loaded:', state['meta']['weeks_loaded'])
print('elapsed_gw:', state['meta']['elapsed_gw'])
print('claim_pairs total:', len(state['claim_pairs']))
print('unmatched_claims:', len(state['unmatched_claims']))
print('failed_bids:', len(state['failed_bids']))
print('team_rosters GW2 manager count:', len(state['team_rosters'].get('GW2', {})))
print('starting_xi GW2 manager count:', len(state['starting_xi'].get('GW2', {})))
print('matchups gw labels:', list(state.get('matchups', {}).keys()))
print()
print('=== real schedule luck ===')
for row in computed.get('scheduleLuck', []):
    print(f"{row['manager']:22s} {row['w']}-{row['d']}-{row['l']}  actualPts={row['actualPts']:>4}  "
          f"expWins={row['expWins']:>5.2f}  expPts={row['expPts']:>5.2f}  luckPts={row['luckPts']:>+6.2f}")
print()
for mgr in lp.MGR_ORDER:
    rep = computed['startingXiReports'].get(mgr)
    if not rep:
        print(mgr, '-- NO REPORT')
        continue
    print(f"{mgr:22s} XI pts={rep['teamPtsFromXI']:>6.2f}  autoSubs={len(rep['autoSubs'])}  benchOutscored={len(rep['benchOutscored'])}")
    for a in rep['autoSubs']:
        print(f"    autosub: {a['starterOut']['name']} didn't feature -> auto-subbed for {a['benchIn']['name']} ({a['benchIn']['pts']})")
    for w in rep['benchOutscored']:
        print(f"    descriptive: started {w['started']['name']} ({w['started']['pts']}) < bench {w['benchBeat']['name']} ({w['benchBeat']['pts']}) diff {w['ptsDiff']}")
