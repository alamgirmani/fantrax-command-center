import json
import build_live_state as bls
import fantrax_api as fx
import live_pipeline as lp

players = lp.build_players_index()

# GW7 — real matchup results (matchups-only partial; does not advance
# elapsed_gw/weeks_loaded, matching the established pattern for a
# matchups-only API pull with no accompanying GK/OF/Standings CSV).
gw7_obj = json.load(open('api_fixtures/matchups_gw7.json'))
gw7_rows = fx.parse_api_matchups(gw7_obj, 'GW7')
print('GW7 matchup rows:', gw7_rows)
state, computed = bls.run_weekly_update('GW7', api_matchup_rows=gw7_rows, players=players)
print('after GW7 matchups: elapsed_gw=', state['meta']['elapsed_gw'], 'weeks_loaded=', state['meta']['weeks_loaded'])
print('matchups keys:', list(state['matchups'].keys()))

# GW8 — roster-only partial (the upcoming lineup lock; GW8 fixtures haven't
# kicked off yet, confirmed score=0/gamesPlayed=0 league-wide, so no matchup
# data is ingested for GW8 this round, same discipline as the GW5
# roster-only pull on 2026-09-15).
gw8_obj = json.load(open('api_fixtures/rosters_gw8.json'))
gw8_rosters = fx.parse_api_team_rosters(gw8_obj)
state, computed = bls.run_weekly_update('GW8', api_rosters=gw8_rosters, players=players)
print('after GW8 rosters: elapsed_gw=', state['meta']['elapsed_gw'], 'weeks_loaded=', state['meta']['weeks_loaded'])
print('team_rosters keys:', list(state['team_rosters'].keys()))
print('starting_xi keys:', list(state['starting_xi'].keys()))

final = lp.load_state()
print('FINAL meta:', final['meta'])
print('FINAL claim_pairs:', len(final['claim_pairs']))
