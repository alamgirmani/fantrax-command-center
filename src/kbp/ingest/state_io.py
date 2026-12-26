"""The season state on disk (validated, atomic load and save), the empty state, the ingest steps that fold parsed
exports into it, and the draft-day player index."""

import csv
import json
import os
import shutil
import tempfile
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

from kbp import gameweek
from kbp.ingest import provenance
from kbp.ingest.csv_parsers import _parse_pos_eligible, canon_mgr, matchup_results, to_float
from kbp.ingest.migrations import migrate
from kbp.ingest.schema import SCHEMA_VERSION, StateError, validate_state
from kbp.league import League
from kbp.paths import FREE_AGENT_POOL, REFERENCE, SEASON, START_PLAYERS, START_ROSTERS
from kbp.records import (
    GwLabel,
    Manager,
    Matchup,
    Pid,
    Player,
    PlayerIndex,
    RosterItem,
    SeasonState,
)


def ingest_gameweek_matchups(state: SeasonState, matchup_rows: Iterable[Matchup]) -> SeasonState:
    """Group matchup rows by gameweek into state['matchups'][label]. The source is a season-to-date export,
    so each run overwrites every gameweek label it contains instead of appending (same immutable-snapshot
    rule as starting_xi and team_rosters)."""
    by_gw: dict[GwLabel, list[Matchup]] = {}
    for row in matchup_rows:
        by_gw.setdefault(row["gw"], []).append(row)
    state["matchups"].update(by_gw)
    return state


def _week_change(now: Mapping[Manager, Any], before: Mapping[Manager, Any] | None, mgr: Manager) -> float | None:
    """A manager's FPts change between two standings snapshots (None if they are not in the later one)."""
    if mgr not in now:
        return None
    return round(now[mgr]["fpts"] - (before[mgr]["fpts"] if before and mgr in before else 0.0), 2)


def _settle(label: GwLabel, mgr: Manager, score: float, change: float | None, tol: float) -> tuple[float, str | None]:
    """(the score to keep, a note if it changed): the standings' change wins when the two differ by more than tol."""
    if change is None or abs(score - change) <= tol:
        return score, None
    return change, f"{label} {mgr}: matchup {score} -> {change} (standings change)"


def _reconcile_week(
    state: SeasonState,
    label: GwLabel,
    now: Mapping[Manager, Any],
    before: Mapping[Manager, Any] | None,
    tol: float,
) -> list[str]:
    notes: list[str] = []
    for row in state["matchups"][label]:
        row["awayFPts"], away = _settle(
            label, row["away"], row["awayFPts"], _week_change(now, before, row["away"]), tol
        )
        row["homeFPts"], home = _settle(
            label, row["home"], row["homeFPts"], _week_change(now, before, row["home"]), tol
        )
        changed = [n for n in (away, home) if n]
        notes += changed
        if changed:
            provenance.note_adjusted(state, label, len(changed))
        row["awayResult"], row["homeResult"] = matchup_results(row["awayFPts"], row["homeFPts"])
    return notes


def reconcile_matchups_with_standings(state: SeasonState, tol: float = 0.01) -> list[str]:
    """Make each stored week's matchup scores equal the standings' own week-on-week FPts change.

    Fantrax's matchup page and its standings disagree after the fact (GW3 and GW4 differ by up to ~3 points per
    team), and the league table is what counts. So wherever two consecutive standings snapshots exist, the
    standings win: the score becomes the change in FPts and the result is recomputed from it. Weeks without a
    snapshot pair are left alone, and so are weeks whose scores are Fantrax's final record: a standings snapshot can be
    taken before that week's stat corrections land, which moves a point or two into the next week's change, while the
    final record has them where they belong (ADR 0013). Returns one note per score changed."""
    snapshots = {w["label"]: w["standings"] for w in state["standings_weeks"]}
    notes: list[str] = []
    for label in state["matchups"]:
        number = gameweek.number(label)
        now, before = snapshots.get(label), snapshots.get(gameweek.label((number or 0) - 1))
        if now is not None and (before is not None or number == 1) and not provenance.is_final(state, label):
            notes += _reconcile_week(state, label, now, before, tol)
    return notes


def _set_lineup(
    state: SeasonState, gw_label: GwLabel, mgr: Manager, roster_pids: list[Pid], starter_pids: list[Pid]
) -> None:
    for key in ("team_rosters", "starting_xi", "starting_xi_unmatched"):
        state[key].setdefault(gw_label, {})
    state["team_rosters"][gw_label][mgr] = roster_pids
    state["starting_xi"][gw_label][mgr] = starter_pids
    state["starting_xi_unmatched"][gw_label][mgr] = []
    state.setdefault("lineup_slots", {}).setdefault(gw_label, {}).pop(mgr, None)  # stale once the lineup changes


def ingest_rebuilt_lineups(
    state: SeasonState,
    gw_label: GwLabel,
    squads: Mapping[Manager, tuple[Iterable[Pid], Iterable[Pid]]],
    log_file: str | None = None,
) -> None:
    """Store lineups rebuilt from the lineup log: {manager: (roster pids, starter pids)}, sorted for stable files."""
    for mgr, (roster, starters) in squads.items():
        _set_lineup(state, gw_label, mgr, sorted(roster), sorted(starters))
    provenance.record_lineups(state, gw_label, squads, {"kind": "lineup_log", "file": log_file})


def ingest_team_rosters(
    state: SeasonState, gw_label: GwLabel, roster_by_manager: Mapping[Manager, Mapping[Pid, Mapping[str, Any]]]
) -> SeasonState:
    """Record each manager's full roster and starting XI for a gameweek from parsed Team Roster CSVs
    ({manager: parse_team_roster_file output}; status "Act" = started). The ids are Fantrax's own, so no
    name matching is involved and the draft-day ownership snapshot cannot be stale here."""
    for mgr, roster in roster_by_manager.items():
        starters = [pid for pid, p in roster.items() if p.get("status") == "Act"]
        _set_lineup(state, gw_label, mgr, list(roster), starters)
    return state


def ingest_team_rosters_from_api(
    state: SeasonState, gw_label: GwLabel, api_rosters: Mapping[Manager, list[RosterItem]]
) -> SeasonState:
    """Same result as ingest_team_rosters, from fantrax_api.parse_api_team_rosters ({manager: [{playerId,
    pos, status}]}, status ACTIVE/RESERVE). Fantrax's own lineup lock: prefer it whenever the API channel is
    available that week, and fall back to the CSV exports otherwise."""
    for mgr, items in api_rosters.items():
        starters = [it["playerId"] for it in items if it.get("status") == "ACTIVE"]
        _set_lineup(state, gw_label, mgr, [it["playerId"] for it in items], starters)
        slots = {it["playerId"]: pos for it in items if (pos := it.get("pos"))}
        if slots:
            state.setdefault("lineup_slots", {}).setdefault(gw_label, {})[mgr] = slots
    return state


# ---------------------------------------------------------------------------
# players_index — the static, draft-day player universe (mirrors DATA.players
# in tab_manager.html / tab_season.html: {pid: {id,name,team,pos,owned,owner,
# bid,fairValue,verdict}}), built fresh each run from the static draft-day CSVs
# already in this project (not part of the weekly upload — these don't change
# once the auction is over, aside from free agency additions).
# ---------------------------------------------------------------------------


def _csv_rows(path: str | Path) -> Iterator[dict[str, str]]:
    with open(path, encoding="utf-8") as f:
        yield from csv.DictReader(f)


def _row_pid(r: Mapping[str, str]) -> Pid:
    return Pid(r.get("PlayerID") or (r.get("ID") or "").strip("*"))


def _unowned_player(pid: Pid, r: Mapping[str, str]) -> Player:
    """A player nobody holds: free-agent pool and live-universe rows share this shape."""
    return {
        "id": pid,
        "name": r.get("Player", ""),
        "team": r.get("Team", ""),
        "pos": r.get("PrimaryPos") or r.get("Position") or "",
        "posEligible": _parse_pos_eligible(r.get("Position")),
        "owned": False,
        "owner": None,
        "bid": 0,
        "fairValue": None,
        "verdict": None,
        "acquisition": None,
        "acquiredGw": None,
    }


def _owned_player(pid: Pid, r: Mapping[str, str], fair_value: Mapping[str, Any], lg: League) -> Player:
    """An auctioned player on a roster, with the preseason fair value if one was computed."""
    return {
        "id": pid,
        "name": r.get("Player", ""),
        "team": r.get("Team", ""),
        "pos": r.get("PrimaryPos_now") or r.get("Pos") or r.get("Position") or "",
        "posEligible": _parse_pos_eligible(r.get("Position")),
        "owned": True,
        "owner": canon_mgr(r.get("CurrentTeam"), lg),
        "bid": to_float(r.get("Bid"), None),
        "fairValue": fair_value.get("fairValue"),
        "verdict": fair_value.get("verdict"),
        "acquisition": "auction",
        "acquiredGw": None,
    }


def build_players_index(
    lg: League,
    rosters_csv_path: Path = START_ROSTERS,
    fair_value_csv_path: Path = REFERENCE / "fair_value_v3_full.csv",
    free_agents_csv_path: Path = FREE_AGENT_POOL,
    extra_universe_csv_path: Path = START_PLAYERS,
) -> PlayerIndex:
    """{pid: player} from three layers, highest priority first: rostered players (with fair value),
    the preseason free-agent pool, then the broader live player list.

    The pool file is a one-time preseason snapshot and not a superset of every player Fantrax can later
    show as a free agent (Nicolas Jackson, 06cm1, was in neither it nor the rosters, so a real waiver claim
    on him resolved to no id and vanished from every id-keyed view). The live list fills such gaps; a lower
    layer never overrides a higher one."""
    fv_by_pid = {
        r["PlayerID"]: {"fairValue": to_float(r.get("fair_value"), None), "verdict": r.get("verdict")}
        for r in _csv_rows(fair_value_csv_path)
    }
    players: PlayerIndex = {}
    for r in _csv_rows(rosters_csv_path):
        pid = _row_pid(r)
        if pid:
            players[pid] = _owned_player(pid, r, fv_by_pid.get(pid, {}), lg)
    layers = [free_agents_csv_path]
    if os.path.exists(extra_universe_csv_path):
        layers.append(extra_universe_csv_path)
    for path in layers:
        for r in _csv_rows(path):
            pid = _row_pid(r)
            if pid and pid not in players:
                players[pid] = _unowned_player(pid, r)
    return players


# ---------------------------------------------------------------------------
# Season-state persistence
# ---------------------------------------------------------------------------


def build_empty_state() -> SeasonState:
    return {
        "meta": {
            "season": SEASON,
            "last_updated": None,
            "elapsed_gw": 0,
            "weeks_loaded": [],
            "schema_version": SCHEMA_VERSION,
        },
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
        "lineup_slots": {},  # {gwLabel: {manager: {pid: slot}}} where each played (G/D/M/F), from API lineups
        "bench_watch": {},  # {manager: {pid: {name, pos, weeksFlagged, gws}}} — multi-week bench-outscored-starter tracker
        "matchups": {},  # {gwLabel: [Matchup, ...]}
        "provenance": provenance.empty(),  # where each lineup and matchup score came from
    }


def load_state_or_empty(json_path: str | Path) -> SeasonState:
    """The saved state, or a fresh empty season when none has been written yet. Last season's state is refused, so a new
    season is never folded into it or shown with its numbers."""
    if not os.path.exists(json_path):
        return build_empty_state()
    state = load_state(json_path=json_path)
    if state["meta"]["season"] != SEASON:
        raise StateError(
            f"the stored state is of {state['meta']['season']} and config/league.yaml says {SEASON}: `kbp build` starts "
            f"the new season from data/raw/{SEASON}"
        )
    return state


def load_state(json_path: str | Path | None = None, json_text: str | None = None) -> SeasonState:
    """Load the season state, upgrade it to the current schema version and check its shape. Corrupt, misshapen or
    too-new data raises StateError. Nothing is written back: the upgraded shape reaches the disk on the next save."""
    if json_text is not None:
        state = json.loads(json_text)
    elif json_path:
        with open(json_path, encoding="utf-8") as f:
            state = json.load(f)
    else:
        return build_empty_state()
    return validate_state(migrate(state))


def save_state(state: SeasonState, json_path: str | Path) -> str:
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
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, default=str)
            f.flush()
            os.fsync(f.fileno())
        with open(tmp, encoding="utf-8") as f:
            validate_state(json.load(f))  # confirm what hit the disk parses and validates
        if os.path.exists(json_path):
            shutil.copy2(json_path, json_path + ".prev")
        os.replace(tmp, json_path)  # atomic on the same filesystem
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return json_path
