"""kbp command line: `kbp ingest GW10`, `kbp build`, `kbp release`, `kbp check`."""

import argparse
import json
import re
import sys
from pathlib import Path

from kbp import gameweek
from kbp.paths import API_DIR, RAW_SEASON, STATE_PATH


def _latest(pattern):
    fs = sorted(API_DIR.glob(pattern), key=lambda f: [int(x) for x in re.findall(r"\d+", f.name)])
    return fs[-1] if fs else None


def cmd_ingest(args):
    """Fold one gameweek's raw exports from data/raw/2026-27/gwNN/ (and the API pulls) into the state."""
    from kbp import weekly
    from kbp.ingest import fantrax_api as fx

    n = gameweek.number(args.gw)
    label, d = gameweek.label(n), RAW_SEASON / f"gw{n:02d}"
    if not d.is_dir():
        sys.exit(
            f"No raw exports for {label}: put them in {d} first (outfield.csv, goalkeepers.csv, claims_cumulative.csv, "
            f"standings_detailed.csv, standings.csv, trades_cumulative.csv)."
        )

    def pick(*names):
        return next((d / x for x in names if (d / x).exists()), None)

    detailed, plain = pick("standings_detailed.csv"), pick("standings.csv")
    kwargs = {
        "of_csv_path": pick("outfield.csv"),
        "gk_csv_path": pick("goalkeepers.csv"),
        "claims_csv_path": pick("claims_cumulative.csv", "claims.csv"),
        "trades_csv_path": pick("trades_cumulative.csv", "trades.csv"),
        "standings_csv_path": detailed or plain,
        "matchups_csv_path": plain if detailed else None,
    }
    mf, rf = _latest(f"matchups_gw{n}*.json"), _latest(f"rosters_gw{n}*.json")
    if mf:
        kwargs["api_matchup_rows"] = fx.parse_api_matchups(json.loads(Path(mf).read_text()), label)
    if rf:
        kwargs["api_rosters"] = fx.parse_api_team_rosters(json.loads(Path(rf).read_text()))
    kwargs = {k: (str(v) if hasattr(v, "exists") else v) for k, v in kwargs.items() if v is not None}
    print(f"{label}: ingesting {sorted(k for k in kwargs)} from {d}")
    if args.dry_run:
        return 0
    state, _ = weekly.run_weekly_update(label, **kwargs)
    print(f"state now through {state['meta']['weeks_loaded'][-1]}, elapsed_gw={state['meta']['elapsed_gw']}")
    return 0


def cmd_build(args):
    from kbp import build

    return 0 if build.run(force=args.force, verify_browser=not args.no_verify, tests=not args.no_tests) else 1


def cmd_release(args):
    from kbp import build

    return 0 if build.release() else 1


def cmd_check(args):
    from kbp.ingest.state_io import load_state

    state = load_state(json_path=STATE_PATH)
    print(f"state OK: through GW{state['meta']['elapsed_gw']}, {len(state['claim_pairs'])} claim pairs")
    from kbp import invariants

    bad = 0
    for name, problems in invariants.run_all(state).items():
        print(f"  {'ok  ' if not problems else 'FAIL'} {name}")
        for p in problems[:5]:
            print(f"       {p}")
        bad += bool(problems)
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kbp")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest", help="fold a gameweek from data/raw into the state")
    p.add_argument("gw", help="e.g. GW10")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_ingest)
    p = sub.add_parser("build", help="build what is out of date, then guard and browser-check")
    p.add_argument("--force", action="store_true")
    p.add_argument("--no-verify", action="store_true")
    p.add_argument("--no-tests", action="store_true", help="skip pytest")
    p.set_defaults(fn=cmd_build)
    p = sub.add_parser("release", help="build the publishable page; refuses unless everything is committed")
    p.set_defaults(fn=cmd_release)
    p = sub.add_parser("check", help="validate the season state")
    p.set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
