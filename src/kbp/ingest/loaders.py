"""Small CSV loaders for the weekly side inputs (manager transaction summary, free-agent pool)."""

import csv

from kbp.paths import RAW_SEASON, REFERENCE


def load_mgr_txn(path=REFERENCE / "manager_txn_summary.csv"):
    out = {}
    with open(path) as f:
        reader = csv.DictReader(f)
        first_key = reader.fieldnames[0]  # blank header holding the manager name
        for r in reader:
            out[r[first_key]] = {
                "waiverMoves": float(r["waiver_moves"]) if r.get("waiver_moves") not in (None, "") else None,
                "trades": float(r["trades"]) if r.get("trades") not in (None, "") else None,
            }
    return out


def load_free_agents(path=RAW_SEASON / "free_agent_pool_2627.csv"):
    with open(path) as f:
        return list(csv.DictReader(f))
