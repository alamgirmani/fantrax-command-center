import json
import build_live_state as bls
import live_pipeline as lp

players = lp.build_players_index()

UP = '/root/.claude/uploads/2e87eb4a-3af5-5912-aa48-a9eb267973f8/'

before = json.load(open('live-season-state.json'))
print('BEFORE meta:', before['meta'], 'claim_pairs:', len(before['claim_pairs']), 'trade_events:', len(before.get('trade_events', [])))

state, computed = bls.run_weekly_update(
    'GW7',
    of_csv_path=UP + '26661216-Fantrax-Players-KappaBetaPhi-OF-gw7.csv',
    gk_csv_path=UP + '82c99084-Fantrax-Players-KappaBetaPhi-GK-gw7.csv',
    claims_csv_path=UP + '5686c17a-Fantrax-Transaction-History-ClaimsDrops-KappaBetaPhi-GW7.csv',
    standings_csv_path=UP + '9c479ee5-Fantrax-Standings-KappaBetaPhi-gw7-detailed.csv',
    trades_csv_path=UP + '763539db-Fantrax-Transaction-History-Trade-KappaBetaPhi.csv',
    players=players,
)

print('AFTER meta:', state['meta'])
print('claim_pairs:', len(state['claim_pairs']))
print('trade_events:', len(state.get('trade_events', [])))
print('unmatched_claims:', len(state.get('unmatched_claims', [])))
print('failed_bids:', len(state.get('failed_bids', [])))
print('failed_trade_events:', len(state.get('failed_trade_events', [])))

final = json.load(open('live-season-state.json'))
print('ON-DISK FINAL meta:', final['meta'])
print('ON-DISK claim_pairs:', len(final['claim_pairs']))
