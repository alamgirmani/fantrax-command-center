"""Everything the analytics read from disk besides the season state: reference tables, past-season exports,
API pulls and the scoring rulebook. Analytics modules are pure functions of what these return (a test
enforces that), so a missing or malformed file is handled here, once."""

import csv
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

import pandas as pd

from kbp.ingest import fantrax_api
from kbp.ingest.csv_parsers import canon_mgr, norm_name, to_float
from kbp.ingest.fantrax_api import TeamIds
from kbp.paths import API_DIR, RAW_SEASON, REFERENCE, SCORING_RULES
from kbp.records import DraftPick, Manager, Row


def load_mgr_txn(path: Path = REFERENCE / "manager_txn_summary.csv") -> dict[Manager, dict[str, float | None]]:
    out: dict[Manager, dict[str, float | None]] = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        first_key = (reader.fieldnames or [""])[0]  # blank header holding the manager name
        for r in reader:
            out[Manager(r[first_key])] = {
                "waiverMoves": float(r["waiver_moves"]) if r.get("waiver_moves") not in (None, "") else None,
                "trades": float(r["trades"]) if r.get("trades") not in (None, "") else None,
            }
    return out


def load_free_agents(path: Path = RAW_SEASON / "free_agent_pool_2627.csv") -> list[dict[str, Any]]:
    with open(path) as f:
        return list(csv.DictReader(f))


def load_draft_picks(team_ids: TeamIds, path: Path = API_DIR / "getDraftResults_2026-09-05.json") -> list[DraftPick]:
    """Fantrax's own record of the auction: [{pick, manager, bid, playerId}] in pick order. Empty if not pulled."""
    if not path.exists():
        return []
    return fantrax_api.parse_api_draft_results(json.loads(path.read_text()), team_ids)


@cache
def load_scoring_rules() -> dict[str, Any]:
    """The league's scoring rulebook (pulled from Fantrax's getLeagueInfo): {"OF": {pos: {cat: pts}}, "GK": ...}."""
    return json.loads(Path(SCORING_RULES).read_text())


def load_manager_profiles() -> dict[Manager, Row]:
    """Each manager's pre-season archetype profile, by manager name."""
    return json.loads((REFERENCE / "manager_profiles_v2.json").read_text())


def latest_api(api_dir: str | Path, pattern: str) -> Path | None:
    """The most recently dated API pull matching the pattern (highest numbers in the file name), or None."""
    files = sorted(Path(api_dir).glob(pattern), key=lambda f: [int(x) for x in re.findall(r"\d+", f.name)])
    return files[-1] if files else None


def load_wire_snapshot(api_dir: Path = API_DIR) -> Row | None:
    """The newest roster lock and waiver-wire pull: {rosters, ww, rosters_file, wire_file}, or None until both exist."""
    rosters, wire = latest_api(api_dir, "rosters_gw*.json"), latest_api(api_dir, "wire_status_*.json")
    if rosters is None or wire is None:
        return None
    return {
        "rosters": json.loads(rosters.read_text())["rosters"],
        "ww": set(json.loads(wire.read_text())["ww"]),
        "rosters_file": rosters.name,
        "wire_file": wire.name,
    }


def player_key(name: str | None) -> str:
    """Aggressive diacritic- and punctuation-insensitive name key, for joining exports that share only names."""
    return re.sub(r"[^a-z]", "", norm_name(name))


def load_historical_season_fpts(fname: str) -> dict[str, float]:
    """{player_key: season-total FPts} from a players_20XX.csv end-of-season export; {} if the file is absent."""
    path = REFERENCE / fname
    out: dict[str, float] = {}
    if not path.exists():
        return out
    with open(path) as f:
        for r in csv.DictReader(f):
            fp = to_float(r.get("FPts"), None)
            if fp is not None:
                out[player_key(r.get("Player"))] = fp
    return out


def load_historical_claims(fname: str) -> list[dict[str, str]]:
    """The raw rows of a past season's claims export; [] if the file is absent."""
    path = REFERENCE / fname
    if not path.exists():
        return []
    with open(path) as f:
        return list(csv.DictReader(f))


def load_auction_history() -> tuple[dict[str, dict[str, float | None]], dict[str, dict[str, float | None]]]:
    """(season FPts, auction price) by PlayerID for the 2024-25 and 2025-26 seasons, from the pre-season history
    exports; either is {} if its file is absent."""

    def read(fname: str, prefix: str) -> dict[str, dict[str, float | None]]:
        path = REFERENCE / fname
        if not path.exists():
            return {}
        with open(path) as f:
            return {
                r["PlayerID"]: {
                    "2024-25": to_float(r.get(f"{prefix}_2425"), None),
                    "2025-26": to_float(r.get(f"{prefix}_2526"), None),
                }
                for r in csv.DictReader(f)
            }

    return read("draft26_with_history.csv", "FPts"), read("fair_value_with_history.csv", "bid")


def load_auction_spend(rosters_csv_path: Path = RAW_SEASON / "current_rosters_v2.csv") -> dict[Manager, float]:
    """Total each manager bid at the live auction: a draft-day fact that does not change when a pick is later
    dropped (the money is gone either way)."""
    spend: dict[Manager, float] = {}
    with open(rosters_csv_path) as f:
        for r in csv.DictReader(f):
            mgr = canon_mgr(r.get("CurrentTeam"))
            if mgr:
                spend[mgr] = spend.get(mgr, 0.0) + to_float(r.get("Bid"), 0.0)
    return spend


def load_live_fixtures_table() -> pd.DataFrame:
    """The pre-season export of every player with his GW1 opponent (players_2627_live.csv)."""
    return pd.read_csv(RAW_SEASON / "players_2627_live.csv")


def load_projections() -> pd.DataFrame:
    """Pre-season per-player projections (projections_2627_v2.csv), including the club's projected rank."""
    return pd.read_csv(REFERENCE / "projections_2627_v2.csv")


def load_prior_season_stats() -> pd.DataFrame:
    """Last season's outfield and goalkeeper totals, indexed by player id (stars stripped)."""
    prev = pd.concat(
        [
            pd.read_csv(REFERENCE / "stats_2627" / "outfield_2526.csv"),
            pd.read_csv(REFERENCE / "stats_2627" / "gk_2526.csv"),
        ]
    )
    prev["pid"] = prev["ID"].str.strip("*")
    return prev.set_index("pid")
