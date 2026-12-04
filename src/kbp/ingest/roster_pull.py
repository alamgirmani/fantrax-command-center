"""Pull the league's rosters from Fantrax's public getTeamRosters endpoint and save them as an API pull.

The endpoint needs no sign-in. It returns every team's roster with each player's slot (ACTIVE or RESERVE) for the
current lineup period, which is the anchor the lineup rebuild walks back from (`kbp.ingest.lineup_log`) and the
lineup the Next Opponent and Wire boards read. A pull is only as good as its timing: taken before a gameweek locks it
is that gameweek's lineup as set, so `kbp pull-rosters` is meant to run every day, each pull overwriting the same
day's file, and the newest before the lock is the one that counts.

A pull is checked before it is saved: every team the league knows is there, each fields eleven ACTIVE players, and
no player is on two rosters. A pull that fails the check is not saved.

`daily` also keeps Fantrax's record of the gameweek just finished: its lineups after the end-of-week autosub batch
(`final_rosters_gw<n>`, which the ingest turns back into the lineups the managers set) and its official scores
(`final_matchups_gw<n>`). The batch runs about two hours after the week's last match and stat corrections count for
six hours, so the finished week is pulled again every day while it is the latest one, and saved only when Fantrax's
record of it changed."""

import json
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from kbp.ingest import loaders
from kbp.ingest.fantrax_api import TeamIds

URL = "https://www.fantrax.com/fxea/general/getTeamRosters?leagueId={league}"
MATCHUPS_URL = "https://www.fantrax.com/fxea/general/getMatchupScores?leagueId={league}&period={period}"
XI_SIZE = 11
TIMEOUT_S = 30

type Fetch = Callable[[str], Mapping[str, Any]]


def fetch(url: str) -> Mapping[str, Any]:
    """The endpoint's JSON (a generic client name; nothing about the user is sent)."""
    with urlopen(Request(url, headers={"User-Agent": "kbp-client"}), timeout=TIMEOUT_S) as r:  # noqa: S310
        return json.loads(r.read().decode("utf-8"))


def _short_lineups(rosters: Mapping[str, Any], team_ids: TeamIds) -> list[str]:
    out = []
    for team_id, team in rosters.items():
        active = sum(item.get("status") == "ACTIVE" for item in team.get("rosterItems", []))
        if team_id in team_ids and active != XI_SIZE:
            out.append(f"{team_ids[team_id]} has {active} ACTIVE players, not {XI_SIZE}")
    return out


def _held_twice(rosters: Mapping[str, Any]) -> list[str]:
    held = Counter(item["id"] for team in rosters.values() for item in team.get("rosterItems", []))
    return [f"player {pid} is on {n} rosters" for pid, n in sorted(held.items()) if n > 1]


def problems(raw: Mapping[str, Any], team_ids: TeamIds) -> list[str]:
    """What is wrong with a pull, or [] when it can be saved."""
    if not isinstance(raw.get("period"), int):
        return ["no lineup period in the response"]
    rosters = raw.get("rosters") or {}
    missing = [f"{team_ids[t]} is missing" for t in team_ids if t not in rosters]
    return missing + _short_lineups(rosters, team_ids) + _held_twice(rosters)


def _write(raw: Mapping[str, Any], path: Path) -> Path:
    path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return path


def save(raw: Mapping[str, Any], api_dir: Path, day: date) -> Path:
    """Write the pull as rosters_gw<period>_<day>.json, compact and unescaped like the hand-saved pulls."""
    return _write(raw, Path(api_dir) / f"rosters_gw{raw['period']}_{day.isoformat()}.json")


def _changed(raw: Mapping[str, Any], api_dir: Path, kind: str, period: int) -> bool:
    """Whether `raw` differs from the newest saved `<kind>_gw<period>` pull (or there is none)."""
    newest = loaders.latest_api_for_week(api_dir, kind, period)
    return newest is None or json.loads(newest.read_text(encoding="utf-8")) != raw


def _final_problems(
    rosters: Mapping[str, Any], matchups: Mapping[str, Any], team_ids: TeamIds, period: int
) -> list[str]:
    found = problems(rosters, team_ids)
    if rosters.get("period") != period:
        found.append(f"asked for GW{period}'s lineups, got period {rosters.get('period')}")
    if not matchups.get("matchups"):
        found.append(f"no matchup scores for GW{period}")
    return found


def pull_final(
    league: str, team_ids: TeamIds, api_dir: Path, day: date, period: int, get: Fetch = fetch
) -> tuple[list[Path], list[str]]:
    """Fantrax's record of finished gameweek `period`: (the files saved, []) or ([], what was wrong). A file is saved
    only when it differs from the newest one kept for that gameweek."""
    rosters = get(URL.format(league=league) + f"&period={period}")
    matchups = get(MATCHUPS_URL.format(league=league, period=period))
    if found := _final_problems(rosters, matchups, team_ids, period):
        return [], found
    return [
        _write(raw, Path(api_dir) / f"{kind}_gw{period}_{day.isoformat()}.json")
        for kind, raw in (("final_rosters", rosters), ("final_matchups", matchups))
        if _changed(raw, Path(api_dir), kind, period)
    ], []


def pull(league: str, team_ids: TeamIds, api_dir: Path, day: date, get: Fetch = fetch) -> tuple[Path | None, list[str]]:
    """(the saved file, []) or (None, what was wrong)."""
    path, found, _period = _pull_current(league, team_ids, api_dir, day, get)
    return path, found


def _pull_current(
    league: str, team_ids: TeamIds, api_dir: Path, day: date, get: Fetch
) -> tuple[Path | None, list[str], int | None]:
    raw = get(URL.format(league=league))
    period = raw.get("period") if isinstance(raw.get("period"), int) else None
    if found := problems(raw, team_ids):
        return None, found, period
    return save(raw, api_dir, day), [], period


def daily(league: str, team_ids: TeamIds, api_dir: Path, day: date, get: Fetch = fetch) -> tuple[list[Path], list[str]]:
    """The day's run: the current lineups, and the finished gameweek before them. (files saved, problems found);
    a problem with one does not stop the other."""
    path, found, period = _pull_current(league, team_ids, api_dir, day, get)
    saved = [path] if path else []
    if period and period > 1:
        more, wrong = pull_final(league, team_ids, api_dir, day, period - 1, get)
        saved += more
        found += [f"GW{period - 1} final: {w}" for w in wrong]
    return saved, found
