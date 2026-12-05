"""Freeze the inputs the tests run on: `python tests/make_fixture.py gw9`.
Writes tests/fixtures/<name>.tar.gz from the live tree. Re-freeze deliberately (and re-approve the
golden files with KBP_UPDATE_GOLDEN=1) when you want the tests to track a newer gameweek."""

import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    *[f"config/{p.name}" for p in (ROOT / "config").iterdir() if p.is_file()],
    "data/state/live-season-state.json",
    "data/raw/2026-27/current_rosters_v2.csv",
    "data/raw/2026-27/free_agent_pool_2627.csv",
    "data/raw/2026-27/players_2627_live.csv",
    "data/reference/fair_value_v3_full.csv",
    "data/reference/manager_txn_summary.csv",
    "data/reference/manager_profiles_v2.json",
    "data/reference/projections_2627_v2.csv",
    "data/reference/stats_2627/outfield_2526.csv",
    "data/reference/stats_2627/gk_2526.csv",
    "data/reference/claims_2425.csv",
    "data/reference/claims_2526.csv",
    "data/reference/players_2425.csv",
    "data/reference/players_2526.csv",
    "data/reference/drafts_2024_2027.csv",
    *[
        f"data/raw/2026-27/gw09/{n}.csv"
        for n in (
            "outfield",
            "goalkeepers",
            "claims_cumulative",
            "standings",
            "standings_detailed",
            "trades_cumulative",
        )
    ],
    *[
        f"data/raw/2026-27/api/{n}"
        for n in (
            "getStandings_2026-09-05.json",
            "getMatchupScores_period2_2026-09-05.json",
            "getDraftResults_2026-09-05.json",
            "matchups_gw8_2026-10-25.json",
        )
    ],
    "data/raw/2026-27/api/rosters_gw10_2026-11-03.json",
    "data/raw/2026-27/api/wire_status_2026-11-03.json",
]

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "gw9"
    out = ROOT / "tests" / "fixtures" / f"{name}.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        for f in FILES:
            tar.add(ROOT / f, arcname=f)
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KB, {len(FILES)} files)")
