#!/usr/bin/env python3
"""One-off ingestion script for the 2026-10-13 API pull.
Follows house-rules.md discipline: use fantrax_api.parse_* -> build_live_state.run_weekly_update,
never hand-roll the windowing/reconciliation logic.
"""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fantrax_api as fa
import build_live_state as bls
import live_pipeline as lp

STATE_PATH = '/home/claude/fantrax/live-season-state.json'

# Sanity: confirm GW6 is truly final via the real W-D-L record field (not totalPointsFor),
# per the house-rules "reliable final-vs-live signal" lesson (2026-09-15).
standings_raw = json.load(open('/home/claude/fantrax/api_fixtures/getStandings_2026-10-13.json'))
parsed_standings = fa.parse_api_standings(standings_raw)
print("Emperors United real record (post-GW6):", parsed_standings['Emperors United']['record'], "rank", parsed_standings['Emperors United']['rank'])

# Load existing state, confirm pre-update shape
state_before = lp.load_state(json_path=STATE_PATH)
print("BEFORE: elapsed_gw =", state_before['meta']['elapsed_gw'], "weeks_loaded =", state_before['meta']['weeks_loaded'])
print("BEFORE: matchups keys =", list(state_before['matchups'].keys()))
print("BEFORE: team_rosters keys =", list(state_before['team_rosters'].keys()))
print("BEFORE: claim_pairs =", len(state_before['claim_pairs']))

players = lp.load_players_index_reconciled(state_before)

# Step 1: GW6 matchups (final result) -- rosters for GW6 already on file, don't touch.
matchups_gw6_raw = json.load(open('/home/claude/fantrax/api_fixtures/matchups_gw6.json'))
api_matchup_rows = fa.parse_api_matchups(matchups_gw6_raw, 'GW6')
print("\nGW6 matchup rows parsed:", len(api_matchup_rows))
eu_row = next(r for r in api_matchup_rows if 'Emperors United' in (r['away'], r['home']))
print("EU GW6 row:", eu_row)

state, computed = bls.run_weekly_update('GW6', api_matchup_rows=api_matchup_rows, state_path=STATE_PATH, players=players)
print("\nAFTER GW6 matchup ingest: elapsed_gw =", state['meta']['elapsed_gw'], "weeks_loaded =", state['meta']['weeks_loaded'])
print("matchups keys now:", list(state['matchups'].keys()))

# Step 2: GW7 roster lock (separate gw label, does NOT touch GW6's roster/starting_xi)
rosters_gw7_raw = json.load(open('/home/claude/fantrax/api_fixtures/rosters_gw7.json'))
api_rosters_gw7 = fa.parse_api_team_rosters(rosters_gw7_raw)
print("\nGW7 rosters parsed for", len(api_rosters_gw7), "managers")

state, computed = bls.run_weekly_update('GW7', api_rosters=api_rosters_gw7, state_path=STATE_PATH, players=players)
print("\nAFTER GW7 roster ingest: elapsed_gw =", state['meta']['elapsed_gw'], "weeks_loaded =", state['meta']['weeks_loaded'])
print("team_rosters keys now:", list(state['team_rosters'].keys()))
print("starting_xi keys now:", list(state['starting_xi'].keys()))
print("claim_pairs still:", len(state['claim_pairs']))

# Diff check vs pre-update GW6 roster (should be UNCHANGED, not overwritten with GW7 data)
same_gw6_roster = state['team_rosters']['GW6'] == state_before['team_rosters']['GW6']
print("\nGW6 roster unchanged after GW7 ingest:", same_gw6_roster)
if not same_gw6_roster:
    print("!!! GW6 roster was mutated -- STOP, this is the exact 2026-09-30 near-miss bug pattern.")
