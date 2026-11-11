"""kbp command line: `kbp ingest GW10`, `kbp build`, `kbp release`, `kbp check`.

The command bodies import their heavy dependencies (pandas, the analytics, playwright) when they run, so
`kbp --help` and argument errors answer at once. This is the one module where that is deliberate."""

import argparse
import logging
import sys
from collections.abc import Sequence

from kbp import gameweek, league
from kbp.paths import RAW_SEASON, STATE_PATH


def cmd_ingest(args: argparse.Namespace) -> int:
    """Fold one gameweek's raw exports from data/raw/2026-27/gwNN/ (and the API pulls) into the state."""
    from kbp import replay, weekly

    n = gameweek.number(args.gw)
    if n is None:
        sys.exit(f"not a gameweek: {args.gw!r}")
    label, d = gameweek.label(n), RAW_SEASON / f"gw{n:02d}"
    if not d.is_dir():
        sys.exit(
            f"No raw exports for {label}: put them in {d} first (outfield.csv, goalkeepers.csv, claims_cumulative.csv, "
            f"standings_detailed.csv, standings.csv, trades_cumulative.csv)."
        )

    inputs = replay.week_inputs(n, league.LEAGUE.team_ids)
    print(f"{label}: ingesting {inputs.provided()} from {d}")
    if args.dry_run:
        return 0
    state, _ = weekly.run_weekly_update(label, inputs)
    print(f"state now through {state['meta']['weeks_loaded'][-1]}, elapsed_gw={state['meta']['elapsed_gw']}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Rebuild the state from data/raw alone and compare it with the live state."""
    from kbp import replay
    from kbp.ingest.state_io import load_state

    result = replay.replay(league.LEAGUE, through=args.through)
    print(f"replayed {len(result.replayed)} week(s): {', '.join(result.replayed) or 'none'}")
    if result.stopped_at:
        print(f"stopped at {result.stopped_at}: {result.reason}")
    live = load_state(json_path=STATE_PATH)
    diffs = replay.compare(result.state, live, result.replayed)
    print(f"{len(diffs)} difference(s) from the live state in the replayed weeks")
    for d in diffs[:40]:
        print(f"  {d}")
    if result.rebuilt_lineups:
        print(
            "lineups taken from the lineup log (managers per week): "
            + ", ".join(f"{k} {len(v)}" for k, v in result.rebuilt_lineups.items())
        )
    if result.lineup_gaps:
        print(f"weeks still missing a manager's lineup: {', '.join(result.lineup_gaps)}")
    agreement = replay.lineup_agreement(result.state, live, result.replayed)
    print("starters that differ from the stored XI: " + ", ".join(f"{k} {v}" for k, v in agreement.items()))
    return 1 if diffs and args.strict else 0


def cmd_lineups(args: argparse.Namespace) -> int:
    """Replace stored lineups that miss the official scores with ones rebuilt from the lineup log (dry run unless --apply)."""
    from kbp import replay
    from kbp.ingest.state_io import load_state, save_state

    state = load_state(json_path=STATE_PATH)
    fix = replay.improve_lineups(state, league.LEAGUE)
    print("mean gap between each lineup's points and the official score (before -> after):")
    for label, before in fix.before.items():
        print(
            f"  {label}: {before:5.2f} -> {fix.after.get(label, before):5.2f}  ({len(fix.adopted.get(label, []))} manager(s) changed)"
        )
    if fix.missing:
        print(f"weeks still missing a manager's lineup: {', '.join(fix.missing)}")
    if args.apply and fix.adopted:
        save_state(state, STATE_PATH)
        print(f"saved {STATE_PATH.name}")
    elif fix.adopted:
        print("dry run: nothing saved (use --apply)")
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    """Upgrade the stored state file to the current schema version (the previous copy is kept as .prev)."""
    import json

    from kbp.ingest.schema import SCHEMA_VERSION
    from kbp.ingest.state_io import load_state, save_state

    on_disk = json.loads(STATE_PATH.read_text())["meta"].get("schema_version", 1)
    if on_disk == SCHEMA_VERSION:
        print(f"{STATE_PATH.name} is already schema v{SCHEMA_VERSION}")
        return 0
    save_state(load_state(json_path=STATE_PATH), STATE_PATH)
    print(f"{STATE_PATH.name}: schema v{on_disk} -> v{SCHEMA_VERSION}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    from kbp import build

    return 0 if build.run(force=args.force, verify_browser=not args.no_verify, tests=not args.no_tests) else 1


def cmd_release(args: argparse.Namespace) -> int:
    from kbp import build

    return 0 if build.release() else 1


def cmd_check(args: argparse.Namespace) -> int:
    from kbp.ingest.state_io import load_state

    state = load_state(json_path=STATE_PATH)
    print(
        f"state OK (schema v{state['meta']['schema_version']}): through GW{state['meta']['elapsed_gw']}, "
        f"{len(state['claim_pairs'])} claim pairs"
    )
    from kbp import invariants

    bad = 0
    for name, problems in invariants.run_all(state, league.LEAGUE).items():
        print(f"  {'ok  ' if not problems else 'FAIL'} {name}")
        for p in problems[:5]:
            print(f"       {p}")
        bad += bool(problems)
    return 1 if bad else 0


def main(argv: Sequence[str] | None = None) -> None:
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
    p = sub.add_parser("replay", help="rebuild the state from data/raw and compare it with the live state")
    p.add_argument("--through", type=int, help="last gameweek number to replay")
    p.add_argument("--strict", action="store_true", help="exit 1 if anything differs")
    p.set_defaults(fn=cmd_replay)
    p = sub.add_parser("lineups", help="correct stored lineups from the lineup-change log")
    p.add_argument("--apply", action="store_true", help="save the corrected lineups to the live state")
    p.set_defaults(fn=cmd_lineups)
    p = sub.add_parser("migrate", help="upgrade the stored state file to the current schema version")
    p.set_defaults(fn=cmd_migrate)
    p = sub.add_parser("release", help="build the publishable page; refuses unless everything is committed")
    p.set_defaults(fn=cmd_release)
    p = sub.add_parser("check", help="validate the season state")
    p.set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
