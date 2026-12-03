"""Fail the nightly mutation job when too few mutants are killed.

Run after `mutmut run`. Reads the summary `mutmut export-cicd-stats` writes and compares the share of *tested*
mutants that the suite killed against a floor. Mutants no test reaches ("no_tests") are reported but not counted
against the ratio: they sit in functions the selected tests do not cover, and coverage already guards that.

    python tests/mutation_gate.py [--floor 0.90]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

FLOOR = 0.90
STATS = Path("mutants/mutmut-cicd-stats.json")


def kill_ratio(stats: dict[str, int]) -> float:
    """killed / (killed + survived + timeout + suspicious): the share of tested mutants the suite caught."""
    tested = sum(stats.get(k, 0) for k in ("killed", "survived", "timeout", "suspicious"))
    return stats.get("killed", 0) / tested if tested else 1.0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--floor", type=float, default=FLOOR)
    ap.add_argument("--stats", type=Path, default=STATS)
    args = ap.parse_args(argv)
    subprocess.run(["mutmut", "export-cicd-stats"], check=True)
    stats = json.loads(args.stats.read_text(encoding="utf-8"))
    ratio = kill_ratio(stats)
    print(
        f"mutants: {stats.get('total', 0)} total, {stats.get('killed', 0)} killed, "
        f"{stats.get('survived', 0)} survived, {stats.get('no_tests', 0)} with no test; kill ratio {ratio:.1%}"
    )
    if ratio < args.floor:
        print(f"FAIL: kill ratio below the {args.floor:.0%} floor", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
