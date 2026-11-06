"""Small CSV loaders for the weekly side inputs (manager transaction summary, free-agent pool)."""

import csv
import json
from pathlib import Path
from typing import Any

from kbp.ingest import fantrax_api
from kbp.ingest.fantrax_api import TeamIds
from kbp.paths import API_DIR, RAW_SEASON, REFERENCE
from kbp.records import DraftPick


def load_mgr_txn(path: Path = REFERENCE / "manager_txn_summary.csv") -> dict[str, dict[str, float | None]]:
    out: dict[str, dict[str, float | None]] = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        first_key = (reader.fieldnames or [""])[0]  # blank header holding the manager name
        for r in reader:
            out[r[first_key]] = {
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
