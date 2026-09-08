"""
build_live_state.py — the weekly driver. Run this whenever the user sends new
GW files in chat (Tuesdays/Thursdays post-waiver, or ad hoc for trades/FA moves).

What it does:
1. Loads the running season-state JSON (previous gameweeks already folded in).
2. Ingests whichever new files/data were provided this run.

   As of 2026-09-06, the fxea API (Fantrax's private, account-gated API — see
   fantrax_api.py for the credential/network story) is the PRIMARY source for
   three of the five weekly inputs, with CSVs as backup only when the user's
   desktop isn't linked that week:
     - Real matchups + real rank: pass `api_matchup_rows` (from
       fantrax_api.parse_api_matchups()) instead of `matchups_csv_path`.
     - Team rosters + starting XI: pass `api_rosters` (from
       fantrax_api.parse_api_team_rosters()) instead of `team_roster_paths`.
       This also retires the old "type up who started" chat workflow — the
       API's ACTIVE/RESERVE status is Fantrax's own lineup lock, not a
       recollection.
     - The API's getStandings gives the real rank/record too, but NOT the
       per-manager FP/G, GP, or the G/OF/PBL split the detailed Standings CSV
       carries — `standings_csv_path` (the detailed, multi-section export) is
       STILL REQUIRED every week for that breakdown; nothing replaces it yet.

   Still CSV-only, no API equivalent exists:
     - `of_csv_path` / `gk_csv_path` — per-player Outfielder/Goalkeeper FPts
       stats. This is the one true hard dependency: player_weeks (and
       everything downstream of it — Fair Value, Player Intelligence, Player
       Movement, drop-pattern/reactive-pickup analysis, waiver value finder)
       cannot be computed without it. The API has no per-player scoring
       endpoint.
     - `claims_csv_path` / `trades_csv_path` — waiver and trade activity logs.
     - `standings_csv_path` — see above (rank now comes from the API, but the
       FP/G + category-split breakdown still doesn't).

   IMPORTANT (2026-09-06): do not add a standings_weeks[gw] entry, and do not
   let meta.elapsed_gw / weeks_loaded advance past a gameweek, until
   standings_csv_path (and ideally of_csv_path/gk_csv_path) actually land —
   state['meta']['elapsed_gw'] = len(standings_weeks) gates a lot of "through
   GW N" display text downstream, and a mismatch between that label and
   matchups/rosters data that's already a week ahead (from the API landing
   before the CSVs do) would itself be a stale-content bug. It's fine and
   safe to ingest api_matchup_rows/api_rosters for a gameweek in an earlier,
   separate run before the CSVs arrive (they're self-contained, gated only by
   their own gw_label key) — just don't expect elapsed_gw/rank displays
   system-wide to reflect that gameweek until the standings snapshot lands
   too, and rebuild pages only after that snapshot is in.

   If the user says a departed-from-the-Premier-League player is relevant
   this week, also add their name to live_pipeline.DEPARTED_PLAYERS before
   rebuilding — Fantrax doesn't purge them from its exports, so without that
   list they'll keep pricing/recommending as if still live.
3. Recomputes everything derived (claim pairs, standings deltas, waiver pace,
   starting-XI accuracy for all 10 managers) and appends this gameweek's
   snapshot to the state.
4. Writes the updated state back to live-season-state.json (Claude then pushes
   this to the Project so it survives across sessions).

This script is meant to be edited/invoked per-run (the exact set of files
changes every week) — treat the __main__ block below as a template to
copy/adjust each time, not a fixed CLI.
"""
import json
import os
import live_pipeline as lp

FANTRAX_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_PATH = os.path.join(FANTRAX_DIR, 'live-season-state.json')


def run_weekly_update(gw_label, of_csv_path=None, gk_csv_path=None, claims_csv_path=None,
                       standings_csv_path=None, trades_csv_path=None,
                       starting_xi=None,  # {manager: [player name, ...]} — fallback only
                       team_roster_paths=None,  # {manager: path-to-FantraxTeamRoster<mgr>.csv} — CSV fallback for rosters/starting-XI
                       matchups_csv_path=None,  # path to the PLAIN Standings export (FantraxStandingsKappaBetaPhi<gw>.csv) carrying real Away/Home matchup blocks — added 2026-09-03, see live_pipeline.parse_gameweek_matchups
                       api_matchup_rows=None,  # list from fantrax_api.parse_api_matchups(obj, gw_label) — PREFERRED source for real matchups/rank, added 2026-09-06 once the fxea API was validated (see fantrax_api.py). Supersedes matchups_csv_path when the API/browser-bridge channel is available that week.
                       api_rosters=None,  # dict from fantrax_api.parse_api_team_rosters(obj) — PREFERRED source for team_rosters/starting_xi, added 2026-09-06. Supersedes team_roster_paths when available; Fantrax's own lineup lock, not a recollection.
                       state_path=STATE_PATH, players=None):
    """Runs one gameweek's update against the running state and returns the
    updated state dict plus a `computed` dict of everything the two dynamic
    pages need to render (so build_swot_behavior.py / build_fairvalue_efficiency.py
    don't have to re-derive it)."""
    if players is None:
        players = lp.build_players_index()

    state = lp.load_state(json_path=state_path) if os.path.exists(state_path) else lp.build_empty_state()

    # ---- player stats (cumulative season totals) ----
    if of_csv_path or gk_csv_path:
        of_text = open(of_csv_path).read() if of_csv_path else None
        gk_text = open(gk_csv_path).read() if gk_csv_path else None
        week = lp.load_week(of_text, gk_text, gw_label)
        # replace-if-exists (re-running the same GW label overwrites, doesn't duplicate)
        state['player_weeks'] = [w for w in state['player_weeks'] if w['label'] != gw_label]
        state['player_weeks'].append(week)

    latest_week = state['player_weeks'][-1] if state['player_weeks'] else None
    prior_week = state['player_weeks'][-2] if len(state['player_weeks']) > 1 else None
    season_fpts_fn = lp.make_season_fpts_fn(latest_week)

    # ---- claims & drops ----
    if claims_csv_path:
        cf = lp.parse_claims_file(open(claims_csv_path).read())
        if cf['ok']:
            pc = lp.pair_claims(cf['rows'], players, season_fpts_fn)
            # de-dupe against previously stored pairs by (manager, addPlayer, dropPlayer, gw)
            existing_keys = {(p['manager'], p['addPlayer'], p['dropPlayer'], p['gw']) for p in state['claim_pairs']}
            new_pairs = [p for p in pc['pairs'] if (p['manager'], p['addPlayer'], p['dropPlayer'], p['gw']) not in existing_keys]
            state['claim_pairs'].extend(new_pairs)
            state['unmatched_claims'] = pc['unmatched']
            state['failed_bids'] = pc['failedBids']
        else:
            print(f"WARNING: claims file did not parse: {cf.get('error')}")

    # ---- trades ----
    if trades_csv_path:
        tf = lp.parse_trades_file(open(trades_csv_path).read())
        if tf['ok']:
            gt = lp.group_trades(tf['rows'], players, season_fpts_fn)
            existing_keys = {(e['dt'], tuple(e['teams'])) for e in state['trade_events']}
            new_events = [e for e in gt['events'] if (e['dt'], tuple(e['teams'])) not in existing_keys]
            state['trade_events'].extend(new_events)
            state['failed_trade_events'] = gt['failedEvents']
        else:
            print(f"WARNING: trades file did not parse: {tf.get('error')}")

    # ---- standings ----
    if standings_csv_path:
        sf = lp.parse_standings_file(open(standings_csv_path).read())
        if sf['ok']:
            snap = {'label': gw_label, **{k: sf[k] for k in ['standings', 'pointsGk', 'pointsOf', 'statsGk', 'statsOf']}}
            state['standings_weeks'] = [w for w in state['standings_weeks'] if w['label'] != gw_label]
            state['standings_weeks'].append(snap)
        else:
            print(f"WARNING: standings file did not parse: {sf.get('error')}")

    # ---- real head-to-head matchups (added 2026-09-03) ----
    # Season-to-date export (every "Gameweek N" block found is parsed, not
    # just gw_label's), so each run just overwrites whatever gw labels it
    # contains — matches ingest_gameweek_matchups' "replace, don't duplicate"
    # contract.
    if api_matchup_rows:
        lp.ingest_gameweek_matchups(state, api_matchup_rows)
    elif matchups_csv_path:
        matchup_rows = lp.parse_gameweek_matchups(open(matchups_csv_path).read())
        lp.ingest_gameweek_matchups(state, matchup_rows)

    # ---- starting XI ----
    # Preferred source (2026-09-06): the fxea API's getTeamRosters, via
    # api_rosters — Fantrax's own ACTIVE/RESERVE lineup lock, fetched through
    # the browser-bridge channel, no CSV export or chat-typed list needed.
    # Falls back to the per-manager Team Roster CSV exports (Status=Act/Res)
    # when the API/browser-bridge isn't available that week.
    starting_xi_matched = {}
    if api_rosters:
        lp.ingest_team_rosters_from_api(state, gw_label, api_rosters)
        for mgr, items in api_rosters.items():
            starting_xi_matched[mgr] = {it['playerId'] for it in items if it.get('status') == 'ACTIVE'}
    elif team_roster_paths:
        roster_by_manager = {}
        for mgr, path in team_roster_paths.items():
            roster_by_manager[mgr] = lp.parse_team_roster_file(open(path).read())
        lp.ingest_team_rosters(state, gw_label, roster_by_manager)
        for mgr, roster in roster_by_manager.items():
            starting_xi_matched[mgr] = {pid for pid, p in roster.items() if p.get('status') == 'Act'}

    # Fallback: plain-text names typed in chat (matched against players_index).
    if starting_xi:
        state['starting_xi'].setdefault(gw_label, {})
        state['starting_xi_unmatched'].setdefault(gw_label, {})
        for mgr, names in starting_xi.items():
            matched, unmatched = lp.match_starters_to_pids(names, players)
            state['starting_xi'][gw_label][mgr] = list(matched.keys())
            state['starting_xi_unmatched'][gw_label][mgr] = unmatched
            starting_xi_matched[mgr] = set(matched.keys())
            if unmatched:
                print(f"WARNING: {mgr} starting XI — couldn't match: {unmatched}")

    state['meta']['elapsed_gw'] = len(state['standings_weeks'])
    # weeks_loaded tracks actual DATA weeks (player stats and/or a standings
    # snapshot landed under this label) -- not every run of this script. A
    # claims/trades-only refresh (new waiver activity with no new OF/GK/
    # Standings file attached, e.g. the 2026-08-28 mid-week waiver-log
    # update) must NOT register a fake week here, or elapsed-week-count
    # readers downstream (weeks_loaded is display-only right now, but
    # treat it as trustworthy) would show a week that has no actual player
    # or standings data behind it.
    if (of_csv_path or gk_csv_path or standings_csv_path) and gw_label not in state['meta']['weeks_loaded']:
        state['meta']['weeks_loaded'].append(gw_label)

    lp.save_state(state, state_path)

    # patch the draft-day ownership snapshot with everything that's happened on
    # waivers/trades this season, now that this run's new claims/trades are folded
    # into state (see apply_ownership_updates docstring) — must run before any
    # roster-dependent computation below (cost-points list, starting-XI rosters).
    lp.apply_ownership_updates(players, state['claim_pairs'], state.get('trade_events'))
    lp.refresh_positions_from_live_stats(players, state.get('player_weeks'))

    # ---- derived / computed (for the page builders) ----
    computed = {}
    if state['standings_weeks']:
        computed['weeklyDeltas'] = lp.weekly_deltas(state['standings_weeks'])
    # Real schedule luck (added 2026-09-03) supersedes the old implied_strength()
    # all-play-all approximation — see that function's docstring in live_pipeline.py.
    # No longer called; this is the real head-to-head read instead.
    if state.get('matchups'):
        computed['scheduleLuck'] = lp.real_schedule_luck(state['matchups'], state['standings_weeks'])

    mgr_txn = _load_mgr_txn()
    computed['wavierPace'] = lp.waiver_pace_table(state['claim_pairs'], state['trade_events'], state['standings_weeks'], mgr_txn)
    computed['costPointsList'] = lp.cost_points_list(players, latest_week, player_weeks=state['player_weeks'])
    computed['waiverValueFinder'] = lp.waiver_value_finder(_load_free_agents(), latest_week, players_index=players) if latest_week else []

    computed['startingXiReports'] = {}
    team_rosters_this_gw = state.get('team_rosters', {}).get(gw_label, {})
    for mgr, starter_pids in starting_xi_matched.items():
        # Prefer the real Team Roster export's own player list for this GW (it's a
        # ground-truth snapshot of what that manager actually had that week);
        # fall back to the current ownership-patched index only when no Team
        # Roster file was sent for this manager/GW (e.g. the chat-typed path).
        roster_pids = team_rosters_this_gw.get(mgr) or [pid for pid, p in players.items() if p.get('owner') == mgr]
        computed['startingXiReports'][mgr] = lp.starting_xi_report(
            mgr, roster_pids, starter_pids, latest_week['stats'] if latest_week else {},
            players, prior_week_stats=prior_week['stats'] if prior_week else None)

    # Multi-week bench-watch tracker: a single week of a bench player
    # outscoring a starter is never a fair critique (see starting_xi_report's
    # methodology note — every player locks before their OWN kickoff, so a
    # bench player's score is never knowable in time to act on it); a player
    # who keeps doing it repeatedly across gameweeks is a fairer, more
    # knowable signal. Auto-subs (a real, automatic league rule, not a
    # manager decision) are handled separately and excluded from this.
    if computed['startingXiReports']:
        lp.update_bench_watch(state, gw_label, computed['startingXiReports'])
        lp.save_state(state, state_path)  # persist the updated bench_watch counters

    return state, computed


def _load_mgr_txn(path=os.path.join(FANTRAX_DIR, 'manager_txn_summary.csv')):
    import csv
    out = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        first_key = reader.fieldnames[0]  # blank header holding the manager name
        for r in reader:
            out[r[first_key]] = {
                'waiverMoves': float(r['waiver_moves']) if r.get('waiver_moves') not in (None, '') else None,
                'trades': float(r['trades']) if r.get('trades') not in (None, '') else None,
            }
    return out


def _load_free_agents(path=os.path.join(FANTRAX_DIR, 'free_agent_pool_2627.csv')):
    import csv
    with open(path) as f:
        return list(csv.DictReader(f))


if __name__ == '__main__':
    # Example / GW1 run — matches the real files already on disk from the
    # Tuesday 2026-08-25 upload, used as the stand-in for "the user just sent
    # this week's files in chat."
    state, computed = run_weekly_update(
        'GW1',
        of_csv_path=os.path.join(FANTRAX_DIR, 'real_of_gw1.csv'),
        gk_csv_path=os.path.join(FANTRAX_DIR, 'real_gk_gw1.csv'),
        claims_csv_path=os.path.join(FANTRAX_DIR, 'real_claims_gw1.csv'),
        standings_csv_path=os.path.join(FANTRAX_DIR, 'real_standings_gw1.csv'),
    )
    print(json.dumps({
        'weeks_loaded': state['meta']['weeks_loaded'],
        'claim_pairs': len(state['claim_pairs']),
        'standings_weeks': len(state['standings_weeks']),
        'waiverValueFinder_top3': computed['waiverValueFinder'][:3],
    }, indent=2, default=str))
