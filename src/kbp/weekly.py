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
from pathlib import Path

from kbp import league as league_config
from kbp.analytics import fair_value as fair_value
from kbp.analytics import movement as movement
from kbp.analytics import waivers as waivers
from kbp.domain import players as dplayers
from kbp.domain import rules as rules
from kbp.domain import standings as standings
from kbp.ingest import csv_parsers as csvp
from kbp.ingest import loaders
from kbp.ingest import state_io as state_io
from kbp.paths import RAW_SEASON, STATE_PATH


def run_weekly_update(
    gw_label,
    of_csv_path=None,
    gk_csv_path=None,
    claims_csv_path=None,
    standings_csv_path=None,
    trades_csv_path=None,
    starting_xi=None,  # {manager: [player name, ...]} — fallback only
    team_roster_paths=None,  # {manager: path-to-FantraxTeamRoster<mgr>.csv} — CSV fallback for rosters/starting-XI
    matchups_csv_path=None,  # path to the PLAIN Standings export (FantraxStandingsKappaBetaPhi<gw>.csv) carrying real Away/Home matchup blocks — added 2026-09-03, see live_pipeline.parse_gameweek_matchups
    api_matchup_rows=None,  # list from fantrax_api.parse_api_matchups(obj, gw_label) — PREFERRED source for real matchups/rank, added 2026-09-06 once the fxea API was validated (see fantrax_api.py). Supersedes matchups_csv_path when the API/browser-bridge channel is available that week.
    api_rosters=None,  # dict from fantrax_api.parse_api_team_rosters(obj) — PREFERRED source for team_rosters/starting_xi, added 2026-09-06. Supersedes team_roster_paths when available; Fantrax's own lineup lock, not a recollection.
    state_path=STATE_PATH,
    players=None,
    lg=None,
):
    """Runs one gameweek's update against the running state and returns the
    updated state dict plus a `computed` dict of everything the two dynamic
    pages need to render (so build_swot_behavior.py / build_fairvalue_efficiency.py
    don't have to re-derive it)."""
    lg = lg or league_config.LEAGUE
    if players is None:
        players = state_io.build_players_index()

    state = state_io.load_state(json_path=state_path) if os.path.exists(state_path) else state_io.build_empty_state()

    _ingest_player_stats(state, gw_label, of_csv_path, gk_csv_path)
    latest_week = state["player_weeks"][-1] if state["player_weeks"] else None
    prior_week = state["player_weeks"][-2] if len(state["player_weeks"]) > 1 else None
    season_fpts_fn = dplayers.make_season_fpts_fn(latest_week)

    # The claims/trades logs carry no ids, so names are matched against everyone the live stats know, not just
    # the draft-day index (waiver finds and new signings were never in it).
    known = dplayers.with_live_players(players, state["player_weeks"])
    _ingest_claims(state, claims_csv_path, known, season_fpts_fn)
    _ingest_trades(state, trades_csv_path, known, season_fpts_fn)
    _ingest_standings(state, gw_label, standings_csv_path)
    _ingest_matchups(state, api_matchup_rows, matchups_csv_path)
    starting_xi_matched = _ingest_lineups(state, gw_label, api_rosters, team_roster_paths, starting_xi, players)
    _mark_week_loaded(state, gw_label, had_data=bool(of_csv_path or gk_csv_path or standings_csv_path))

    state_io.save_state(state, state_path)

    # Patch the draft-day ownership snapshot with this season's waivers/trades now that this run's claims
    # and trades are folded in; must run before any roster-dependent computation below.
    players = dplayers.current_index(players, state)

    computed = _derive(state, players, latest_week, lg)
    computed["startingXiReports"] = _starting_xi_reports(
        state, gw_label, players, starting_xi_matched, latest_week, prior_week
    )

    # Multi-week bench-watch tracker: one week of a bench player outscoring a starter is never a fair
    # critique (every player locks before their OWN kickoff); repeated occurrences across gameweeks are.
    # Auto-subs are a league rule, not a manager decision, and are handled separately.
    if computed["startingXiReports"]:
        rules.update_bench_watch(state, gw_label, computed["startingXiReports"])
        state_io.save_state(state, state_path)  # persist the updated bench_watch counters

    return state, computed


def _ingest_matchups(state, api_matchup_rows, matchups_csv_path):
    """Season-to-date export (every "Gameweek N" block found is parsed, not just the label's), so each run just
    overwrites whatever gameweeks it contains: replace, don't duplicate. The API pull wins over the CSV."""
    if api_matchup_rows:
        state_io.ingest_gameweek_matchups(state, api_matchup_rows)
    elif matchups_csv_path:
        state_io.ingest_gameweek_matchups(state, csvp.parse_gameweek_matchups(Path(matchups_csv_path).read_text()))


def _mark_week_loaded(state, gw_label, had_data):
    """weeks_loaded tracks actual DATA weeks (player stats and/or a standings snapshot landed under this label),
    not every run: a claims/trades-only refresh must not register a week with no data behind it."""
    state["meta"]["elapsed_gw"] = len(state["standings_weeks"])
    if had_data and gw_label not in state["meta"]["weeks_loaded"]:
        state["meta"]["weeks_loaded"].append(gw_label)


def _ingest_player_stats(state, gw_label, of_csv_path, gk_csv_path):
    """Cumulative season totals for this GW; re-running the same label overwrites rather than duplicates."""
    if not (of_csv_path or gk_csv_path):
        return
    of_text = Path(of_csv_path).read_text() if of_csv_path else None
    gk_text = Path(gk_csv_path).read_text() if gk_csv_path else None
    week = csvp.load_week(of_text, gk_text, gw_label)
    state["player_weeks"] = [w for w in state["player_weeks"] if w["label"] != gw_label]
    state["player_weeks"].append(week)


def _ingest_claims(state, claims_csv_path, players, season_fpts_fn):
    if not claims_csv_path:
        return
    cf = csvp.parse_claims_file(Path(claims_csv_path).read_text())
    if not cf["ok"]:
        print(f"WARNING: claims file did not parse: {cf.get('error')}")
        return
    pc = movement.pair_claims(cf["rows"], players, season_fpts_fn)

    def key(p):
        return (p["manager"], p["addPlayer"], p["dropPlayer"], p["gw"])

    # A stored pair that never resolved to an id is replaced by the freshly matched one, so players the index
    # learned about later are repaired rather than stuck as names.
    fresh = {key(p): p for p in pc["pairs"]}
    kept = [fresh.get(key(p), p) if _unresolved(p) else p for p in state["claim_pairs"]]
    seen = {key(p) for p in kept}
    state["claim_pairs"] = kept + [p for p in pc["pairs"] if key(p) not in seen]
    state["unmatched_claims"] = pc["unmatched"]
    state["failed_bids"] = pc["failedBids"]


def _unresolved(pair):
    return not pair.get("addPid") or bool(pair.get("dropPlayer") and not pair.get("dropPid"))


def _unpriced(event):
    return any(a["type"] == "player" and a.get("fpts") is None for a in event["assets"])


def _ingest_trades(state, trades_csv_path, players, season_fpts_fn):
    if not trades_csv_path:
        return
    tf = csvp.parse_trades_file(Path(trades_csv_path).read_text())
    if not tf["ok"]:
        print(f"WARNING: trades file did not parse: {tf.get('error')}")
        return
    gt = rules.group_trades(tf["rows"], players, season_fpts_fn)

    def key(e):
        return (e["dt"], tuple(e["teams"]))

    fresh = {key(e): e for e in gt["events"]}
    kept = [fresh.get(key(e), e) if _unpriced(e) else e for e in state["trade_events"]]
    seen = {key(e) for e in kept}
    state["trade_events"] = kept + [e for e in gt["events"] if key(e) not in seen]
    state["failed_trade_events"] = gt["failedEvents"]


def _ingest_standings(state, gw_label, standings_csv_path):
    if not standings_csv_path:
        return
    sf = csvp.parse_standings_file(Path(standings_csv_path).read_text())
    if not sf["ok"]:
        print(f"WARNING: standings file did not parse: {sf.get('error')}")
        return
    snap = {"label": gw_label, **{k: sf[k] for k in ["standings", "pointsGk", "pointsOf", "statsGk", "statsOf"]}}
    state["standings_weeks"] = [w for w in state["standings_weeks"] if w["label"] != gw_label]
    state["standings_weeks"].append(snap)


def _ingest_lineups(state, gw_label, api_rosters, team_roster_paths, starting_xi, players):
    """Who started, per manager, as {manager: {playerId}}. Source order: the fxea API's getTeamRosters
    (Fantrax's own ACTIVE/RESERVE lock), then per-manager Team Roster CSVs (Status=Act/Res), then names
    typed in chat matched against the players index."""
    matched = {}
    if api_rosters:
        state_io.ingest_team_rosters_from_api(state, gw_label, api_rosters)
        for mgr, items in api_rosters.items():
            matched[mgr] = {it["playerId"] for it in items if it.get("status") == "ACTIVE"}
    elif team_roster_paths:
        by_manager = {
            mgr: csvp.parse_team_roster_file(Path(path).read_text()) for mgr, path in team_roster_paths.items()
        }
        state_io.ingest_team_rosters(state, gw_label, by_manager)
        for mgr, roster in by_manager.items():
            matched[mgr] = {pid for pid, p in roster.items() if p.get("status") == "Act"}

    if starting_xi:
        state["starting_xi"].setdefault(gw_label, {})
        state["starting_xi_unmatched"].setdefault(gw_label, {})
        for mgr, names in starting_xi.items():
            found, unmatched = rules.match_starters_to_pids(names, players)
            state["starting_xi"][gw_label][mgr] = list(found.keys())
            state["starting_xi_unmatched"][gw_label][mgr] = unmatched
            matched[mgr] = set(found.keys())
            if unmatched:
                print(f"WARNING: {mgr} starting XI — couldn't match: {unmatched}")
    return matched


def _derive(state, players, latest_week, lg):
    """Everything derived from the folded-in state that the page builders read."""
    computed = {}
    if state["standings_weeks"]:
        computed["weeklyDeltas"] = standings.weekly_deltas(state["standings_weeks"])
    # Real head-to-head schedule luck (supersedes the old all-play-all approximation).
    if state.get("matchups"):
        computed["scheduleLuck"] = standings.real_schedule_luck(
            state["matchups"], state["standings_weeks"], lg.managers
        )
    computed["wavierPace"] = waivers.waiver_pace_table(
        state["claim_pairs"], state["trade_events"], state["standings_weeks"], loaders.load_mgr_txn(), lg
    )
    computed["costPointsList"] = fair_value.cost_points_list(players, latest_week, player_weeks=state["player_weeks"])
    computed["waiverValueFinder"] = (
        waivers.waiver_value_finder(loaders.load_free_agents(), latest_week, lg, players_index=players)
        if latest_week
        else []
    )
    return computed


def _starting_xi_reports(state, gw_label, players, starting_xi_matched, latest_week, prior_week):
    reports = {}
    team_rosters_this_gw = state.get("team_rosters", {}).get(gw_label, {})
    for mgr, starter_pids in starting_xi_matched.items():
        # The Team Roster export is a ground-truth snapshot of that week's roster; fall back to the
        # ownership-patched index only when none was sent for this manager/GW.
        roster_pids = team_rosters_this_gw.get(mgr) or [pid for pid, p in players.items() if p.get("owner") == mgr]
        reports[mgr] = rules.starting_xi_report(
            mgr,
            roster_pids,
            starter_pids,
            latest_week["stats"] if latest_week else {},
            players,
            prior_week_stats=prior_week["stats"] if prior_week else None,
        )
    return reports


if __name__ == "__main__":
    # Example / GW1 run — matches the real files already on disk from the
    # Tuesday 2026-08-25 upload, used as the stand-in for "the user just sent
    # this week's files in chat."
    state, computed = run_weekly_update(
        "GW1",
        of_csv_path=RAW_SEASON / "gw01" / "outfield.csv",
        gk_csv_path=RAW_SEASON / "gw01" / "goalkeepers.csv",
        claims_csv_path=RAW_SEASON / "gw01" / "claims.csv",
        standings_csv_path=RAW_SEASON / "gw01" / "standings.csv",
    )
    print(
        json.dumps(
            {
                "weeks_loaded": state["meta"]["weeks_loaded"],
                "claim_pairs": len(state["claim_pairs"]),
                "standings_weeks": len(state["standings_weeks"]),
                "waiverValueFinder_top3": computed["waiverValueFinder"][:3],
            },
            indent=2,
            default=str,
        )
    )
