"""Pull the league's rosters from Fantrax's public getTeamRosters endpoint and save them as an API pull.

The endpoint needs no sign-in. It returns every team's roster with each player's slot (ACTIVE or RESERVE) for the
current lineup period, which is the anchor the lineup rebuild walks back from (`kbp.ingest.lineup_log`) and the
lineup the Next Opponent and Wire boards read. A pull is only as good as its timing: taken before a gameweek locks it
is that gameweek's lineup as set, so `kbp pull-rosters` is meant to run every day, each pull overwriting the same
day's file, and the newest before the lock is the one that counts.

A pull is checked before it is saved: every team the league knows is there, each fields eleven ACTIVE players, and
no player is on two rosters. A pull that fails the check is not saved."""

import json
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from kbp.ingest.fantrax_api import TeamIds

URL = "https://www.fantrax.com/fxea/general/getTeamRosters?leagueId={league}"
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


def save(raw: Mapping[str, Any], api_dir: Path, day: date) -> Path:
    """Write the pull as rosters_gw<period>_<day>.json, compact and unescaped like the hand-saved pulls."""
    path = Path(api_dir) / f"rosters_gw{raw['period']}_{day.isoformat()}.json"
    path.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    return path


def pull(league: str, team_ids: TeamIds, api_dir: Path, day: date, get: Fetch = fetch) -> tuple[Path | None, list[str]]:
    """(the saved file, []) or (None, what was wrong)."""
    raw = get(URL.format(league=league))
    if found := problems(raw, team_ids):
        return None, found
    return save(raw, api_dir, day), []
