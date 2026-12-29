"""Everything the analytics read from disk besides the season state: reference tables, past-season exports,
API pulls and the scoring rulebook. Analytics modules are pure functions of what these return (a test
enforces that), so a missing or malformed file is handled here, once."""

import csv
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from kbp import gameweek, season_name
from kbp.ingest import fantrax_api, lineup_log
from kbp.ingest.csv_parsers import canon_mgr, to_float
from kbp.ingest.fantrax_api import TeamIds
from kbp.league import League
from kbp.paths import (
    API_DIR,
    CODE,
    PAST_STATS,
    RAW,
    RAW_SEASON,
    REFERENCE,
    SCORING_RULES,
    SHOW_BIDS,
    START_PLAYERS,
    START_ROSTERS,
)
from kbp.records import DraftPick, GwLabel, Manager, Matchup, Row


def load_draft_picks(team_ids: TeamIds, path: Path | None = None) -> list[DraftPick]:
    """Fantrax's own record of the auction (the newest getDraftResults pull): [{pick, manager, bid, playerId}] in pick
    order. Empty if not pulled."""
    path = path or latest_api(API_DIR, "getDraftResults_*.json")
    if path is None:
        return []
    return fantrax_api.parse_api_draft_results(json.loads(path.read_text(encoding="utf-8")), team_ids)


def load_lineup_log(lg: League, raw_dir: str | Path = RAW_SEASON) -> list[lineup_log.Change]:
    """Every move in the newest lineup-change log (lineup_log.find_log), oldest first; empty without a log."""
    log = lineup_log.find_log(raw_dir)
    return lineup_log.parse_lineup_log(log.read_text(encoding="utf-8"), lg) if log else []


def load_scoring_rules() -> dict[str, Any]:
    """The league's scoring rulebook (pulled from Fantrax's getLeagueInfo): {"OF": {pos: {cat: pts}}, "GK": ...}."""
    return json.loads(Path(SCORING_RULES).read_text(encoding="utf-8"))


def latest_api(api_dir: str | Path, pattern: str) -> Path | None:
    """The most recently dated API pull matching the pattern (highest numbers in the file name), or None."""
    files = sorted(Path(api_dir).glob(pattern), key=lambda f: [int(x) for x in re.findall(r"\d+", f.name)])
    return files[-1] if files else None


def latest_api_for_week(api_dir: str | Path, kind: str, n: int) -> Path | None:
    """The newest `<kind>_gw<n>.json` or `<kind>_gw<n>_<date>.json` pull. A glob like `rosters_gw1*.json` would
    also match gw10-gw19, so the gameweek number must end where the name says it does."""
    exact = re.compile(rf"{re.escape(kind)}_gw{n}(?:_[^.]*)?\.json")
    files = [f for f in Path(api_dir).glob(f"{kind}_gw{n}*.json") if exact.fullmatch(f.name)]
    return max(files, key=lambda f: [int(x) for x in re.findall(r"\d+", f.name)], default=None)


def roster_lock_gw(api_dir: str | Path = API_DIR) -> int | None:
    """The gameweek the newest roster lock (rosters_gwNN*.json) was pulled for, or None when there is none."""
    rosters = latest_api(api_dir, "rosters_gw*.json")
    return gameweek_of(rosters.name) if rosters else None


def gameweek_of(name: str) -> int | None:
    """The gameweek in a pull's file name (rosters_gw17_2026-12-22.json: 17)."""
    m = re.search(r"gw(\d+)", name)
    return int(m.group(1)) if m else None


def load_draft_positions(api_dir: Path = API_DIR) -> list[tuple[str, dict[str, float]]]:
    """Every list of average draft positions kept this season, the oldest first: (the day it was saved, {pid: his
    position})."""
    pulls = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(api_dir.glob("draft_positions_*.json"))]
    return [(p["saved"], p["positions"]) for p in pulls]


def load_gameweek_start(gw: int, api_dir: str | Path = API_DIR) -> date | None:
    """The day gameweek `gw` starts, from the newest league info pull; None without one or past the season."""
    info = latest_api(api_dir, "league_info_*.json")
    periods = json.loads(info.read_text(encoding="utf-8"))["scoringPeriods"] if info else []
    return next((date.fromisoformat(p["startDate"][:10]) for p in periods if p["number"] == gw), None)


def gameweek_on(day: date, api_dir: Path = API_DIR) -> int | None:
    """The gameweek that `day` falls in, from the newest league info pull; None before the first one starts."""
    info = latest_api(api_dir, "league_info_*.json")
    periods = json.loads(info.read_text(encoding="utf-8"))["scoringPeriods"] if info else []
    return max((p["number"] for p in periods if date.fromisoformat(p["startDate"][:10]) <= day), default=None)


def load_lineups(gw: int, api_dir: Path = API_DIR) -> Row | None:
    """Who is on each roster for gameweek `gw` and which eleven are set, from its newest pull, in the shape
    load_wire_snapshot gives; None before it was pulled."""
    path = latest_api_for_week(api_dir, "rosters", gw)
    if path is None:
        return None
    rosters = json.loads(path.read_text(encoding="utf-8"))["rosters"]
    return {"rosters": rosters, "ww": set(), "ww_clear": {}, "rosters_file": path.name, "wire_file": path.name}


def load_live_scores(gw: int, api_dir: Path = API_DIR) -> Row | None:
    """The scores of gameweek `gw` so far: {pulled, scores: {Fantrax team id: [points, players who have played]}};
    None before they were pulled."""
    path = latest_api_for_week(api_dir, "live_scores", gw)
    return json.loads(path.read_text(encoding="utf-8")) if path else None


def show_bids(flag: Path = SHOW_BIDS) -> bool:
    """Whether this computer's own pages may show suggested bids: only where someone created the file, which git
    ignores, so nothing GitHub builds can."""
    return flag.is_file()


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_WAIVER_STATUS = re.compile(r"^W\b(?:\s*<small>\((\w+)\)</small>)?")  # 'W <small>(Tue)</small>': claims clear Tuesday


def _file_date(path: Path) -> str:
    m = _DATE.search(path.name)
    return m.group(0) if m else ""


def load_players_export(path: Path) -> list[dict[str, str]]:
    """The raw rows of a Fantrax Players export (every player in the league's pool with his Status)."""
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _team_for_each_code(owned: dict[str, list[str]], base: dict[str, Any]) -> dict[str, str]:
    """Which roster in the last roster lock each Status code in a Players export is. The export names a team only
    by a short code, so it is read off who owns whom: the code whose players overlap a roster the most is that
    roster, one code per roster. Raises when a code cannot be placed with confidence, rather than guessing."""
    held = {key: {i["id"] for i in team["rosterItems"]} for key, team in base.items()}
    pairs = sorted(
        ((len(set(ids) & held[key]), code, key) for code, ids in owned.items() for key in held), reverse=True
    )
    out: dict[str, str] = {}
    for overlap, code, key in pairs:
        if code not in out and key not in out.values():
            if overlap * 3 < len(owned[code]):
                raise ValueError(f"cannot place team code {code!r}: only {overlap} of {len(owned[code])} players match")
            out[code] = key
    return out


def wire_snapshot_from_players(rows: list[dict[str, str]], base: dict[str, Any]) -> Row:
    """Ownership and waivers from a Players export, on top of the last roster lock `base` (the lineup: which of a
    roster's players were ACTIVE comes only from the API pull, so a player added since stays RESERVE)."""
    owned: dict[str, list[str]] = {}
    ww: dict[str, str | None] = {}
    position = {}
    for r in rows:
        pid = r["ID"].strip("*")
        position[pid] = r["Position"].split(",")[0]
        if (w := _WAIVER_STATUS.match(r["Status"])) is not None:
            ww[pid] = w.group(1)
        elif r["Status"] != "FA":
            owned.setdefault(r["Status"], []).append(pid)
    team_of = _team_for_each_code(owned, base)
    slot = {i["id"]: i["status"] for team in base.values() for i in team["rosterItems"]}
    rosters = {
        team_of[code]: {
            "teamName": base[team_of[code]]["teamName"],
            "rosterItems": [{"id": p, "position": position[p], "status": slot.get(p, "RESERVE")} for p in ids],
        }
        for code, ids in owned.items()
    }
    return {"rosters": rosters, "ww": set(ww), "ww_clear": {p: d for p, d in ww.items() if d}}


def load_wire_snapshot(api_dir: Path = API_DIR, players_dir: Path | None = None) -> Row | None:
    """The newest roster lock and waiver-wire pull: {rosters, ww, ww_clear, rosters_file, wire_file}, or None until
    both exist. A Players export at least as new as the wire pull replaces it for who is owned and who is on
    waivers; the lineup still comes from the roster lock."""
    players_dir = players_dir or api_dir.parent / "players"
    rosters, wire = latest_api(api_dir, "rosters_gw*.json"), latest_api(api_dir, "wire_status_*.json")
    if rosters is None or wire is None:
        return None
    base = json.loads(rosters.read_text(encoding="utf-8"))["rosters"]
    export = latest_api(players_dir, "players_*.csv") if players_dir.is_dir() else None
    if export is not None and _file_date(export) >= _file_date(wire):
        snap = wire_snapshot_from_players(load_players_export(export), base)
        return {**snap, "rosters_file": rosters.name, "wire_file": export.name}
    return {
        "rosters": base,
        "ww": set(json.loads(wire.read_text(encoding="utf-8"))["ww"]),
        "ww_clear": {},
        "rosters_file": rosters.name,
        "wire_file": wire.name,
    }


def load_final_rosters(api_dir: Path = API_DIR) -> dict[int, Row]:
    """{gameweek: who was on each roster when it locked}, from Fantrax's final record (final_rosters_gwN_*.json, the
    newest pull of each week), in the shape load_wire_snapshot gives, with no waiver wire."""
    out: dict[int, Row] = {}
    for path in sorted(api_dir.glob("final_rosters_gw*.json")):  # dated names: the newest of a week sorts last
        m = re.match(r"final_rosters_gw(\d+)_", path.name)
        if m:
            rosters = json.loads(path.read_text(encoding="utf-8"))["rosters"]
            out[int(m.group(1))] = {
                "rosters": rosters,
                "ww": set(),
                "ww_clear": {},
                "rosters_file": path.name,
                "wire_file": path.name,
            }
    return out


def load_past_matchups(raw: Path = RAW, current: str = RAW_SEASON.name) -> dict[str, dict[GwLabel, list[Matchup]]]:
    """{season: {GWn: matchup rows}} for every past season saved as Fantrax's getMatchupScores responses
    (data/raw/<season>/api/matchups_gw<n>.json, pulled with that season's league id, or the daily pulls' final record of
    the week, final_matchups_gw<n>_<date>.json, which has the last word), each team named as it was that season. The
    current season's own folder is left out: its weeks come from the season state."""
    out: dict[str, dict[GwLabel, list[Matchup]]] = {}
    plain, final = raw.glob("*/api/matchups_gw*.json"), raw.glob("*/api/final_matchups_gw*.json")
    for path in [*sorted(plain), *sorted(final)]:  # dated names: the newest record of a week comes last
        season, m = path.parent.parent.name, re.fullmatch(r"(?:final_)?matchups_gw(\d+)(?:_[\d-]+)?\.json", path.name)
        if season == current or not m:
            continue
        raw_week = json.loads(path.read_text(encoding="utf-8"))
        sides = [side for g in raw_week.get("matchups", []) for side in (g["away"], g["home"])]
        names = {side["teamId"]: side["teamName"].replace("\u2019", "'") for side in sides if side.get("teamName")}
        label = gameweek.label(int(m.group(1)))
        if rows := fantrax_api.parse_api_matchups(raw_week, label, names):  # a pull taken mid-week may name nobody
            out.setdefault(season, {})[label] = rows
    return {s: dict(sorted(w.items(), key=lambda kv: int(kv[0][2:]))) for s, w in out.items()}


def load_historical_claims(fname: str) -> list[dict[str, str]]:
    """The raw rows of a past season's claims export; [] if the file is absent."""
    path = REFERENCE / fname
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_auction_spend(lg: League, rosters_csv_path: Path = START_ROSTERS) -> dict[Manager, float]:
    """Total each manager bid at the live auction: a draft-day fact that does not change when a pick is later
    dropped (the money is gone either way)."""
    spend: dict[Manager, float] = {}
    with open(rosters_csv_path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            mgr = canon_mgr(r.get("CurrentTeam"), lg)
            if mgr:
                spend[mgr] = spend.get(mgr, 0.0) + to_float(r.get("Bid"), 0.0)
    return spend


def load_live_fixtures_table() -> pd.DataFrame:
    """The pre-season export of every player with his GW1 opponent (players_<code>_live.csv)."""
    return pd.read_csv(START_PLAYERS)


def past_seasons(folder: Path = REFERENCE, current: str = CODE) -> dict[str, str]:
    """{season: its code} for every finished season with a players file (players_2526.csv), oldest first."""
    codes = sorted(
        m.group(1) for f in folder.glob("players_*.csv") if (m := re.fullmatch(r"players_(\d{4})\.csv", f.name))
    )
    return {season_name.named(c): c for c in codes if c < current}


def stat_seasons(folder: Path = PAST_STATS, current: str = CODE) -> dict[str, str]:
    """{season: its code} for every finished season with a stats export (outfield_2324.csv), oldest first. They go
    back past the league's first auction, so nothing about auctions may read them: that is what `past_seasons` is for
    (docs/adr/0019)."""
    codes = sorted(m.group(1) for f in folder.glob("outfield_*.csv") if (m := re.search(r"_(\d{4})\.csv$", f.name)))
    return {season_name.named(c): c for c in codes if c < current}


def load_results(path: Path = REFERENCE / "premier_results.csv") -> dict[str, list[Row]]:
    """{season: its Premier League games in the order played}, {home, away, hg, ag, neutral}; empty without the file."""
    out: dict[str, list[Row]] = {}
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                score = {"hg": int(r["home_goals"]), "ag": int(r["away_goals"])}
                out.setdefault(r["season"], []).append(
                    {"home": r["home"], "away": r["away"], "neutral": False, **score}
                )
    return out


def past_lines() -> list[dict[str, Row]]:
    """Every finished season with a players file as `load_season_lines` has it, last season's first."""
    return [load_season_lines(code) for code in list(past_seasons().values())[::-1]]


def load_season_lines(code: str, folder: Path = PAST_STATS) -> dict[str, Row]:
    """A past season (`2425`, `2526`) as {pid: {pts, gp, pos}}: each player's season points under this season's
    scoring rules, games played and primary position, from the outfield and goalkeeper exports. Empty without them."""
    out: dict[str, Row] = {}
    for kind in ("outfield", "gk"):
        path = folder / f"{kind}_{code}.csv"
        if not path.exists():
            continue
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[r["ID"].strip("*")] = {
                    "pts": to_float(r.get("FPts"), 0.0),
                    "gp": to_float(r.get("GP"), 0.0),
                    "pos": (r.get("Position") or "M")[:1],
                }
    return out


def load_season_categories(code: str, folder: Path = PAST_STATS) -> dict[str, Row]:
    """A past season's outfielders (`2425`, `2526`) as {pid: {pos, gp, pts, <every scoring category's total>}}, under
    this season's scoring rules, from the outfield export. Empty without it."""
    path = folder / f"outfield_{code}.csv"
    if not path.exists():
        return {}
    skip = {"ID", "Player", "Team", "Position", "RkOv", "Status", "Opponent", "FPts", "FP/G", "Ros", "+/-", "GP"}
    with open(path, encoding="utf-8") as f:
        return {
            r["ID"].strip("*"): {
                "pos": (r.get("Position") or "M")[:1],
                "gp": to_float(r.get("GP"), 0.0),
                "pts": to_float(r.get("FPts"), 0.0),
                **{k: to_float(v, 0.0) for k, v in r.items() if k not in skip},
            }
            for r in csv.DictReader(f)
        }


def load_drafts(lg: League, path: Path | None = None) -> list[Row]:
    """Every auction pick on file (the newest drafts_<from>_<to>.csv): {season, pick, manager, pid, name, pos, club,
    bid}; empty without the file."""
    path = path or max(REFERENCE.glob("drafts_*.csv"), default=None)
    if path is None:
        return []
    with open(path, encoding="utf-8") as f:
        return [
            {
                "season": r["Season"],
                "pick": int(r["Pick"]),
                "manager": canon_mgr(r["Fantasy Team"], lg),
                "pid": r["PlayerID"],
                "name": r["Player"],
                "pos": (r["Pos"] or "")[:1],
                "club": r["Team"],
                "bid": to_float(r["Bid"], 0.0),
            }
            for r in csv.DictReader(f)
        ]


def load_season_players(code: str, folder: Path = REFERENCE) -> dict[str, tuple[str, float]] | None:
    """{pid: (position, final season points)} for a past season (`2425`, `2526`) as that season scored it, or None
    without its players file."""
    path = folder / f"players_{code}.csv"
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return {
            r["PlayerID"]: ((r.get("Position") or "M")[:1], to_float(r.get("FPts"), 0.0)) for r in csv.DictReader(f)
        }


def load_season_everybody(code: str, folder: Path = REFERENCE, stats: Path = PAST_STATS) -> dict[str, Row]:
    """`load_season_lines` with the players who have left the league since, whom the stats exports no longer list: their
    points come from that season's players file, and their games are the points over the points a game. Without them a
    past draft looks better than it was, since the ones who left had mostly done worse."""
    lines = load_season_lines(code, stats)
    path = folder / f"players_{code}.csv"
    if not lines or not path.exists():
        return lines
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            pts, rate = to_float(r.get("FPts"), 0.0), to_float(r.get("FP/G"), 0.0)
            gone = {"pts": pts, "gp": float(round(pts / rate)) if rate else 0.0, "pos": (r.get("Position") or "M")[:1]}
            lines.setdefault(r["PlayerID"], gone)
    return lines


def load_season_names(code: str) -> dict[str, str]:
    """{pid: his name as Fantrax shows it} in a past season (`2425`, `2526`); the draft files spell names in full."""
    path = REFERENCE / f"players_{code}.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return {r["PlayerID"]: r["Player"] for r in csv.DictReader(f)}


def load_season_people(code: str, folder: Path = REFERENCE, stats: Path = PAST_STATS) -> dict[str, Row]:
    """`load_season_everybody` with each player's `name` and `club`. The clubs of the season's own players file stand
    over those of the stats exports, which name the club a player had on the day of the export."""
    who: dict[str, dict[str, str]] = {}
    files = [stats / f"{kind}_{code}.csv" for kind in ("outfield", "gk")] + [folder / f"players_{code}.csv"]
    for path in (f for f in files if f.exists()):
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                who[r["ID"].strip("*")] = {"name": r["Player"], "club": r["Team"]}
    return {pid: {**line, **who[pid]} for pid, line in load_season_everybody(code, folder, stats).items()}


def load_season_scorers(code: str) -> dict[str, Row]:
    """{pid: {name, club, pos, pts}} for everybody in a past season (`2425`, `2526`): the last club he had in it, and
    the first position."""
    path = REFERENCE / f"players_{code}.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return {
            r["PlayerID"]: {
                "name": r["Player"],
                "club": r["Team"].split("/")[-1],
                "pos": r["Position"][:1],
                "pts": to_float(r["FPts"], 0.0),
            }
            for r in csv.DictReader(f)
        }


def load_season_owners(code: str, lg: League) -> dict[str, str]:
    """{pid: the manager who owned him when a past season (`2425`, `2526`) ended}; free players are left out."""
    path = REFERENCE / f"players_{code}.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return {
            r["PlayerID"]: lg.status_codes[r["Status"]] for r in csv.DictReader(f) if r["Status"] in lg.status_codes
        }


def load_season_clubs(code: str) -> dict[str, str]:
    """{player's name: his club} in a past season (`2425`, `2526`), as the claims exports name them; empty without
    its players file."""
    path = REFERENCE / f"players_{code}.csv"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return {r["Player"]: r["Team"] for r in csv.DictReader(f)}
