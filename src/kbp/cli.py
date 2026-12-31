"""kbp command line: `kbp ingest GW10`, `kbp build`, `kbp release`, `kbp check`.

The command bodies import their heavy dependencies (pandas, the analytics, playwright) when they run, so
`kbp --help` and argument errors answer at once. This is the one module where that is deliberate."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from kbp import gameweek, league
from kbp.paths import RAW_SEASON, STATE_PATH


def cmd_ingest(args: argparse.Namespace) -> int:
    """Fold one gameweek's raw exports from data/raw/<season>/gwNN/ (and the API pulls) into the state."""
    from kbp import replay, weekly
    from kbp.ingest import export_checks

    n = gameweek.number(args.gw)
    if n is None:
        sys.exit(f"not a gameweek: {args.gw!r}")
    label, d = gameweek.label(n), RAW_SEASON / f"gw{n:02d}"
    if not d.is_dir():
        sys.exit(
            f"No raw exports for {label}: put them in {d} first (outfield.csv, goalkeepers.csv, claims_cumulative.csv, "
            f"standings_detailed.csv, standings.csv, trades_cumulative.csv)."
        )

    inputs = replay.week_inputs(n, league.LEAGUE)
    print(f"{label}: ingesting {inputs.provided()} from {d}")
    if args.dry_run:
        return 0
    try:
        state, _ = weekly.run_weekly_update(label, inputs)
    except (weekly.GapError, export_checks.ExportError) as e:
        sys.exit(f"nothing ingested: {e}")
    print(f"state now through {state['meta']['weeks_loaded'][-1]}, elapsed_gw={state['meta']['elapsed_gw']}")
    record_forecast()
    return 0


def record_forecast() -> bool:
    """Log every forecast of the coming gameweek (kbp.analytics.scorecard) unless they are logged or it has begun; the
    first forecast for a week counts."""
    from datetime import datetime

    from kbp.analytics import before_lock, scorecard
    from kbp.analytics.season import Season
    from kbp.ingest import forecast_log

    now = datetime.now(before_lock.LEAGUE_TZ)
    week = scorecard.week(Season(), now)
    if week is None:
        print("no forecast logged: the gameweek has begun, or its fixtures, squads or form are not known")
        return False
    if not forecast_log.record({**week, "made_on": now.date().isoformat()}):
        print(f"{week['gw']} forecast already logged; the first one stands")
        return False
    print(f"logged the {week['gw']} forecast ({len(week['games'])} games)")
    return True


def cmd_forecast(_args: argparse.Namespace) -> int:
    """Log the coming gameweek's forecast for every game, to be scored once it is played."""
    record_forecast()
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Rebuild the state from data/raw alone and compare it with the live state."""
    from kbp import replay
    from kbp.ingest.state_io import load_state_or_empty

    result = replay.replay(league.LEAGUE, through=args.through)
    print(f"replayed {len(result.replayed)} week(s): {', '.join(result.replayed) or 'none'}")
    if result.stopped_at:
        print(f"stopped at {result.stopped_at}: {result.reason}")
    live = load_state_or_empty(STATE_PATH)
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
    """Replace stored lineups that miss the official scores with ones rebuilt from the lineup log (dry run unless
    --apply)."""
    from kbp import replay
    from kbp.ingest.state_io import load_state_or_empty, save_state

    state = load_state_or_empty(STATE_PATH)
    fix = replay.improve_lineups(state, league.LEAGUE)
    print("mean gap between each lineup's points and the official score (before -> after):")
    for label, before in fix.before.items():
        after, changed = fix.after.get(label, before), len(fix.adopted.get(label, []))
        print(f"  {label}: {before:5.2f} -> {after:5.2f}  ({changed} manager(s) changed)")
    if fix.missing:
        print(f"weeks still missing a manager's lineup: {', '.join(fix.missing)}")
    if args.apply and fix.adopted:
        save_state(state, STATE_PATH)
        print(f"saved {STATE_PATH.name}")
    elif fix.adopted:
        print("dry run: nothing saved (use --apply)")
    return 0


def cmd_migrate(_args: argparse.Namespace) -> int:
    """Upgrade the stored state file to the current schema version (the previous copy is kept as .prev)."""
    import json

    from kbp.ingest.schema import SCHEMA_VERSION
    from kbp.ingest.state_io import load_state, save_state

    on_disk = json.loads(STATE_PATH.read_text(encoding="utf-8"))["meta"].get("schema_version", 1)
    if on_disk == SCHEMA_VERSION:
        print(f"{STATE_PATH.name} is already schema v{SCHEMA_VERSION}")
        return 0
    save_state(load_state(json_path=STATE_PATH), STATE_PATH)
    print(f"{STATE_PATH.name}: schema v{on_disk} -> v{SCHEMA_VERSION}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    from kbp import build

    return 0 if build.run(force=args.force, verify_browser=not args.no_verify, tests=not args.no_tests) else 1


def cmd_release(_args: argparse.Namespace) -> int:
    from kbp import build

    return 0 if build.release() else 1


def cmd_pull_rosters(args: argparse.Namespace) -> int:
    """Pull from Fantrax, then (unless --no-build) log the coming week's forecast and run the full build: every
    pull rebuilds the command center: new or corrected weeks are folded, changed cards rebuilt."""
    from kbp.ingest import roster_pull

    lg = league.LEAGUE
    if not lg.fantrax_id:
        print("no fantrax_league_id in config/league.yaml")
        return 1
    if not os.environ.get(roster_pull.API_KEY_ENV, "").strip():
        print(f"{roster_pull.API_KEY_ENV} is not set: Fantrax's API needs the league's key on every call")
        return 1
    if args.live:
        return _live_only(args)
    saved, found = _pull_day(args.final)
    for p in found:
        print(f"  {p}")
    for path in saved:
        print(f"saved {path.name}")
    if not saved and not found:
        print("nothing new: the finished week's record is unchanged since the last pull")
    built = _rebuild_after_pull(args)  # also after a problem: whatever was saved is new data
    return 1 if found or not built else 0


def _pull_day(final: int | None) -> tuple[list[Path], list[str]]:
    """The day's pulls, or only finished gameweek `final`'s: (files saved, problems)."""
    from kbp.ingest import roster_pull
    from kbp.paths import API_DIR

    lg, day = league.LEAGUE, date.today()
    if final:
        return roster_pull.reported(lambda: roster_pull.pull_final(lg.fantrax_id, lg.team_ids, API_DIR, day, final))
    saved, found = roster_pull.daily(lg.fantrax_id, lg.team_ids, API_DIR, day)
    return saved + _pull_live(API_DIR) + _pull_drafted(API_DIR, day), found


def _live_only(args: argparse.Namespace) -> int:
    """The gameweek being played, and a rebuild when something in it is new."""
    from kbp.paths import API_DIR

    saved = _pull_live(API_DIR)
    print("\n".join(f"saved {path.name}" for path in saved) or "nothing new in the gameweek being played")
    return 0 if not saved or _rebuild_after_pull(args) else 1


def _pull_live(api_dir: Path) -> list[Path]:
    """The lineups and scores of the gameweek being played. The next pull has them too, so a failure is only said."""
    from datetime import UTC, datetime

    from kbp.ingest import loaders, roster_pull

    lg, now = league.LEAGUE, datetime.now(UTC)
    gw = loaders.gameweek_on(now.date(), api_dir)
    if gw is None:
        return []
    saved, missed = roster_pull.reported(lambda: roster_pull.pull_live(lg.fantrax_id, lg.team_ids, api_dir, now, gw))
    for p in missed:
        print(f"  live scores not saved: {p}")
    return saved


def _pull_drafted(api_dir: Path, day: date) -> list[Path]:
    """The draft positions of the day. Nothing depends on them, so a pull stands without: it only says so."""
    from kbp.ingest import roster_pull

    saved, missed = roster_pull.reported(lambda: roster_pull.pull_drafted(api_dir, day))
    for p in missed:
        print(f"  draft positions not saved: {p}")
    return saved


def _rebuild_after_pull(args: argparse.Namespace) -> bool:
    """Every pull rebuilds the command center: log the coming week's forecast, then build (new weeks folded,
    changed cards rebuilt)."""
    from kbp import build

    if args.no_build:
        return True
    record_forecast()
    return build.run(verify_browser=not args.no_verify, tests=not args.no_tests)


def _wrote(paths: list[Path]) -> int:
    for path in paths:
        print(f"wrote {path}")
    return 0


def cmd_auction_report(args: argparse.Namespace) -> int:
    """The report on every squad once the auction is over: from Fantrax, or from pulls saved earlier."""
    from kbp import post_auction
    from kbp.analytics.season import Season
    from kbp.ingest import roster_pull

    try:
        if args.season and args.season != league.LEAGUE.season and not (args.league or args.draft):
            written = post_auction.write(post_auction.on_file(args.season, Season()))
            return _wrote([*written, post_auction.print_pdf(written[0])])
        if args.draft:
            pulls = post_auction.saved(args.draft), post_auction.saved(args.info) if args.info else {}
            signings = {}
        else:
            pulls = post_auction.fetch(args.league or league.LEAGUE.fantrax_id)
            signings = post_auction.fetch_players()
            print(post_auction.read_from(signings, pulls[0]))
        written = post_auction.write(post_auction.report(*pulls, Season(), signings, args.season))
    except (post_auction.NotReadyError, roster_pull.MissingApiKeyError, roster_pull.FantraxRequestError) as e:
        print(f"no report: {e}")
        return 1
    return _wrote([*written, post_auction.print_pdf(written[0])])


def cmd_check(_args: argparse.Namespace) -> int:
    from kbp.ingest.state_io import load_state_or_empty

    state = load_state_or_empty(STATE_PATH)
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
    p = sub.add_parser("build", help="fold new weeks, rebuild changed cards, then guard and browser-check")
    p.add_argument(
        "--force",
        action="store_true",
        help="ignore checkpoints and stamps: rerun the tests, fold from GW1, rebuild every card",
    )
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
    p = sub.add_parser("forecast", help="log the coming gameweek's forecasts, to be scored once it is played")
    p.set_defaults(fn=cmd_forecast)
    p = sub.add_parser(
        "pull-rosters",
        help="save today's lineups, the finished gameweek's final record and the waiver wire from Fantrax's public "
        "API, then rebuild everything",
    )
    p.add_argument("--final", type=int, metavar="N", help="only pull gameweek N's final lineups and scores")
    p.add_argument("--live", action="store_true", help="only pull the lineups and scores of the gameweek being played")
    p.add_argument("--no-build", action="store_true", help="pull only; skip the forecast and the full build")
    p.add_argument("--no-verify", action="store_true", help="skip the browser check of the build")
    p.add_argument("--no-tests", action="store_true", help="skip pytest in the build")
    p.set_defaults(fn=cmd_pull_rosters)
    p = sub.add_parser("auction-report", help="report on every manager's squad once the auction is over")
    p.add_argument("--season", help="which auction, such as 2025-26: a past one comes from the files")
    p.add_argument("--league", help="Fantrax's id of the league, when it is not the one in config/league.yaml")
    p.add_argument("--draft", type=Path, help="a saved getDraftResults pull to use instead of asking Fantrax")
    p.add_argument("--info", type=Path, help="the saved getLeagueInfo pull that goes with it")
    p.set_defaults(fn=cmd_auction_report)
    p = sub.add_parser("check", help="validate the season state")
    p.set_defaults(fn=cmd_check)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    from kbp.ingest.schema import StateError

    try:
        sys.exit(args.fn(args))
    except StateError as e:
        sys.exit(f"kbp {args.cmd}: {e}")


if __name__ == "__main__":
    main()
