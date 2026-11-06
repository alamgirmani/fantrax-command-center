"""Rebuild the season state from the raw exports and compare it with the live state.

The live state is the product of many ingests, some from files that were never kept. Replay answers "can the raw
folder alone reproduce it?": it folds data/raw/2026-27/gwNN/ into an empty state, week by week, through the same
driver the weekly ingest uses, and reports every difference. A replay stops at the first week whose player-stats
exports are missing, because the stats are cumulative snapshots and the analysis indexes weeks by position, so a
hole would silently shift every later week."""

import json
import re
import tempfile
import unicodedata
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kbp import gameweek, weekly
from kbp.ingest import fantrax_api as fx
from kbp.ingest import loaders, state_io
from kbp.ingest.fantrax_api import TeamIds
from kbp.league import League
from kbp.paths import API_DIR, RAW_SEASON
from kbp.records import Row, SeasonState

# Required to replay a week; the other exports enrich it when present.
REQUIRED = ("outfield.csv", "goalkeepers.csv")
STANDINGS = ("standings_detailed.csv", "standings.csv")
CLAIMS = ("claims_cumulative.csv", "claims.csv", "claims_cumulative_waivers.csv")
TRADES = ("trades_cumulative.csv", "trades.csv")


def available_weeks(raw_dir: str | Path = RAW_SEASON) -> list[int]:
    """Gameweek numbers that have a gwNN folder, ascending."""
    nums = (gameweek.number(p.name) for p in Path(raw_dir).glob("gw[0-9]*") if p.is_dir())
    return sorted(n for n in nums if n is not None)


def _letters(name: str) -> str:
    """A team name reduced to its lowercase letters: how Fantrax spells it inside an export's file name."""
    return "".join(c for c in unicodedata.normalize("NFKD", name).lower() if "a" <= c <= "z")


def roster_paths(folder: Path, managers: Iterable[str]) -> dict[str, str]:
    """{manager: path} for the per-team roster exports in `folder`. Fantrax names them
    `<id>-FantraxTeamRosterKappaBetaPhi<team>.csv` with the team name as bare letters, sometimes cut short
    ("Goal Digger's XI" is `goaldiggers`), so a file belongs to the one manager whose name starts with that slug."""
    out: dict[str, str] = {}
    for f in sorted(folder.glob("*FantraxTeamRoster*.csv")):
        m = re.search(r"FantraxTeamRoster.*?Phi(.+)\.csv$", f.name)
        slug = m.group(1) if m else ""
        hits = [mgr for mgr in managers if slug and _letters(mgr).startswith(slug)]
        if len(hits) == 1:
            out[hits[0]] = str(f)
    return out


def week_inputs(
    n: int, team_ids: TeamIds, raw_dir: str | Path = RAW_SEASON, api_dir: str | Path = API_DIR
) -> dict[str, Any]:
    """Keyword arguments for weekly.run_weekly_update for gameweek n, from whatever files exist (None-valued
    entries are dropped). Paths are strings."""
    label, d = gameweek.label(n), Path(raw_dir) / f"gw{n:02d}"

    def pick(*names: str) -> Path | None:
        return next((d / x for x in names if (d / x).exists()), None)

    detailed, plain = pick(STANDINGS[0]), pick(STANDINGS[1])
    kwargs: dict[str, Any] = {
        "of_csv_path": pick("outfield.csv"),
        "gk_csv_path": pick("goalkeepers.csv"),
        "claims_csv_path": pick(*CLAIMS),
        "trades_csv_path": pick(*TRADES),
        "standings_csv_path": detailed or plain,
        "matchups_csv_path": plain if detailed else None,
    }
    matchups, rosters = (
        loaders.latest_api(api_dir, f"matchups_gw{n}*.json"),
        loaders.latest_api(api_dir, f"rosters_gw{n}*.json"),
    )
    if matchups:
        kwargs["api_matchup_rows"] = fx.parse_api_matchups(json.loads(matchups.read_text()), label, team_ids)
    kwargs["team_roster_paths"] = roster_paths(d / "rosters", team_ids.values()) or None
    if rosters:
        kwargs["api_rosters"] = fx.parse_api_team_rosters(json.loads(rosters.read_text()), team_ids)
    return {k: (str(v) if isinstance(v, Path) else v) for k, v in kwargs.items() if v is not None}


def missing_required(n: int, raw_dir: str | Path = RAW_SEASON) -> list[str]:
    """Names of the player-stats exports a replay of gameweek n lacks."""
    d = Path(raw_dir) / f"gw{n:02d}"
    return [name for name in REQUIRED if not (d / name).exists()]


@dataclass
class Replay:
    state: SeasonState
    replayed: list = field(default_factory=list)  # labels folded in
    stopped_at: str | None = None  # first label that could not be replayed, with the reason
    reason: str = ""


def replay(
    lg: League, raw_dir: str | Path = RAW_SEASON, api_dir: str | Path = API_DIR, through: int | None = None
) -> Replay:
    """Fold the raw weeks into a fresh state, in order, stopping at the first week that cannot be replayed.
    Week 1 up to `through` (a number) are considered; a week with no folder counts as a gap too."""
    nums = available_weeks(raw_dir)
    last = through or (nums[-1] if nums else 0)
    result = Replay(state_io.build_empty_state())
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "state.json"
        state_io.save_state(result.state, path)
        for n in range(1, last + 1):
            label = gameweek.label(n)
            if n not in nums:
                result.stopped_at, result.reason = label, "no raw folder"
                break
            if missing := missing_required(n, raw_dir):
                result.stopped_at, result.reason = label, "missing " + ", ".join(missing)
                break
            result.state, _ = weekly.run_weekly_update(
                label, state_path=path, lg=lg, **week_inputs(n, lg.team_ids, raw_dir, api_dir)
            )
            result.replayed.append(label)
    return result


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


def _week_diffs(replayed: Mapping[str, Any], live: Mapping[str, Any], labels: Sequence[str]) -> list[str]:
    """Per-gameweek data: stat snapshots, standings, matchups, lineups and roster snapshots."""
    out = []
    for key in ("player_weeks", "standings_weeks"):
        a, b = _labelled(replayed.get(key, [])), _labelled(live.get(key, []))
        if key == "player_weeks":
            a = {label: _only_fields_live_has(week, b.get(label)) for label, week in a.items()}
        out += [
            f"{key} {label}: " + ("missing in live" if label not in b else "differs")
            for label in labels
            if a.get(label) != b.get(label)
        ]
    for key in ("matchups", "starting_xi", "team_rosters"):
        out += [
            f"{key} {label}: differs"
            for label in labels
            if replayed.get(key, {}).get(label) != live.get(key, {}).get(label)
        ]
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
