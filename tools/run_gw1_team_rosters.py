"""One-off driver: fold the 10 real Team Roster exports (GW1) into the running
state as the starting-XI ground truth for GW1, for all 10 managers."""
import json
import os
import live_pipeline as lp
from build_live_state import run_weekly_update, FANTRAX_DIR, STATE_PATH

ROSTER_DIR = os.path.join(FANTRAX_DIR, 'uploads_gw1_rosters')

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
    # e.g. "3c359eb7-FantraxTeamRosterKappaBetaPhibuildingcontrect.csv"
    stem = fname.rsplit('.', 1)[0]
    slug = stem.split('KappaBetaPhi', 1)[1]
    mgr = SLUG_TO_MGR.get(slug)
    if not mgr:
        raise SystemExit(f"no manager mapping for slug {slug!r} (file {fname})")
    team_roster_paths[mgr] = os.path.join(ROSTER_DIR, fname)

assert set(team_roster_paths.keys()) == set(lp.MGR_ORDER), \
    f"missing managers: {set(lp.MGR_ORDER) - set(team_roster_paths.keys())}"

state, computed = run_weekly_update(
    'GW1',
    of_csv_path=os.path.join(FANTRAX_DIR, 'real_of_gw1.csv'),
    gk_csv_path=os.path.join(FANTRAX_DIR, 'real_gk_gw1.csv'),
    claims_csv_path=os.path.join(FANTRAX_DIR, 'real_claims_gw1.csv'),
    standings_csv_path=os.path.join(FANTRAX_DIR, 'real_standings_gw1.csv'),
    team_roster_paths=team_roster_paths,
)

print('weeks_loaded:', state['meta']['weeks_loaded'])
print('claim_pairs:', len(state['claim_pairs']))
print('team_rosters GW1 manager count:', len(state['team_rosters']['GW1']))
print('starting_xi GW1 manager count:', len(state['starting_xi']['GW1']))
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
