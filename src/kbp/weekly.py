"""The weekly driver: fold one gameweek's exports into the running season state.

`run_weekly_update` loads the state, ingests whichever inputs this run was given, and recomputes everything derived
from it, then saves the state (validated, atomically) and returns it with a `computed` dict for the page builders.
Every input is optional, so a run can carry only a claims log, or only an API pull.

Sources, by quality:
  - Matchups and real rank: `api_matchup_rows` (fxea API) beat `matchups_csv_path` (the plain Standings export).
  - Rosters and who started: `api_final_rosters` (Fantrax's lineup after the gameweek, with the autosub batch's rows
    from the lineup log undone) beat `api_rosters` (a pull taken before the week, so the manager's later edits are
    missing), which beat `team_roster_paths` (per-manager CSVs), which beat `starting_xi` (names typed in chat).
  - CSV only, no API equivalent: `of_csv_path` / `gk_csv_path` (per-player stats, the one hard dependency of almost
    every board), `claims_csv_path`, `trades_csv_path`, and `standings_csv_path` (the FP/G and category-split
    breakdown the API lacks).

`meta.elapsed_gw` is the gameweek number of the latest standings snapshot and gates every "through GW N" label, so a
gameweek only counts as loaded once its standings snapshot lands; matchups and rosters for a later week may be
ingested earlier without moving it. Gameweeks listed in `League.skipped_gameweeks` were never exported: the next
export after them covers them all (ADR 0009), and the only matchup it cannot give directly is derived from the table.
A departed player that Fantrax still exports belongs in `config/overrides.yaml`, not in code.

`kbp ingest GWn` (kbp.cli) is the normal entry point; `kbp.replay` drives the same function week by week.
"""

import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from kbp import gameweek
from kbp import league as league_config
from kbp.analytics import claims
from kbp.analytics import fair_value as fair_value
from kbp.analytics import waivers as waivers
from kbp.domain import players as dplayers
from kbp.domain import rules as rules
from kbp.domain import standings as standings
from kbp.domain.rules import SeasonFptsFn
from kbp.ingest import csv_parsers as csvp
from kbp.ingest import export_checks, lineup_log, loaders, provenance
from kbp.ingest import state_io as state_io
from kbp.league import League
from kbp.paths import STATE_PATH
from kbp.records import (
    ClaimPair,
    GwLabel,
    Manager,
    Matchup,
    Pid,
    PlayerIndex,
    PlayerWeek,
    RosterItem,
    Row,
    SeasonState,
    Source,
    StandingsWeek,
    TradeEvent,
)

log = logging.getLogger(__name__)

type PlayerLookup = Mapping[Pid, Mapping[str, Any]]  # the draft-day index plus every player the live stats know


@dataclass(frozen=True)
class WeekInputs:
    """Everything one gameweek's ingest can be given. Every field is optional: a run folds in what it has."""

    of_csv: Path | None = None  # outfield stats export
    gk_csv: Path | None = None  # goalkeeper stats export
    claims_csv: Path | None = None
    standings_csv: Path | None = None
    trades_csv: Path | None = None
    matchups_csv: Path | None = None
    team_roster_paths: Mapping[Manager, Path] = field(default_factory=dict)  # per-team roster exports
    starting_xi: Mapping[Manager, Sequence[str]] = field(default_factory=dict)  # names typed in chat
    api_matchups: Sequence[Matchup] = ()
    api_matchups_file: str | None = None  # the pull the rows came from, for provenance
    api_matchups_final: bool = False  # a final_matchups pull: Fantrax's record once stat corrections stopped counting
    api_rosters: Mapping[Manager, list[RosterItem]] = field(default_factory=dict)
    api_rosters_file: str | None = None
    api_final_rosters: Mapping[Manager, list[RosterItem]] = field(default_factory=dict)  # after the autosub batch
    api_final_rosters_file: str | None = None
    lineup_batch: Mapping[Manager, Sequence[lineup_log.LogRow]] = field(default_factory=dict)  # the batch's rows

    @property
    def has_player_data(self) -> bool:
        """Player stats or a standings snapshot: the files that make a gameweek a data week."""
        return bool(self.of_csv or self.gk_csv or self.standings_csv)

    def provided(self) -> list[str]:
        """Names of the fields that carry something, for reporting what a run is about to ingest."""
        return sorted(f.name for f in fields(self) if getattr(self, f.name))


class GapError(ValueError):
    """The gameweek to ingest would skip weeks that were not declared as never exported."""


def _check_no_undeclared_gap(state: SeasonState, gw_label: GwLabel, lg: League) -> None:
    """Refuse to jump over a gameweek that is neither loaded nor declared in `skipped_gameweeks`: a typo in the
    label or a forgotten export would otherwise leave a hole that later reads as a week with no points."""
    loaded = [n for w in (*state["player_weeks"], *state["standings_weeks"]) if (n := gameweek.number(w["label"]))]
    if not loaded:
        return  # the first export of a season (or of a fixture) may start anywhere
    new = gameweek.number(gw_label) or 0
    skipped = [n for n in range(max(loaded, default=0) + 1, new) if n not in lg.skipped_gameweeks]
    if skipped:
        raise GapError(
            f"{gw_label} would skip {', '.join(gameweek.label(n) for n in skipped)}: ingest them first, or list them "
            f"under skipped_gameweeks in config/league.yaml if no export of them exists"
        )


def run_weekly_update(
    gw_label: GwLabel,
    inputs: WeekInputs | None = None,
    *,
    state_path: str | Path = STATE_PATH,
    players: PlayerIndex | None = None,
    lg: League | None = None,
) -> tuple[SeasonState, Row]:
    """Runs one gameweek's update against the running state and returns the
    updated state dict plus a `computed` dict of everything the two dynamic
    pages need to render (so build_swot_behavior.py / build_fairvalue_efficiency.py
    don't have to re-derive it)."""
    inputs = inputs or WeekInputs()
    lg = lg or league_config.LEAGUE
    if players is None:
        players = state_io.build_players_index(lg)

    state = state_io.load_state_or_empty(state_path)
    _check_no_undeclared_gap(state, gw_label, lg)

    _ingest_player_stats(state, gw_label, inputs.of_csv, inputs.gk_csv)
    latest_week = state["player_weeks"][-1] if state["player_weeks"] else None
    prior_week = state["player_weeks"][-2] if len(state["player_weeks"]) > 1 else None
    season_fpts_fn = dplayers.make_season_fpts_fn(latest_week)

    # The claims/trades logs carry no ids, so names are matched against everyone the live stats know, not just
    # the draft-day index (waiver finds and new signings were never in it).
    known = dplayers.with_live_players(players, state["player_weeks"])
    _ingest_claims(state, gw_label, inputs.claims_csv, known, season_fpts_fn, lg)
    _ingest_trades(state, inputs.trades_csv, known, season_fpts_fn, lg)
    _ingest_standings(state, gw_label, inputs.standings_csv, lg)
    _ingest_matchups(state, gw_label, inputs, lg)
    for note in state_io.reconcile_matchups_with_standings(state):
        log.warning("matchup score reconciled with standings: %s", note)
    starting_xi_matched = _ingest_lineups(state, gw_label, inputs, known)
    _mark_week_loaded(state, gw_label, had_data=inputs.has_player_data)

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


def _csv_matchups_to_take(state: SeasonState, gw_label: GwLabel, export: Path, lg: League) -> list[Matchup]:
    """The export's blocks to store: the run's own gameweek, and earlier ones not stored yet; never a later one, and
    never a week whose scores are Fantrax's final record."""
    own = gameweek.number(gw_label) or 0
    rows = csvp.parse_gameweek_matchups(export.read_text(encoding="utf-8"), lg)
    return [
        r
        for r in rows
        if (gameweek.number(r["gw"]) or 0) <= own
        and (r["gw"] == gw_label or r["gw"] not in state["matchups"])
        and not provenance.is_final(state, r["gw"])
    ]


def _ingest_matchups(state: SeasonState, gw_label: GwLabel, inputs: WeekInputs, lg: League) -> None:
    """The API pull goes in first, then the CSV on top. The API is often pulled before Fantrax finalises a
    week's scores (GW8's pull was up to 2.75 points off), and the CSV is exported later, so the CSV's block for
    the run's own gameweek replaces whatever the API said. The CSV also restates the previous gameweek,
    sometimes a point off what the standings were built on (GW2-GW4), so earlier blocks are filled in only when
    missing, never overwritten. From GW13 the export also lists the coming gameweek's fixtures with 0-0 scores;
    a block after the run's own gameweek has not been played, so it is never stored.

    Fantrax's final record of a week (a `final_matchups` pull, taken once stat corrections stopped counting) is the
    exception: it is the official score, so it goes in as `api_final` and nothing overrides it (ADR 0013)."""
    if inputs.api_matchups:
        state_io.ingest_gameweek_matchups(state, inputs.api_matchups)
        weeks = {row["gw"] for row in inputs.api_matchups}
        source: Source = {
            "kind": "api_final" if inputs.api_matchups_final else "api_pull",
            "file": inputs.api_matchups_file,
        }
        provenance.record_matchups(state, weeks, source)
    if inputs.matchups_csv:
        taken = _csv_matchups_to_take(state, gw_label, inputs.matchups_csv, lg)
        state_io.ingest_gameweek_matchups(state, taken)
        provenance.record_matchups(
            state, {r["gw"] for r in taken}, {"kind": "matchups_csv", "file": inputs.matchups_csv.name}
        )
        _derive_skipped_matchups(state, gw_label, inputs.matchups_csv, lg)


def _derive_skipped_matchups(state: SeasonState, gw_label: GwLabel, table_csv: Path, lg: League) -> None:
    """A skipped gameweek's own matchups were never exported; when exactly one is missing, work it out from the
    league table in the same file (see `standings.derive_missing_matchups`) and say so in the provenance."""
    latest = gameweek.number(gw_label) or 0
    missing = [gameweek.label(n) for n in range(1, latest + 1) if gameweek.label(n) not in state["matchups"]]
    declared = [g for g in missing if gameweek.number(g) in lg.skipped_gameweeks]
    if len(missing) != 1 or not declared:
        if declared:
            log.warning("no matchups for %s: not derivable (only a single skipped week can be)", ", ".join(declared))
        return
    rows = standings.derive_missing_matchups(
        missing[0], csvp.parse_league_table(table_csv.read_text(encoding="utf-8"), lg), state["matchups"]
    )
    if rows is None:
        log.warning("%s matchups could not be derived from the league table", missing[0])
        return
    state_io.ingest_gameweek_matchups(state, rows)
    provenance.record_matchups(state, [missing[0]], {"kind": "derived", "file": table_csv.name})
    log.warning("%s matchups derived from the league table in %s (scores close, not exact)", missing[0], table_csv.name)


def _in_gameweek_order[T](weeks: Sequence[T], label: Callable[[T], str]) -> list[T]:
    """Weeks (or their labels) by gameweek number, so a week ingested late, once a later one is in, still lands
    where its snapshot belongs: week-to-week changes are read off neighbouring snapshots. Unnumbered labels last."""
    return sorted(weeks, key=lambda w: gameweek.number(label(w)) or 10**6)


def _mark_week_loaded(state: SeasonState, gw_label: GwLabel, had_data: bool) -> None:
    """weeks_loaded tracks actual DATA weeks (player stats and/or a standings snapshot landed under this label),
    not every run: a claims/trades-only refresh must not register a week with no data behind it."""
    state["meta"]["elapsed_gw"] = max((gameweek.number(w["label"]) or 0 for w in state["standings_weeks"]), default=0)
    if had_data and gw_label not in state["meta"]["weeks_loaded"]:
        state["meta"]["weeks_loaded"] = _in_gameweek_order([*state["meta"]["weeks_loaded"], gw_label], str)


def _ingest_player_stats(
    state: SeasonState, gw_label: GwLabel, of_csv_path: Path | None, gk_csv_path: Path | None
) -> None:
    """Cumulative season totals for this GW; re-running the same label overwrites rather than duplicates."""
    if not (of_csv_path or gk_csv_path):
        return
    of_text = of_csv_path.read_text(encoding="utf-8") if of_csv_path else None
    gk_text = gk_csv_path.read_text(encoding="utf-8") if gk_csv_path else None
    for path, text, kind in (
        (of_csv_path, of_text, export_checks.OUTFIELD),
        (gk_csv_path, gk_text, export_checks.KEEPERS),
    ):
        if path and text is not None:
            export_checks.check_stats(
                path.name, csvp.parse_player_stats(text), kind, state, gw_label, loaders.load_scoring_rules()
            )
    week = csvp.load_week(of_text, gk_text, gw_label)
    state["player_weeks"] = [w for w in state["player_weeks"] if w["label"] != gw_label]
    state["player_weeks"] = _in_gameweek_order([*state["player_weeks"], week], lambda w: w["label"])


def _ingest_claims(
    state: SeasonState,
    gw_label: GwLabel,
    claims_csv_path: Path | None,
    players: PlayerLookup,
    season_fpts_fn: SeasonFptsFn,
    lg: League,
) -> None:
    if not claims_csv_path:
        return
    cf = csvp.parse_claims_file(claims_csv_path.read_text(encoding="utf-8"), lg)
    if not cf["ok"]:
        raise export_checks.ExportError(f"{claims_csv_path.name} is not a claims export: {cf['error']}")
    pc = claims.pair_claims(cf["rows"], players, season_fpts_fn)

    def key(p: ClaimPair) -> tuple[Any, ...]:
        return (p["manager"], p["addPlayer"], p["dropPlayer"], p["gw"])

    # A stored pair that never resolved to an id is replaced by the freshly matched one, so players the index
    # learned about later are repaired rather than stuck as names.
    fresh = {key(p): p for p in pc["pairs"]}
    kept = [fresh.get(key(p), p) if _unresolved(p) else p for p in state["claim_pairs"]]
    seen = {key(p) for p in kept}
    _note_no_new_claims(state, gw_label, claims_csv_path.name, fresh.keys() - seen)
    state["claim_pairs"] = kept + [p for p in pc["pairs"] if key(p) not in seen]
    state["unmatched_claims"] = pc["unmatched"]
    state["failed_bids"] = pc["failedBids"]


def _note_no_new_claims(state: SeasonState, gw_label: GwLabel, name: str, new: Collection[Any]) -> None:
    """Say so when a new gameweek's cumulative claims log brings no claim: a week without any is possible but has not
    happened yet, and last week's file saved again looks the same."""
    if state["claim_pairs"] and gw_label not in state["meta"]["weeks_loaded"] and not new:
        log.warning("%s: %s has no claim the week before did not: is it an earlier week's file?", gw_label, name)


def _unresolved(pair: ClaimPair) -> bool:
    return not pair.get("addPid") or bool(pair.get("dropPlayer") and not pair.get("dropPid"))


def _unpriced(event: TradeEvent) -> bool:
    return any(a["type"] == "player" and a.get("fpts") is None for a in event["assets"])


def _ingest_trades(
    state: SeasonState,
    trades_csv_path: Path | None,
    players: PlayerLookup,
    season_fpts_fn: SeasonFptsFn,
    lg: League,
) -> None:
    if not trades_csv_path:
        return
    tf = csvp.parse_trades_file(trades_csv_path.read_text(encoding="utf-8"), lg)
    if not tf["ok"]:
        raise export_checks.ExportError(f"{trades_csv_path.name} is not a trades export: {tf['error']}")
    gt = rules.group_trades(tf["rows"], players, season_fpts_fn)

    def key(e: TradeEvent) -> tuple[Any, ...]:
        return (e["dt"], tuple(e["teams"]))

    fresh = {key(e): e for e in gt["events"]}
    kept = [fresh.get(key(e), e) if _unpriced(e) else e for e in state["trade_events"]]
    seen = {key(e) for e in kept}
    state["trade_events"] = kept + [e for e in gt["events"] if key(e) not in seen]
    state["failed_trade_events"] = gt["failedEvents"]


def _ingest_standings(state: SeasonState, gw_label: GwLabel, standings_csv_path: Path | None, lg: League) -> None:
    if not standings_csv_path:
        return
    sf = csvp.parse_standings_file(standings_csv_path.read_text(encoding="utf-8"), lg)
    if not sf["ok"]:
        raise export_checks.ExportError(f"{standings_csv_path.name} is not a detailed standings export: {sf['error']}")
    snap: StandingsWeek = {
        "label": gw_label,
        "standings": sf["standings"],
        "pointsGk": sf["pointsGk"],
        "pointsOf": sf["pointsOf"],
        "statsGk": sf["statsGk"],
        "statsOf": sf["statsOf"],
    }
    state["standings_weeks"] = [w for w in state["standings_weeks"] if w["label"] != gw_label]
    state["standings_weeks"] = _in_gameweek_order([*state["standings_weeks"], snap], lambda w: w["label"])


def _ingest_lineups(
    state: SeasonState, gw_label: GwLabel, inputs: WeekInputs, players: PlayerLookup
) -> dict[Manager, set[Pid]]:
    """Who started, per manager, as {manager: {playerId}}. Source order: Fantrax's final lineup with the autosub
    batch undone, then the fxea API's pre-week getTeamRosters pull, then per-manager Team Roster CSVs (Status=Act/Res),
    then names typed in chat matched against the players index."""
    matched: dict[Manager, set[Pid]] = {}
    if inputs.api_final_rosters:
        matched = _lineups_from_final(state, gw_label, inputs, players)
    elif inputs.api_rosters:
        matched = _lineups_from_api(state, gw_label, inputs)
    elif inputs.team_roster_paths:
        matched = _lineups_from_roster_files(state, gw_label, inputs.team_roster_paths)
    if inputs.starting_xi:
        matched.update(_lineups_typed(state, gw_label, inputs.starting_xi, players))
    return matched


def _store_api_lineups(
    state: SeasonState, gw_label: GwLabel, rosters: Mapping[Manager, list[RosterItem]], source: Source
) -> dict[Manager, set[Pid]]:
    state_io.ingest_team_rosters_from_api(state, gw_label, rosters)
    provenance.record_lineups(state, gw_label, rosters, source)
    return {mgr: {it["playerId"] for it in items if it.get("status") == "ACTIVE"} for mgr, items in rosters.items()}


def _lineups_from_api(state: SeasonState, gw_label: GwLabel, inputs: WeekInputs) -> dict[Manager, set[Pid]]:
    return _store_api_lineups(
        state, gw_label, inputs.api_rosters, {"kind": "api_pull", "file": inputs.api_rosters_file}
    )


def _lineups_from_final(
    state: SeasonState, gw_label: GwLabel, inputs: WeekInputs, players: PlayerLookup
) -> dict[Manager, set[Pid]]:
    """The lineups the managers set, from Fantrax's final ones with the autosub batch's moves undone. Exact: it
    gives eleven starters for every team-week of GW1-13, and the auto-sub rule then reproduces Fantrax's own subs."""
    names = csvp.PlayerNameIndex(players)
    rosters = {
        mgr: lineup_log.before_batch(items, inputs.lineup_batch.get(mgr, ()), names)
        for mgr, items in inputs.api_final_rosters.items()
    }
    return _store_api_lineups(state, gw_label, rosters, {"kind": "api_final", "file": inputs.api_final_rosters_file})


def _lineups_from_roster_files(
    state: SeasonState, gw_label: GwLabel, paths: Mapping[Manager, Path]
) -> dict[Manager, set[Pid]]:
    by_manager = {mgr: csvp.parse_team_roster_file(path.read_text(encoding="utf-8")) for mgr, path in paths.items()}
    state_io.ingest_team_rosters(state, gw_label, by_manager)
    for mgr, path in paths.items():
        provenance.record_lineups(state, gw_label, [mgr], {"kind": "roster_csv", "file": path.name})
    return {mgr: {pid for pid, p in roster.items() if p.get("status") == "Act"} for mgr, roster in by_manager.items()}


def _lineups_typed(
    state: SeasonState, gw_label: GwLabel, typed: Mapping[Manager, Sequence[str]], players: PlayerLookup
) -> dict[Manager, set[Pid]]:
    """Starters given by name: matched to ids, with the names that matched nobody kept beside them."""
    matched: dict[Manager, set[Pid]] = {}
    state["starting_xi"].setdefault(gw_label, {})
    state["starting_xi_unmatched"].setdefault(gw_label, {})
    for mgr, names in typed.items():
        found, unmatched = rules.match_starters_to_pids(names, players)
        state["starting_xi"][gw_label][mgr] = list(found.keys())
        state["starting_xi_unmatched"][gw_label][mgr] = unmatched
        provenance.record_lineups(state, gw_label, [mgr], {"kind": "typed", "file": None})
        matched[mgr] = set(found.keys())
        if unmatched:
            log.warning("%s starting XI — couldn't match: %s", mgr, unmatched)
    return matched


def _derive(state: SeasonState, players: PlayerIndex, latest_week: PlayerWeek | None, lg: League) -> Row:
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


def rebuild_bench_watch(state: SeasonState, players: PlayerLookup) -> None:
    """Recount the bench-watch tracker from every stored week's lineups. Needed after lineups are corrected, since
    the tracker is otherwise built up one ingest at a time from whatever lineup was stored then."""
    state["bench_watch"] = {}
    weeks = {w["label"]: w for w in state["player_weeks"]}
    for label, week in weeks.items():
        xi = {mgr: set(pids) for mgr, pids in state["starting_xi"].get(label, {}).items()}
        prior = weeks.get(gameweek.label((gameweek.number(label) or 0) - 1))
        rules.update_bench_watch(state, label, _starting_xi_reports(state, label, players, xi, week, prior))


def _is_single_week(state: SeasonState, gw_label: GwLabel) -> bool:
    """Whether the gameweek's stats snapshot is one gameweek's points: it follows the previous gameweek's snapshot
    (the first snapshot of a state has nothing before it and counts as one) or is not loaded at all."""
    labels = [w["label"] for w in state["player_weeks"]]
    i = labels.index(gw_label) if gw_label in labels else 0
    return i == 0 or rules.week_span(state["player_weeks"], i) == 1


def _starting_xi_reports(
    state: SeasonState,
    gw_label: GwLabel,
    players: PlayerLookup,
    starting_xi_matched: Mapping[Manager, set[Pid]],
    latest_week: PlayerWeek | None,
    prior_week: PlayerWeek | None,
) -> dict[Manager, Row]:
    if not _is_single_week(state, gw_label):
        return {}  # several gameweeks' points in one number cannot be split into one lineup's week
    reports = {}
    team_rosters_this_gw = state.get("team_rosters", {}).get(gw_label, {})
    slots, scoring = state.get("lineup_slots", {}).get(gw_label, {}), loaders.load_scoring_rules()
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
            slots=slots.get(mgr),
            scoring=scoring,
        )
    return reports
