"""kbp.ingest.state_io -- split out of live_pipeline.py (2026-11-05 layering refactor)."""

import csv
import json
import os
import shutil
import tempfile

from kbp.ingest.csv_parsers import _parse_pos_eligible, _to_float, canon_mgr
from kbp.ingest.schema import validate_state
from kbp.paths import RAW_SEASON, REFERENCE


def ingest_gameweek_matchups(state, matchup_rows):
    """matchup_rows: flat list from parse_gameweek_matchups(). Groups into
    state['matchups'][gwLabel] = [rows for that gw] — same "immutable
    snapshot per gameweek, re-uploading a label replaces don't duplicates"
    pattern as state['starting_xi'] / state['team_rosters']; the source file
    is always a season-to-date export, so each run just overwrites every gw
    label it contains rather than appending."""
    state.setdefault("matchups", {})
    by_gw = {}
    for row in matchup_rows:
        by_gw.setdefault(row["gw"], []).append(row)
    for gw, rows in by_gw.items():
        state["matchups"][gw] = rows
    return state


def ingest_team_rosters(state, gw_label, roster_by_manager):
    """roster_by_manager: {manager: parsed-dict-from-parse_team_roster_file}.
    Populates state['team_rosters'][gw_label][mgr] = full roster pid list and
    state['starting_xi'][gw_label][mgr] = Act-status pid list, straight from
    Fantrax's own ids — bypassing match_starters_to_pids entirely and
    avoiding any staleness in the draft-day ownership snapshot, since this
    file IS that manager's actual roster as of that gameweek."""
    state.setdefault("team_rosters", {})
    state["team_rosters"].setdefault(gw_label, {})
    state["starting_xi"].setdefault(gw_label, {})
    state["starting_xi_unmatched"].setdefault(gw_label, {})
    for mgr, roster in roster_by_manager.items():
        roster_pids = list(roster.keys())
        starter_pids = [pid for pid, p in roster.items() if p.get("status") == "Act"]
        state["team_rosters"][gw_label][mgr] = roster_pids
        state["starting_xi"][gw_label][mgr] = starter_pids
        state["starting_xi_unmatched"][gw_label][mgr] = []
    return state


def ingest_team_rosters_from_api(state, gw_label, api_rosters):
    """Same contract/output as ingest_team_rosters() (team_rosters[gw][mgr] =
    full pid list, starting_xi[gw][mgr] = starter pid list) but sourced from
    fantrax_api.parse_api_team_rosters()'s output ({manager: [{playerId, pos,
    status}]}, status ACTIVE/RESERVE) instead of a parsed FantraxTeamRoster
    CSV export (status Act/Res). Added 2026-09-06 once the fxea API's
    getTeamRosters endpoint was validated as a live, more-reliable stand-in
    for the 10 individual per-manager Team Roster CSV exports — Fantrax's own
    lineup-lock record, not a recollection typed in chat. Prefer this over
    ingest_team_rosters() whenever the API/browser-bridge channel is
    available that week; fall back to the CSV path only if the user's
    desktop isn't linked."""
    state.setdefault("team_rosters", {})
    state["team_rosters"].setdefault(gw_label, {})
    state["starting_xi"].setdefault(gw_label, {})
    state["starting_xi_unmatched"].setdefault(gw_label, {})
    for mgr, items in api_rosters.items():
        roster_pids = [it["playerId"] for it in items]
        starter_pids = [it["playerId"] for it in items if it.get("status") == "ACTIVE"]
        state["team_rosters"][gw_label][mgr] = roster_pids
        state["starting_xi"][gw_label][mgr] = starter_pids
        state["starting_xi_unmatched"][gw_label][mgr] = []
    return state


# ---------------------------------------------------------------------------
# players_index — the static, draft-day player universe (mirrors DATA.players
# in tab_manager.html / tab_season.html: {pid: {id,name,team,pos,owned,owner,
# bid,fairValue,verdict}}), built fresh each run from the static draft-day CSVs
# already in this project (not part of the weekly upload — these don't change
# once the auction is over, aside from free agency additions).
# ---------------------------------------------------------------------------


def build_players_index(
    rosters_csv_path=RAW_SEASON / "current_rosters_v2.csv",
    fair_value_csv_path=REFERENCE / "fair_value_v3_full.csv",
    free_agents_csv_path=RAW_SEASON / "free_agent_pool_2627.csv",
    extra_universe_csv_path=RAW_SEASON / "players_2627_live.csv",
):
    fv_by_pid = {}
    with open(fair_value_csv_path) as f:
        for r in csv.DictReader(f):
            fv_by_pid[r["PlayerID"]] = {
                "fairValue": _to_float(r.get("fair_value"), None),
                "verdict": r.get("verdict"),
            }

    players = {}
    with open(rosters_csv_path) as f:
        for r in csv.DictReader(f):
            pid = r.get("PlayerID") or (r.get("ID") or "").strip("*")
            if not pid:
                continue
            fv = fv_by_pid.get(pid, {})
            players[pid] = {
                "id": pid,
                "name": r.get("Player"),
                "team": r.get("Team"),
                "pos": r.get("PrimaryPos_now") or r.get("Pos") or r.get("Position"),
                "posEligible": _parse_pos_eligible(r.get("Position")),
                "owned": True,
                "owner": canon_mgr(r.get("CurrentTeam")),
                "bid": _to_float(r.get("Bid"), None),
                "fairValue": fv.get("fairValue"),
                "verdict": fv.get("verdict"),
                "acquisition": "auction",
                "acquiredGw": None,
            }

    with open(free_agents_csv_path) as f:
        for r in csv.DictReader(f):
            pid = r.get("PlayerID") or (r.get("ID") or "").strip("*")
            if not pid or pid in players:
                continue
            players[pid] = {
                "id": pid,
                "name": r.get("Player"),
                "team": r.get("Team"),
                "pos": r.get("PrimaryPos") or r.get("Position"),
                "posEligible": _parse_pos_eligible(r.get("Position")),
                "owned": False,
                "owner": None,
                "bid": 0,
                "fairValue": None,
                "verdict": None,
                "acquisition": None,
                "acquiredGw": None,
            }

    # Third fallback layer, added 2026-08-28 per a real bug the user caught:
    # `free_agent_pool_2627.csv` is a one-time preseason snapshot (759 rows)
    # and, despite its size, is NOT a superset of every player Fantrax can
    # later show as a free agent -- e.g. Nicolas Jackson (pid 06cm1) was
    # completely absent from it and from `current_rosters_v2.csv`/
    # `fair_value_v3_full.csv`, so a real $87 waiver claim on him resolved
    # to `addPid: None` in `pair_claims()`. A None pid is silently invisible
    # to anything keyed by pid -- most importantly `build_asset_timeline()`
    # (Player Movement's full log, reactive-pickup watch, regret list all
    # skip it outright), but also addFairValue/addFPts on the claim_pairs
    # row itself. Checked: this wasn't a one-off -- 10 of 48 claim_pairs this
    # season have a None addPid for the same reason. `players_2627_live.csv`
    # (this project's broader live/current player list, ~666 rows, refreshed
    # from Fantrax more recently than the draft-day snapshot files) resolved
    # 9 of the missing players; a 10th (a nested "Nobel Mendy"-style name
    # variant) resolved once diacritic-insensitive matching (already how
    # every name lookup in this module works) was applied. Folded in as a
    # third, lowest-priority layer -- only fills a pid genuinely missing
    # from both files above, never overrides real roster/fair-value data.
    if os.path.exists(extra_universe_csv_path):
        with open(extra_universe_csv_path) as f:
            for r in csv.DictReader(f):
                pid = r.get("PlayerID") or (r.get("ID") or "").strip("*")
                if not pid or pid in players:
                    continue
                players[pid] = {
                    "id": pid,
                    "name": r.get("Player"),
                    "team": r.get("Team"),
                    "pos": r.get("PrimaryPos") or r.get("Position"),
                    "posEligible": _parse_pos_eligible(r.get("Position")),
                    "owned": False,
                    "owner": None,
                    "bid": 0,
                    "fairValue": None,
                    "verdict": None,
                    "acquisition": None,
                    "acquiredGw": None,
                }
    return players


# ---------------------------------------------------------------------------
# Season-state persistence
# ---------------------------------------------------------------------------


def build_empty_state():
    return {
        "meta": {"season": "2026-27", "last_updated": None, "elapsed_gw": 0, "weeks_loaded": []},
        "player_weeks": [],  # [{label, stats: {pid: {...}}}]
        "standings_weeks": [],  # [{label, standings, pointsGk, pointsOf, statsGk, statsOf}]
        "claim_pairs": [],
        "unmatched_claims": [],
        "failed_bids": [],
        "trade_events": [],
        "failed_trade_events": [],
        "starting_xi": {},  # {gwLabel: {manager: [pid, ...]}}
        "starting_xi_unmatched": {},  # {gwLabel: {manager: [nameNotFound, ...]}}
        "team_rosters": {},  # {gwLabel: {manager: [pid, ...]}} full roster (Act+Res) from Team Roster exports
        "bench_watch": {},  # {manager: {pid: {name, pos, weeksFlagged, gws}}} — multi-week bench-outscored-starter tracker
    }


def load_state(json_path=None, json_text=None):
    """Load the season state and check its shape. Corrupt or misshapen data raises StateError."""
    if json_text is not None:
        state = json.loads(json_text)
    elif json_path:
        with open(json_path) as f:
            state = json.load(f)
    else:
        return build_empty_state()
    return validate_state(state)


def save_state(state, json_path):
    """Atomic, validated write. The new file is written beside the old one, flushed,
    re-read and checked, and only then swapped in with os.replace, so a crash or a bad
    state can never leave a half-written file in place. The previous good copy is kept
    as <name>.prev."""
    validate_state(state)
    json_path = os.fspath(json_path)
    d = os.path.dirname(json_path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f, indent=2, default=str)
            f.flush()
            os.fsync(f.fileno())
        with open(tmp) as f:
            validate_state(json.load(f))  # confirm what hit the disk parses and validates
        if os.path.exists(json_path):
            shutil.copy2(json_path, json_path + ".prev")
        os.replace(tmp, json_path)  # atomic on the same filesystem
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return json_path
