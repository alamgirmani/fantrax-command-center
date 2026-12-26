"""Rebuild the season state from the raw exports and compare it with the live state.

The live state is the product of many ingests, some from files that were never kept. Replay answers "can the raw
folder alone reproduce it?": it folds data/raw/<season>/gwNN/ into an empty state, week by week, through the same
driver the weekly ingest uses, and reports every difference. A replay stops at the first week whose player-stats
exports are missing, because the stats are cumulative snapshots and the analysis indexes weeks by position, so a
hole would silently shift every later week."""

import dataclasses
import hashlib
import json
import re
import tempfile
import unicodedata
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kbp import gameweek, read_guard, weekly
from kbp.domain import players as dplayers
from kbp.domain import rules
from kbp.ingest import export_checks, lineup_log, loaders, state_io
from kbp.ingest import fantrax_api as fx
from kbp.ingest.csv_parsers import PlayerNameIndex
from kbp.league import League
from kbp.paths import API_DIR, CONFIG, FREE_AGENT_POOL, RAW_SEASON, REFERENCE, START_PLAYERS, START_ROSTERS
from kbp.records import GwLabel, Manager, Pid, Row, SeasonState

# Required to replay a week; the other exports enrich it when present.
REQUIRED = ("outfield.csv", "goalkeepers.csv")
STANDINGS = ("standings_detailed.csv", "standings.csv")
CLAIMS = ("claims_cumulative.csv", "claims.csv", "claims_cumulative_waivers.csv")
TRADES = ("trades_cumulative.csv", "trades.csv")


def fold_files() -> list[Path]:
    """What every week's fold reads besides that week's own inputs: the league config and scoring rules, and the
    pre-season player snapshots the claims and trades logs are matched against (no pull rewrites these, so a new
    week of data leaves them, and the checkpoints built on them, alone)."""
    snapshots = [
        START_ROSTERS,
        FREE_AGENT_POOL,
        START_PLAYERS,
        REFERENCE / "fair_value_v3_full.csv",
        REFERENCE / "manager_txn_summary.csv",
    ]
    return sorted(f for f in [*CONFIG.rglob("*"), *snapshots] if f.is_file())


def available_weeks(raw_dir: str | Path = RAW_SEASON) -> list[int]:
    """Gameweek numbers that have a gwNN folder, ascending."""
    nums = (gameweek.number(p.name) for p in Path(raw_dir).glob("gw[0-9]*") if p.is_dir())
    return sorted(n for n in nums if n is not None)


def _letters(name: str) -> str:
    """A team name reduced to its lowercase letters: how Fantrax spells it inside an export's file name."""
    return "".join(c for c in unicodedata.normalize("NFKD", name).lower() if "a" <= c <= "z")


def roster_paths(folder: Path, managers: Iterable[Manager]) -> dict[Manager, Path]:
    """{manager: path} for the per-team roster exports in `folder`. Fantrax names them
    `<id>-FantraxTeamRosterKappaBetaPhi<team>.csv` with the team name as bare letters, sometimes cut short
    ("Goal Digger's XI" is `goaldiggers`), so a file belongs to the one manager whose name starts with that slug."""
    out: dict[Manager, Path] = {}
    for f in sorted(folder.glob("*FantraxTeamRoster*.csv")):
        m = re.search(r"FantraxTeamRoster.*?Phi(.+)\.csv$", f.name)
        slug = m.group(1) if m else ""
        hits = [mgr for mgr in managers if slug and _letters(mgr).startswith(slug)]
        if len(hits) == 1:
            out[hits[0]] = f
    return out


def week_inputs(
    n: int, lg: League, raw_dir: str | Path = RAW_SEASON, api_dir: str | Path = API_DIR
) -> weekly.WeekInputs:
    """The inputs for gameweek n's ingest, from whatever files exist: the raw folder's exports and the newest API
    pulls for that week. Anything missing is simply left out. A final lineup pull (`final_rosters_gwN`, taken after
    the week) comes with the lineup log's autosub-batch rows for the week, so the ingest can undo them."""
    label, d, team_ids = gameweek.label(n), Path(raw_dir) / f"gw{n:02d}", lg.team_ids

    def pick(*names: str) -> Path | None:
        return next((d / x for x in names if (d / x).exists()), None)

    detailed, plain = pick(STANDINGS[0]), pick(STANDINGS[1])
    final = loaders.latest_api_for_week(api_dir, "final_matchups", n)
    matchups, rosters = (  # Fantrax's record taken after the week beats a pull taken during it
        final or loaders.latest_api_for_week(api_dir, "matchups", n),
        loaders.latest_api_for_week(api_dir, "rosters", n),
    )
    return weekly.WeekInputs(
        of_csv=pick("outfield.csv"),
        gk_csv=pick("goalkeepers.csv"),
        claims_csv=pick(*CLAIMS),
        trades_csv=pick(*TRADES),
        standings_csv=detailed or plain,
        matchups_csv=plain if detailed else None,
        team_roster_paths=roster_paths(d / "rosters", team_ids.values()),
        api_matchups=fx.parse_api_matchups(json.loads(matchups.read_text(encoding="utf-8")), label, team_ids)
        if matchups
        else (),
        api_matchups_file=matchups.name if matchups else None,
        api_matchups_final=final is not None,
        api_rosters=fx.parse_api_team_rosters(json.loads(rosters.read_text(encoding="utf-8")), team_ids)
        if rosters
        else {},
        api_rosters_file=rosters.name if rosters else None,
        **_final_lineup_inputs(n, lg, raw_dir, api_dir),
    )


def _final_lineup_inputs(n: int, lg: League, raw_dir: str | Path, api_dir: str | Path) -> dict[str, Any]:
    """The week's final lineup pull and the lineup log's autosub rows for it, as WeekInputs fields; none without
    both."""
    final = loaders.latest_api_for_week(api_dir, "final_rosters", n)
    log = lineup_log.find_log(raw_dir) if final else None
    if final is None or log is None:
        return {}
    return {
        "api_final_rosters": fx.parse_api_team_rosters(json.loads(final.read_text(encoding="utf-8")), lg.team_ids),
        "api_final_rosters_file": final.name,
        "lineup_batch": week_batch(log, n, lg),
    }


def week_batch(log: Path, n: int, lg: League) -> dict[Manager, list[lineup_log.LogRow]]:
    """{manager: the rows Fantrax's autosub batch wrote for gameweek n} in the lineup log."""
    rows = lineup_log.batch_rows(lineup_log.parse_log_rows(log.read_text(encoding="utf-8"), lg))
    return {mgr: found for (week, mgr), found in rows.items() if week == n}


def missing_required(n: int, raw_dir: str | Path = RAW_SEASON) -> list[str]:
    """Names of the player-stats exports a replay of gameweek n lacks."""
    d = Path(raw_dir) / f"gw{n:02d}"
    return [name for name in REQUIRED if not (d / name).exists()]


@dataclass
class Replay:
    state: SeasonState
    replayed: list[GwLabel] = field(default_factory=list)  # labels in the state, resumed or folded
    stopped_at: str | None = None  # first label that could not be replayed, with the reason
    reason: str = ""
    rebuilt_lineups: dict[GwLabel, list[Manager]] = field(default_factory=dict)  # whose XI came from the lineup log
    lineup_gaps: list[GwLabel] = field(default_factory=list)  # labels still missing a manager's XI
    resumed_from: str | None = None  # the checkpoint the fold started from, None when it started from GW1
    folded: list[GwLabel] = field(default_factory=list)  # labels actually folded on this run


# ---- checkpoints: fold only the weeks whose inputs changed ------------------------------------------------------
#
# The exports are cumulative snapshots, so the state after gameweek n depends only on the state after n-1 and week
# n's own inputs. Each week's inputs get a content fingerprint, and the fingerprints are chained from a seed (the
# ingest code and the season's fixed files, supplied by the caller): h(n) = sha256(h(n-1), label, fingerprint(n)).
# The state after each fold is kept as a checkpoint named by its chain hash. A run resumes from the newest
# checkpoint still on the chain and folds only what follows: a new week folds one week, a corrected export for
# week k refolds k onward, a change to the ingest code changes the seed and refolds everything.

CHECKPOINT = "state_{label}_{h}.json"


def _paths(x: Any) -> list[Path]:
    """Every file named anywhere in week inputs."""
    if isinstance(x, Path):
        return [x]
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return _paths([getattr(x, f.name) for f in dataclasses.fields(x)])
    if isinstance(x, Mapping):
        return _paths(list(x.values()))
    if isinstance(x, list | tuple):
        return [p for v in x for p in _paths(v)]
    return []


def _canon(x: Any) -> Any:
    """A JSON-ready form of week inputs in which a file is its content hash: two runs over the same data give the
    same fingerprint whatever the file's path or timestamp."""
    if isinstance(x, Path):
        return hashlib.sha256(x.read_bytes()).hexdigest() if x.is_file() else None
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return {f.name: _canon(getattr(x, f.name)) for f in dataclasses.fields(x)}
    if isinstance(x, Mapping):
        return {str(k): _canon(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_canon(v) for v in x]
    return x


def week_fingerprint(inputs: weekly.WeekInputs) -> str:
    """The content of one week's inputs: its own exports byte for byte, and its slice of the API pulls and of the
    cumulative lineup log (a longer log changes a week's fingerprint only if that week's rows changed)."""
    return hashlib.sha256(json.dumps(_canon(inputs), sort_keys=True, default=str).encode()).hexdigest()


def chain(prev: str, label: str, fingerprint: str) -> str:
    return hashlib.sha256(f"{prev}|{label}|{fingerprint}".encode()).hexdigest()[:20]


@dataclass
class _Week:
    label: GwLabel
    inputs: weekly.WeekInputs
    h: str


def _plan(
    lg: League, raw_dir: str | Path, api_dir: str | Path, through: int | None, seed: str, result: Replay
) -> list[_Week]:
    """The weeks to have in the state, in order, each with its inputs and chain hash, up to the first gap (recorded
    on `result`). A week the league declares skipped (never exported, ADR 0009) is passed over."""
    nums = available_weeks(raw_dir)
    last = through or (nums[-1] if nums else 0)
    weeks: list[_Week] = []
    h = seed
    for n in range(1, last + 1):
        label = gameweek.label(n)
        if n not in nums and n in lg.skipped_gameweeks:
            continue
        missing = ["no raw folder"] if n not in nums else missing_required(n, raw_dir)
        if missing:
            result.stopped_at = label
            result.reason = missing[0] if n not in nums else "missing " + ", ".join(missing)
            break
        inputs = week_inputs(n, lg, raw_dir, api_dir)
        h = chain(h, label, week_fingerprint(inputs))
        weeks.append(_Week(label, inputs, h))
    return weeks


def _checkpoint(folder: Path, w: _Week) -> Path:
    return folder / CHECKPOINT.format(label=w.label, h=w.h)


def _resume_point(weeks: Sequence[_Week], folder: Path | None) -> int:
    """How many leading weeks a checkpoint already covers (0: start from an empty state)."""
    if folder is None:
        return 0
    return max((i + 1 for i, w in enumerate(weeks) if _checkpoint(folder, w).exists()), default=0)


def _prune(folder: Path, weeks: Sequence[_Week]) -> None:
    """Delete checkpoints that are no longer on the chain (an older correction, older code)."""
    keep = {_checkpoint(folder, w).name for w in weeks}
    for f in folder.glob("state_*.json"):
        if f.name not in keep:
            f.unlink()


def replay(
    lg: League,
    raw_dir: str | Path = RAW_SEASON,
    api_dir: str | Path = API_DIR,
    through: int | None = None,
    checkpoints: Path | None = None,
    seed: str = "",
) -> Replay:
    """Fold the raw weeks into a state, in order, stopping at the first week that cannot be replayed (a file is missing
    or is not the export it should be). Week 1 up
    to `through` (a number) are considered; a week with no folder counts as a gap too, unless the league declares
    it skipped. With a `checkpoints` folder the fold resumes from the newest checkpoint on the chain (see above)
    and leaves one per week; without one it starts from an empty state (`kbp replay`, the independent check)."""
    result = Replay(state_io.build_empty_state())
    weeks = _plan(lg, raw_dir, api_dir, through, seed, result)
    start = _resume_point(weeks, checkpoints)
    if start:
        assert checkpoints is not None
        result.state = state_io.load_state(json_path=_checkpoint(checkpoints, weeks[start - 1]))
        result.resumed_from = weeks[start - 1].label
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        state_io.save_state(result.state, path)
        allowed = [*fold_files(), path]
        for w in weeks[start:]:
            with read_guard.declared(f"the {w.label} fold", [*allowed, *_paths(w.inputs)]):
                try:
                    result.state, _ = weekly.run_weekly_update(w.label, w.inputs, state_path=path, lg=lg)
                except export_checks.ExportError as e:
                    result.stopped_at, result.reason = w.label, str(e)
                    weeks = weeks[: weeks.index(w)]
                    break
            result.folded.append(w.label)
            if checkpoints is not None:
                checkpoints.mkdir(parents=True, exist_ok=True)
                state_io.save_state(result.state, _checkpoint(checkpoints, w))
    if checkpoints is not None and checkpoints.exists():
        _prune(checkpoints, weeks)
    result.replayed = [w.label for w in weeks]
    fill_lineups_from_log(result, lg, raw_dir, api_dir)
    return result


def find_lineup_log(raw_dir: str | Path = RAW_SEASON) -> Path | None:
    """The lineup-change log to use (lineup_log.find_log)."""
    return lineup_log.find_log(raw_dir)


def _matchup_scores(state: SeasonState, label: GwLabel) -> dict[Manager, float]:
    scores: dict[Manager, float] = {}
    for m in state["matchups"].get(label, []):
        scores[m["away"]], scores[m["home"]] = m["awayFPts"], m["homeFPts"]
    return scores


def _score_gap(
    state: SeasonState,
    index: Mapping[Pid, Mapping[str, Any]],
    label: GwLabel,
    mgr: Manager,
    roster: Iterable[Pid],
    xi: Iterable[Pid],
) -> float:
    """How far the XI's auto-subbed points are from the manager's official matchup score that gameweek."""
    weeks = {w["label"]: w["stats"] for w in state["player_weeks"]}
    prior = weeks.get(gameweek.label((gameweek.number(label) or 0) - 1))
    slots = state.get("lineup_slots", {}).get(label, {}).get(mgr)
    report = rules.starting_xi_report(
        mgr, list(roster), set(xi), weeks[label], index, prior, slots=slots, scoring=loaders.load_scoring_rules()
    )
    return abs(report["teamPtsFromXI"] - _matchup_scores(state, label).get(mgr, 0.0))


def _from_final_pull(state: SeasonState, label: GwLabel, mgr: Manager) -> bool:
    """Whether the stored lineup is Fantrax's final one with the autosub batch undone: exact, never second-guessed."""
    source = state["provenance"]["lineups"].get(label, {}).get(mgr)
    return source is not None and source["kind"] == "api_final"


def _adopt_better_lineups(
    result: Replay,
    index: Mapping[Pid, Mapping[str, Any]],
    label: GwLabel,
    rebuilt: Mapping[Manager, lineup_log.Squad],
    log_file: str,
) -> list[Manager]:
    """Store, for each manager with a valid rebuilt lineup, the rebuilt one unless the stored XI reproduces the
    official score at least as well. Returns the managers whose lineup came from the log."""
    state, taken = result.state, []
    for mgr, squad in rebuilt.items():
        stored = state["starting_xi"].get(label, {}).get(mgr)
        if not squad.valid or _from_final_pull(state, label, mgr):
            continue
        if stored:
            kept = _score_gap(state, index, label, mgr, state["team_rosters"].get(label, {}).get(mgr, []), stored)
            if kept <= _score_gap(state, index, label, mgr, squad.roster, squad.starters):
                continue
        state_io.ingest_rebuilt_lineups(state, label, {mgr: (squad.roster, squad.starters)}, log_file)
        taken.append(mgr)
    return taken


def fill_lineups_from_log(result: Replay, lg: League, raw_dir: str | Path, api_dir: str | Path) -> None:
    """Rebuild each replayed week's lineups from the lineup log and keep, per manager, whichever of the rebuilt and
    the stored XI reproduces the week's official matchup score better (after the auto-sub rule). A stored XI is a
    roster pull taken at some moment, often before the week's edits; the rebuilt one is the end-of-week lineup.
    A manager-week whose rebuild is invalid (not eleven starters on the roster) keeps the stored XI, or none.
    Needs the log and a roster pull from a later gameweek to walk back from."""
    log, pull = find_lineup_log(raw_dir), loaders.latest_api(api_dir, "rosters_gw*.json")
    if log is None or pull is None or not result.replayed:
        return
    raw, state = json.loads(pull.read_text(encoding="utf-8")), result.state
    index = dplayers.with_live_players(state_io.build_players_index(lg), state["player_weeks"])
    lineups = lineup_log.rebuild(
        int(raw["period"]),
        lineup_log.anchor_from_pull(fx.parse_api_team_rosters(raw, lg.team_ids)),
        lineup_log.parse_lineup_log(log.read_text(encoding="utf-8"), lg),
        state["claim_pairs"],
        state["trade_events"],
        PlayerNameIndex(index),
    )
    for label in result.replayed:
        if (rebuilt := lineups.get(gameweek.number(label) or 0)) is None:
            continue
        if taken := _adopt_better_lineups(result, index, label, rebuilt, log.name):
            result.rebuilt_lineups[label] = taken
        if len(state["starting_xi"].get(label, {})) < len(lg.managers):
            result.lineup_gaps.append(label)


@dataclass
class LineupFix:
    """What `improve_lineups` changed: per week the managers whose XI now comes from the lineup log, the weeks still
    short of a manager's XI, and the mean gap to the official matchup score before and after."""

    adopted: dict[GwLabel, list[Manager]]
    missing: list[GwLabel]
    before: dict[GwLabel, float]
    after: dict[GwLabel, float]


def _mean_gaps(
    state: SeasonState, index: Mapping[Pid, Mapping[str, Any]], labels: Iterable[GwLabel]
) -> dict[GwLabel, float]:
    out: dict[GwLabel, float] = {}
    for label in labels:
        gaps = [
            _score_gap(state, index, label, mgr, state["team_rosters"].get(label, {}).get(mgr, []), xi)
            for mgr, xi in state["starting_xi"].get(label, {}).items()
        ]
        if gaps:
            out[label] = round(sum(gaps) / len(gaps), 2)
    return out


def improve_lineups(
    state: SeasonState, lg: League, raw_dir: str | Path = RAW_SEASON, api_dir: str | Path = API_DIR
) -> LineupFix:
    """Apply `fill_lineups_from_log` to a stored state in place, for every gameweek with a standings snapshot, and
    measure how close the lineups are to the official scores before and after."""
    labels = [w["label"] for w in state["standings_weeks"]]
    index = dplayers.with_live_players(state_io.build_players_index(lg), state["player_weeks"])
    before = _mean_gaps(state, index, labels)
    result = Replay(state, replayed=labels)
    fill_lineups_from_log(result, lg, raw_dir, api_dir)
    if result.rebuilt_lineups:
        weekly.rebuild_bench_watch(state, index)
    return LineupFix(result.rebuilt_lineups, result.lineup_gaps, before, _mean_gaps(state, index, labels))


def _labelled(items: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {w["label"]: w for w in items}


def _only_fields_live_has(week: Mapping[str, Any], live_week: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """The replayed week without the per-player fields the live week predates (`posEligible` was added after
    GW1-GW5 were stored): a field the live state never had cannot disagree with it."""
    if live_week is None:
        return week
    stats = {
        pid: {k: v for k, v in rec.items() if k in live_week["stats"][pid]} if pid in live_week["stats"] else rec
        for pid, rec in week["stats"].items()
    }
    return {**week, "stats": stats}


def _snapshot_diffs(replayed: Mapping[str, Any], live: Mapping[str, Any], labels: Sequence[str]) -> list[str]:
    """Stat snapshots and standings, week by week."""
    out: list[str] = []
    for key in ("player_weeks", "standings_weeks"):
        a, b = _labelled(replayed.get(key, [])), _labelled(live.get(key, []))
        if key == "player_weeks":
            a = {label: _only_fields_live_has(week, b.get(label)) for label, week in a.items()}
        out += [
            f"{key} {label}: " + ("missing in live" if label not in b else "differs")
            for label in labels
            if a.get(label) != b.get(label)
        ]
    return out


def _week_diffs(replayed: Mapping[str, Any], live: Mapping[str, Any], labels: Sequence[str]) -> list[str]:
    """Per-gameweek data: stat snapshots, standings, matchups, lineups and roster snapshots."""
    out = _snapshot_diffs(replayed, live, labels)
    out += [
        f"matchups {label}: differs"
        for label in labels
        if replayed.get("matchups", {}).get(label) != live.get("matchups", {}).get(label)
    ]
    # Lineups are snapshots taken at some moment of the week (or rebuilt from the lineup log), so two correct
    # sources rarely agree player for player; `lineup_agreement` measures the gap. Only a week that is missing
    # from the replay altogether is a difference.
    out += [
        f"starting_xi {label}: missing in replay"
        for label in labels
        if live.get("starting_xi", {}).get(label) and not replayed.get("starting_xi", {}).get(label)
    ]
    return out


def lineup_agreement(replayed: Mapping[str, Any], live: Mapping[str, Any], labels: Iterable[str]) -> dict[str, int]:
    """{label: starters that differ between the replayed and the live XI, summed over managers}, for the weeks
    both have. Zero means identical; a few is normal (automatic substitutions, pulls taken at different times)."""
    out: dict[str, int] = {}
    for label in labels:
        a, b = replayed.get("starting_xi", {}).get(label), live.get("starting_xi", {}).get(label)
        if a and b:
            out[label] = sum(len(set(a.get(m, [])) ^ set(b.get(m, []))) // 2 for m in b)
    return out


# Stamped when a pair or trade was first stored, so they legitimately differ whenever a replay stops earlier than
# the live state was built: the season total ("fpts"), and the club and positions a player had at that moment.
VOLATILE = {"addFPts", "dropFPts", "fpts", "addTeam", "dropTeam", "addPos", "dropPos"}


def _stable(x: Any) -> Any:
    """`x` with the volatile keys removed at every depth (a trade's `assets` are nested dicts)."""
    if isinstance(x, Mapping):
        return {k: _stable(v) for k, v in x.items() if k not in VOLATILE}
    if isinstance(x, list):
        return [_stable(v) for v in x]
    return x


def _event_diffs(
    key: str,
    ident: Callable[[Row], Hashable],
    replayed: Mapping[str, Any],
    live: Mapping[str, Any],
    labels: Sequence[str],
) -> list[str]:
    """Claims and trades, matched by identity: what only one side has, and what both have but disagree on."""
    weeks = {str(gameweek.number(label)) for label in labels}
    a = {ident(x): x for x in replayed.get(key, []) if str(x.get("gw")) in weeks}
    b = {ident(x): x for x in live.get(key, []) if str(x.get("gw")) in weeks}
    out = [f"{key}: only in replay {k}" for k in sorted(set(a) - set(b), key=str)]
    out += [f"{key}: only in live {k}" for k in sorted(set(b) - set(a), key=str)]
    return out + [f"{key}: {k} differs" for k in sorted(set(a) & set(b), key=str) if _stable(a[k]) != _stable(b[k])]


def compare(replayed: Mapping[str, Any], live: Mapping[str, Any], labels: Iterable[str]) -> list[str]:
    """Human-readable differences between the replayed state and the live one, restricted to the gameweeks in
    `labels` for per-week data. An empty list means the raw files reproduce the live state for those weeks."""
    labels = sorted(labels, key=gameweek.sort_key)
    return (
        _week_diffs(replayed, live, labels)
        + _event_diffs(
            "claim_pairs", lambda p: (p["manager"], p["addPlayer"], p["dropPlayer"], p["gw"]), replayed, live, labels
        )
        + _event_diffs("trade_events", lambda e: (e["dt"], tuple(e["teams"])), replayed, live, labels)
    )
