"""Pull the league's rosters from Fantrax's public getTeamRosters endpoint and save them as an API pull.

The endpoint needs no sign-in, but every call carries the league's API key (FANTRAX_API_KEY; see `fetch`). It
returns every team's roster with each player's slot (ACTIVE or RESERVE) for the current lineup period, which is the
anchor the lineup rebuild walks back from (`kbp.ingest.lineup_log`) and the lineup the Next Opponent and Wire boards
read. A pull is only as good as its timing: taken before a gameweek locks it
is that gameweek's lineup as set, so `kbp pull-rosters` is meant to run often, each pull overwriting the same
day's file, and the newest before the lock is the one that counts.

A pull is checked before it is saved: every team the league knows is there, each fields eleven ACTIVE players, and
no player is on two rosters. A pull that fails the check is not saved.

`daily` also keeps Fantrax's record of the gameweek just finished: its lineups after the end-of-week autosub batch
(`final_rosters_gw<n>`, which the ingest turns back into the lineups the managers set) and its official scores
(`final_matchups_gw<n>`). The batch runs about two hours after the week's last match and stat corrections count for
six hours, so the finished week is pulled again every time while it is the latest one, and saved only when Fantrax's
record of it changed.

It also keeps the waiver wire: getLeagueInfo lists every player's status (WW on waivers, FA free, T on a team), saved
as `wire_status_<date>.json` whenever a status changed, and the whole league info (`league_info_<date>.json`) only when
the league's settings changed (scoring, periods, rosters), not merely a player's status.

`pull_live` keeps a gameweek while it is played: the lineups set for it and the scores so far
(`live_scores_gw<n>_<date>.json`, with the moment they were pulled), which kbp.analytics.ties reads.

`pull_drafted` keeps where Fantrax's other leagues draft each player (getAdp), as `draft_positions_<date>.json`. Fantrax
does not date that list, so ours carries the day. It is extra: the command says so when it fails, and goes on."""

import json
import os
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from kbp.ingest import loaders
from kbp.ingest.fantrax_api import TeamIds

URL = "https://www.fantrax.com/fxea/general/getTeamRosters?leagueId={league}"
MATCHUPS_URL = "https://www.fantrax.com/fxea/general/getMatchupScores?leagueId={league}&period={period}"
LEAGUE_INFO_URL = "https://www.fantrax.com/fxea/general/getLeagueInfo?leagueId={league}"
DRAFTED_URL = "https://www.fantrax.com/fxea/general/getAdp?sport=EPL"
API_KEY_ENV = "FANTRAX_API_KEY"
XI_SIZE = 11
TIMEOUT_S = 30

type Fetch = Callable[[str], Mapping[str, Any]]


class MissingApiKeyError(RuntimeError):
    """FANTRAX_API_KEY is not set."""


class FantraxRequestError(RuntimeError):
    """A call to Fantrax failed; the message names the endpoint only, never the URL with its key."""


def _request(url: str, key: str) -> Request:
    """The URL with the key added as `apiKey`, the way Fantrax's API reads it. A POST body is documented too, but
    Fantrax ignored a key sent that way, so it goes in the query string; the URL is never printed or raised."""
    sep = "&" if urlsplit(url).query else "?"
    return Request(f"{url}{sep}{urlencode({'apiKey': key})}", headers={"User-Agent": "kbp-client"})


def fetch(url: str) -> Mapping[str, Any]:
    """The endpoint's JSON. Fantrax wants the league's API key on every call; it is read from FANTRAX_API_KEY, and a
    failure is raised without the URL, so the key never reaches a log. A generic client name; nothing about the
    user is sent."""
    key = os.environ.get(API_KEY_ENV, "").strip().strip("\"'")
    if not key:
        raise MissingApiKeyError(f"{API_KEY_ENV} is not set; Fantrax's API needs a key on every call")
    endpoint = urlsplit(url).path.rsplit("/", 1)[-1]
    try:
        with urlopen(_request(url, key), timeout=TIMEOUT_S) as r:
            return json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise FantraxRequestError(f"{endpoint} failed: {type(e).__name__} {getattr(e, 'code', '')}".rstrip()) from None


def refusal(raw: Mapping[str, Any]) -> list[str]:
    """Fantrax's own reason when it refused a call (a missing or wrong key, say), or []."""
    error = raw.get("error")
    if isinstance(error, Mapping):
        return [f"Fantrax refused the call: {error.get('message') or error.get('code') or 'no reason given'}"]
    return []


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
    if found := refusal(raw):
        return found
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


def wire_status(info: Mapping[str, Any], day: date) -> dict[str, Any]:
    """The waiver wire from getLeagueInfo, in the shape `loaders.load_wire_snapshot` reads."""
    status = {pid: p.get("status") for pid, p in info.get("playerInfo", {}).items()}
    return {
        "source": "fxea getLeagueInfo playerInfo, status WW (all other non-owned = FA)",
        "pulled": day.isoformat(),
        "counts": {
            "FA": sum(s == "FA" for s in status.values()),
            "WW": sum(s == "WW" for s in status.values()),
            "owned": sum(s == "T" for s in status.values()),
        },
        "ww": sorted(pid for pid, s in status.items() if s == "WW"),
    }


def _newest(api_dir: Path, pattern: str) -> Mapping[str, Any] | None:
    path = loaders.latest_api(api_dir, pattern)
    return json.loads(path.read_text(encoding="utf-8")) if path else None


def pull_wire(league: str, api_dir: Path, day: date, get: Fetch = fetch) -> tuple[list[Path], list[str]]:
    """The waiver wire and, when the league's settings changed, the league info: (files saved, problems)."""
    info = get(LEAGUE_INFO_URL.format(league=league))
    if not info.get("playerInfo"):
        return [], refusal(info) or ["no player statuses in getLeagueInfo"]
    wire = wire_status(info, day)
    last = _newest(api_dir, "wire_status_*.json") or {}
    wanted = {
        "wire_status": (wire, (last.get("ww"), last.get("counts")) != (wire["ww"], wire["counts"])),
        "league_info": (info, _settings(_newest(api_dir, "league_info_*.json")) != _settings(info)),
    }
    out = Path(api_dir)
    return [_write(raw, out / f"{kind}_{day.isoformat()}.json") for kind, (raw, new) in wanted.items() if new], []


def live_scores(raw: Mapping[str, Any]) -> dict[str, list[float]]:
    """{Fantrax team id: [its score so far, how many of its players have played]}."""
    sides = [m[side] for m in raw.get("matchups") or [] for side in ("away", "home")]
    return {s["teamId"]: [float(s.get("score") or 0), int(s.get("gamesPlayed") or 0)] for s in sides}


def pull_live(
    league: str, team_ids: TeamIds, api_dir: Path, now: datetime, period: int, get: Fetch = fetch
) -> tuple[list[Path], list[str]]:
    """The lineups and the scores so far of gameweek `period`, each saved when it changed: (files saved, problems)."""
    rosters = get(URL.format(league=league) + f"&period={period}")
    scores = live_scores(get(MATCHUPS_URL.format(league=league, period=period)))
    if found := problems(rosters, team_ids) + ([] if scores else [f"no live scores for GW{period}"]):
        return [], found
    saved, day = [], now.date().isoformat()
    if _changed(rosters, Path(api_dir), "rosters", period):
        saved.append(save(rosters, api_dir, now.date()))
    if (_newest(api_dir, f"live_scores_gw{period}_*.json") or {}).get("scores") != scores:
        told = {"pulled": now.isoformat(timespec="minutes"), "scores": scores}
        saved.append(_write(told, Path(api_dir) / f"live_scores_gw{period}_{day}.json"))
    return saved, []


def pull_drafted(api_dir: Path, day: date, get: Callable[[str], Any] = fetch) -> tuple[list[Path], list[str]]:
    """Every player's average draft position, when it differs from the newest list kept: (files saved, problems)."""
    raw = get(DRAFTED_URL)
    if not isinstance(raw, list) or not raw:
        return [], (refusal(raw) if isinstance(raw, Mapping) else []) or ["no draft positions in getAdp"]
    told = {p["id"]: p["ADP"] for p in raw}
    if (_newest(api_dir, "draft_positions_*.json") or {}).get("positions") == told:
        return [], []
    out = Path(api_dir) / f"draft_positions_{day.isoformat()}.json"
    return [_write({"saved": day.isoformat(), "positions": told}, out)], []


def _settings(info: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The league info without the player statuses, which change daily."""
    return None if info is None else {k: v for k, v in info.items() if k != "playerInfo"}


def reported(pull_part: Callable[[], tuple[list[Path], list[str]]]) -> tuple[list[Path], list[str]]:
    """One part of a pull, with a failed call turned into a problem like any other, so the parts after it still run."""
    try:
        return pull_part()
    except FantraxRequestError as e:
        return [], [str(e)]


def daily(league: str, team_ids: TeamIds, api_dir: Path, day: date, get: Fetch = fetch) -> tuple[list[Path], list[str]]:
    """The day's run: the current lineups, the finished gameweek before them, and the waiver wire. (files saved,
    problems found); a problem with one, a failed call included, does not stop the others. Only the finished gameweek
    depends on another part: without the current lineups nothing says which gameweek has finished."""
    period: int | None = None

    def current() -> tuple[list[Path], list[str]]:
        nonlocal period
        path, found, period = _pull_current(league, team_ids, api_dir, day, get)
        return [path] if path else [], found

    saved, found = reported(current)
    if period and period > 1:
        finished = period - 1
        more, wrong = reported(lambda: pull_final(league, team_ids, api_dir, day, finished, get))
        saved += more
        found += [f"GW{finished} final: {w}" for w in wrong]
    wire, wrong = reported(lambda: pull_wire(league, api_dir, day, get))
    return saved + wire, found + wrong
