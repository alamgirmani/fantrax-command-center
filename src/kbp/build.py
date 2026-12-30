"""The build. Every pull triggers it, and no card may show a number from older data, but nothing is recomputed
that cannot have changed:

  state   The exports are cumulative, so the state after gameweek n is the state after n-1 plus week n's own
          inputs. Each week's inputs are fingerprinted by content and chained (replay.py); the fold resumes from the
          newest checkpoint still on the chain. A new week folds one week; a corrected export for week k refolds k
          onward; new ingest code refolds the season.
  cards   Each target (a board's JSON, a tab, the shell) declares its inputs: data files, its code's import
          closure, the code that feeds it, the library versions, and the targets it consumes. It is rebuilt when their
          hash differs from its stamp, and skipped otherwise. While a target or a fold runs, every file it reads is
          checked against what it declared (read_guard.py), and a read it did not declare fails the build: a skip can
          never hide a stale input.
  outputs Anything in build/ no current target produces is deleted.

Before any card is built the inputs are checked for freshness: a gameweek Fantrax has finished whose stat exports
are missing stops the build, with the file to supply, and deletes the outputs. The tests run on a frozen fixture,
never the live data, so they only rerun when the code, the tests or the dependencies change.

    kbp build            fold new weeks, check freshness, rebuild changed cards, stamp, guard and browser-check
    kbp build --force    ignore every checkpoint and stamp: replay from GW1 and rebuild everything
Nothing in build/ is ever edited by hand.
"""

import ast
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

from kbp import paths, read_guard, season_name
from kbp.analytics.season import Season
from kbp.boards import BOARDS, Board, to_json
from kbp.guards import check_guards, may_wait
from kbp.ingest import loaders
from kbp.paths import API_DIR, BUILD, ROOT, SHELL_PATH, STATE_PATH, TABS_DIR
from kbp.records import Log, Manifest, SeasonState
from kbp.render import command_center
from kbp.render.command_center import publishable
from kbp.verify import verify

STAMPS = BUILD / ".stamps"
CORE = BUILD / ".core" / "shell.html"
MANIFEST = BUILD / "manifest.json"
SRC = Path(__file__).resolve().parents[1]  # where the code lives (ROOT is where the data lives)
BUILD_STAMP_TOKEN = "<!--KBP-BUILD-STAMP-->"
RELEASE_PATH = BUILD / "release" / "command_center.html"


# ---- hashing and file helpers ----------------------------------------------------------


type Version = tuple[int, int, int]  # when a file was last written, its size and which file it is on the disk
SETTLED = 2_000_000_000  # nanoseconds after which a further write is sure to show in the time a disk keeps


def _version(p: str | Path) -> Version | None:
    """What tells one version of a file from the next, None just after a write: another could then look the same."""
    st = os.stat(p)
    return (st.st_mtime_ns, st.st_size, st.st_ino) if abs(time.time_ns() - st.st_mtime_ns) > SETTLED else None


def sha256_file(p: str | Path) -> str:
    """The digest of a file, read once for each version of it: many cards watch the same files."""
    seen = _version(p)
    return _digest(p) if seen is None else _known_digest(str(p), seen)


@cache
def _known_digest(p: str, _seen: Version) -> str:
    return _digest(p)


def _digest(p: str | Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path: str | Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def expand(patterns: Iterable[str]) -> list[Path]:
    """Files matching glob patterns relative to ROOT (a literal path counts as a pattern)."""
    out = set()
    for pat in patterns:
        base, pat2 = (SRC, pat[len("@code/") :]) if pat.startswith("@code/") else (ROOT, pat)
        for p in base.glob(pat2):
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
                out.add(p)
    return sorted(out)


def _module_file(module: str) -> Path | None:
    """The source file behind a dotted kbp module name (a package's __init__ for a package), if there is one."""
    base = SRC / Path(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.exists():
            return candidate
    return None


def _kbp_imports(tree: ast.AST) -> list[str]:
    """The kbp modules a parsed file imports, including `from kbp.x import y` where y is itself a module."""
    found: list[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("kbp"):
            found.append(n.module)
            found += [f"{n.module}.{a.name}" for a in n.names if _module_file(f"{n.module}.{a.name}") is not None]
        elif isinstance(n, ast.Import):
            found += [a.name for a in n.names if a.name.startswith("kbp")]
    return found


def _imports_of(f: Path) -> Sequence[str]:
    """The kbp modules a source file imports, parsed once for each version of it."""
    seen = _version(f)
    return _parsed_imports(f) if seen is None else _known_imports(f, seen)


@cache
def _known_imports(f: Path, _seen: Version) -> Sequence[str]:
    return _parsed_imports(f)


def _parsed_imports(f: Path) -> Sequence[str]:
    return tuple(_kbp_imports(ast.parse(f.read_text(encoding="utf-8"))))


def module_closure(*modules: str) -> list[Path]:
    """Source files of the `modules` and every kbp module they import, directly or transitively."""
    seen: set[str] = set()
    todo = [*modules]
    files: set[Path] = set()
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        if (f := _module_file(m)) is not None:
            files.add(f)
            todo += _imports_of(f)
    return sorted(files)


def _named_modules(tree: ast.Module) -> dict[str, str]:
    """{a name a file imports from kbp: the module it is, or comes from}."""
    out = {}
    for n in tree.body:
        if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("kbp"):
            for a in n.names:
                full = f"{n.module}.{a.name}"
                out[a.asname or a.name] = full if _module_file(full) else n.module
    return out


@cache
def board_modules() -> dict[str, frozenset[str]]:
    """{board: the kbp modules its function in kbp.boards uses}, through the helpers there that it calls. Read from the
    code, so a board that calls another module watches it from then on without anybody listing it."""
    tree = ast.parse((SRC / "kbp" / "boards.py").read_text(encoding="utf-8"))
    modules = _named_modules(tree)
    helpers = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}

    def uses(start: ast.AST) -> frozenset[str]:
        todo, seen, found = [start], {start}, set[str]()
        while todo:
            node = todo.pop()
            found.update(_kbp_imports(node))
            names = {x.id for x in ast.walk(node) if isinstance(x, ast.Name)}
            found |= {modules[n] for n in names & modules.keys()}
            new = {helpers[n] for n in names & helpers.keys()} - seen
            seen |= new
            todo += new
        return frozenset(found)

    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    return {ast.literal_eval(n.args[0]): uses(n.args[2]) for n in calls if ast.unparse(n.func) == "Board"}


def hash_inputs(files: Iterable[Path], extra: str = "") -> str:
    h = hashlib.sha256(extra.encode())
    for p in sorted(set(files)):
        h.update(str(p.relative_to(SRC) if SRC in p.parents else p.relative_to(ROOT)).encode())
        h.update(sha256_file(p).encode())
    return h.hexdigest()


# ---- targets ---------------------------------------------------------------------------


@dataclass
class Target:
    name: str
    out: Path
    module: str  # kbp module whose import closure is part of the inputs
    fn: Callable[[], str]  # returns the text to write
    data: list[str] = field(default_factory=list)  # glob patterns relative to ROOT
    after: list[str] = field(default_factory=list)  # names of targets this one consumes


STATE_REL = str(STATE_PATH.relative_to(ROOT))
WIRING = ("kbp.ingest.loaders", "kbp.analytics.season")  # what kbp.boards reads each board's inputs through
COMMON_DATA = [
    STATE_REL,
    "requirements.lock",
    "config/**/*",
    "data/reference/**/*",
    f"data/raw/{paths.SEASON}/*.csv",
    f"data/raw/{paths.SEASON}/*.json",
]

DATA_OUT = BUILD / "data"

TABS = [  # (module, output file, extra data patterns, boards the tab renders)
    (
        "next_opponent",
        "tab_next_opponent.html",
        ["@code/kbp/render/templates/*"],
        [
            "before_lock",
            "next_opponent",
            "forecast_record",
            "matchup_backtest",
            "behaviour",
            "efficiency",
            "all_time",
            "ties",
        ],
    ),
    (
        "swot_behavior",
        "tab_swot_behavior.html",
        ["@code/kbp/render/templates/*"],
        ["scorecard", "edge_lab", "edge_form", "player_science"],
    ),
    (
        "league_tables",
        "tab_league_tables.html",
        ["@code/kbp/render/templates/*"],
        ["luck_tables", "all_time", "skill_history", "table_history"],
    ),
    (
        "fairvalue_efficiency",
        "tab_fairvalue_efficiency.html",
        ["@code/kbp/render/templates/*"],
        ["player_forecast", "wire_board", "player_history"],
    ),
    (
        "behaviour",
        "tab_behaviour.html",
        ["@code/kbp/render/templates/*"],
        [
            "manager_report",
            "auction_habits",
            "auction_kept",
            "behaviour",
            "efficiency",
            "edge_lab",
            "player_science",
            "auction_prices",
            "auction_sim",
        ],
    ),
    ("premier", "tab_premier.html", ["@code/kbp/render/templates/*"], ["premier", "player_forecast"]),
    (
        "auction",
        "tab_auction.html",
        ["@code/kbp/render/templates/*"],
        ["auction_prices", "auction_sim", "auction_split", "auction_why"],
    ),
    (
        "draft_room",
        "tab_draft_room.html",
        ["@code/kbp/render/templates/*", "@code/kbp/render/design_system.css"],
        [
            "projection",
            "player_forecast",
            "auction_prices",
            "auction_sim",
            "auction_kept",
            "auction_reports",
            "draft_positions",
        ],
    ),
]


def _board_fn(board: Board) -> Callable[[], str]:
    def run() -> str:
        return to_json(board.compute(Season()))

    return run


def _tab_fn(modname: str, needs: Sequence[str]) -> Callable[[], str]:
    def run() -> str:
        boards = {n: json.loads((DATA_OUT / f"{n}.json").read_text(encoding="utf-8")) for n in needs}
        return importlib.import_module(f"kbp.render.tabs.{modname}").build_page(Season(), boards)

    return run


def _shell_fn() -> str:
    from kbp import league

    path = command_center.build(league.LEAGUE, out_path=CORE)
    return Path(path).read_text(encoding="utf-8")


def targets() -> list[Target]:
    ts = [
        Target(f"data:{b.name}", DATA_OUT / f"{b.name}.json", b.module, _board_fn(b), COMMON_DATA + list(b.data))
        for b in BOARDS.values()
    ]
    for m, out, extra, needs in TABS:
        ts.append(
            Target(
                f"tab:{m}",
                TABS_DIR / out,
                f"kbp.render.tabs.{m}",
                _tab_fn(m, needs),
                COMMON_DATA + extra,
                after=[f"data:{n}" for n in needs],
            )
        )
    ts.append(
        Target(
            "shell",
            CORE,
            "kbp.render.command_center",
            _shell_fn,
            data=[
                "@code/kbp/render/design_system.css",
                "@code/kbp/render/templates/page.js",
                "@code/kbp/render/templates/shell.js",
                "config/league.yaml",
            ],
            after=[t.name for t in ts if t.name.startswith("tab:")],
        )
    )
    return ts


def code_files(t: Target) -> list[Path]:
    """The code a target's output depends on: its module and what that imports and, for a board, kbp.boards, which
    picks its inputs, with the WIRING it picks them through and every module its function there uses (board_modules).
    (kbp.boards imports every board, so it counts as one file: its closure would rebuild every board for a change to
    any.)"""
    if not t.name.startswith("data:"):
        return module_closure(t.module)
    used = {t.module, *WIRING, *board_modules()[t.name.removeprefix("data:")]}
    return sorted({SRC / "kbp" / "boards.py", *module_closure(*used)})


def target_hash(t: Target, hashes: Mapping[str, str]) -> str:
    files = expand(t.data) + code_files(t)
    extra = "".join(hashes[a] for a in t.after)
    return hash_inputs(files, extra)


CHECKPOINTS = BUILD / ".checkpoints"
OUTPUTS = (DATA_OUT, TABS_DIR, STAMPS, CORE.parent)  # everything the targets derive


def clean_outputs() -> None:
    """Delete every derived output, so none can be read once its inputs are known to be stale."""
    for d in OUTPUTS:
        shutil.rmtree(d, ignore_errors=True)
    SHELL_PATH.unlink(missing_ok=True)


def _stamp(t: Target) -> Path:
    return STAMPS / (t.name.replace(":", "_") + ".sha")


def remove_orphans(ts: Sequence[Target]) -> list[Path]:
    """Delete outputs and stamps no current target produces (a card that was cut, a board that was renamed), so
    nothing left over from an older build can be shown or read. Returns what was deleted."""
    keep = {t.out.resolve() for t in ts} | {_stamp(t).resolve() for t in ts}
    gone = [f for d in OUTPUTS if d.is_dir() for f in d.rglob("*") if f.is_file() and f.resolve() not in keep]
    for f in gone:
        f.unlink()
    return gone


def _build_one(t: Target, consumed: Sequence[Path]) -> None:
    """Run one target with its reads checked against its declared inputs, and write its output."""
    with read_guard.declared(t.name, [*expand(t.data), *consumed, t.out]):
        text = t.fn()
    if t.name != "shell":
        write_atomic(t.out, text)


def build_targets(log: Log = print, force: bool = False) -> dict[str, str]:
    """Build, in dependency order, every target whose inputs hash differently from its stamp (all of them with
    `force`); skip the rest. Returns {name: 'built' | 'skipped'}."""
    ts = targets()
    for f in remove_orphans(ts):
        log(f"  removed {f.relative_to(BUILD).as_posix()}: no current card produces it")
    STAMPS.mkdir(parents=True, exist_ok=True)
    outs = {t.name: t.out for t in ts}
    result: dict[str, str] = {}
    hashes: dict[str, str] = {}
    for t in ts:
        hashes[t.name] = h = target_hash(t, hashes)
        stamp = _stamp(t)
        if not force and t.out.exists() and stamp.exists() and stamp.read_text(encoding="utf-8") == h:
            result[t.name] = "skipped"
            continue
        stamp.unlink(missing_ok=True)  # no stamp until the output is written: a failure here leaves no false record
        _build_one(t, [outs[a] for a in t.after])
        write_atomic(stamp, h)
        result[t.name] = "built"
        log(f"  {t.name:28s} built")
    log(f"  {sum(v == 'skipped' for v in result.values())} card(s) unchanged, skipped")
    return result


# ---- the state, folded from checkpoints, and the freshness of the inputs -----------------


def finished_gw(api_dir: str | Path = API_DIR) -> int | None:
    """The newest gameweek Fantrax has a final record of (a final_matchups_gwN pull), or None."""
    weeks = [
        int(m.group(1)) for f in Path(api_dir).glob("final_matchups_gw*.json") if (m := re.search(r"gw(\d+)", f.name))
    ]
    return max(weeks, default=None)


def missing_week_problem(through_gw: int, finished: int | None) -> str | None:
    """A problem when Fantrax has finished a gameweek the stat exports do not reach: every card would then be a
    week behind."""
    if finished is None or finished <= through_gw:
        return None
    n = finished
    return (
        f"GW{n} is finished on Fantrax but the stats stop at GW{through_gw}. Export the Players stats "
        f"(outfield.csv, goalkeepers.csv; with claims, trades and standings) to data/raw/{paths.SEASON}/gw{n:02d}/."
    )


def fold_seed() -> str:
    """The start of the checkpoint chain: the ingest code and the files every fold reads. A change to either
    makes every checkpoint stale."""
    from kbp import replay

    return hash_inputs([*module_closure("kbp.replay"), *replay.fold_files()])


# Points a team's season total may be off by late stat corrections. A table a week old is off by a week's score, 44 or
# more so far.
CORRECTION = 10.0


def broken_checks(state: SeasonState) -> list[str]:
    """Every reconciliation of `kbp check` the state fails, with its first problems. An export can be the right shape
    and still be wrong, and only setting the files against each other shows it. The league table may be a few points
    off: a stat corrected after the standings were exported (GW3 of 2026-27, 3.25 points) is right again in the next
    export."""
    from kbp import invariants, league

    found = invariants.run_all(state, league.LEAGUE, points_off=CORRECTION)
    return [f"{name}: {'; '.join(problems[:3])}" for name, problems in found.items() if problems]


def rebuild_state(log: Log = print, force: bool = False) -> int:
    """Bring the state every card reads up to the newest week in data/raw: resume from the newest checkpoint whose
    chain still matches the inputs and fold only the weeks after it (`force`: drop the checkpoints, fold from GW1).
    Returns the last gameweek in the state. A gap stops the build: weeks after it would be silently missing. So does
    a state that does not add up, before it replaces the stored one."""
    from kbp import invariants, league, replay
    from kbp.ingest import state_io

    if force:
        shutil.rmtree(CHECKPOINTS, ignore_errors=True)
    result = replay.replay(league.LEAGUE, checkpoints=CHECKPOINTS, seed=fold_seed())
    if result.stopped_at:
        raise StaleInputs([f"the replay stopped at {result.stopped_at}: {result.reason}"])
    if broken := broken_checks(result.state):
        raise StaleInputs(broken)
    for off in invariants.matchups_tie_to_standings(result.state):
        log(f"  WARNING: {off}: a late stat correction, or an old standings export; the next export should agree")
    state_io.save_state(result.state, STATE_PATH)
    start = f"from the {result.resumed_from} checkpoint" if result.resumed_from else "from GW1"
    folded = ", ".join(result.folded) or "nothing new"
    log(f"  state: {len(result.replayed)} week(s), {start}; folded {folded}")
    return int(result.state["meta"]["elapsed_gw"])


class StaleInputs(Exception):
    """Inputs that stop short of what Fantrax has already played, or do not add up; each item says what to supply or
    what is wrong."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def freshness_problems(through_gw: int) -> list[str]:
    """Every input that would make a card describe an older week than the one Fantrax is on. After the last gameweek
    there is no coming lineup to ask for."""
    found = [
        missing_week_problem(through_gw, finished_gw()),
        None if through_gw >= _season_gws() else stale_lock_warning(loaders.roster_lock_gw(), through_gw),
    ]
    return [p.strip().removeprefix("WARNING: ") for p in found if p]


# ---- manifest and footer ---------------------------------------------------------------


def _git(*args: str) -> str | None:
    try:
        return subprocess.check_output(["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL).decode().strip()
    except (OSError, subprocess.SubprocessError):
        return None


def working_tree_changes() -> list[str]:
    """Every modified, staged or untracked path (build/ is gitignored). Raises if git cannot say, because a
    release must never assume the tree is clean."""
    out = _git("status", "--porcelain")
    if out is None:
        raise RuntimeError("cannot read git status; refusing to guess whether the tree is clean")
    return out.splitlines()


def make_manifest(prev: Manifest | None = None) -> Manifest:
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    inputs = {str(p.relative_to(ROOT)): sha256_file(p) for p in expand(["data/raw/**/*", STATE_REL, "config/**/*"])}
    config_hash = hashlib.sha256(b"".join(sha256_file(p).encode() for p in expand(["config/**/*"]))).hexdigest()
    core: Manifest = {
        "git_commit": _git("rev-parse", "--short", "HEAD") or "unknown",
        "git_dirty": bool(_git("status", "--porcelain")),  # no git (a tarball): commit is "unknown", not dirty
        "through_gw": state["meta"]["elapsed_gw"],
        "inputs": inputs,
        "config_hash": config_hash,
        "built_at": "",
    }
    if prev and {**prev, "built_at": ""} == core:
        core["built_at"] = prev["built_at"]
    else:
        core["built_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return core


def footer_line(m: Manifest) -> str:
    dirty = " (uncommitted changes)" if m["git_dirty"] else ""
    return (
        f"Built {m['built_at'][:10]} &middot; commit {m['git_commit']}{dirty} &middot; "
        f"data through GW{m['through_gw']} &middot; {len(m['inputs'])} input files"
    )


def stamp_shell() -> Manifest:
    prev = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else None
    m = make_manifest(prev)
    write_atomic(MANIFEST, json.dumps(m, indent=2, sort_keys=True))
    html = CORE.read_text(encoding="utf-8").replace(BUILD_STAMP_TOKEN, footer_line(m))
    write_atomic(SHELL_PATH, html)
    return m


TEST_INPUTS = ["@code/**/*", "tests/**/*", "pyproject.toml", "requirements.lock"]


def _tests_hash() -> str:
    """What a test run depends on. The tests run on a frozen fixture, never the live data, so a new week of data
    cannot change their outcome: only the code, the tests (with their fixtures) and the dependencies can."""
    return hash_inputs(f for f in expand(TEST_INPUTS) if ".pytest_cache" not in f.parts)


def run_tests(log: Log = print, force: bool = False) -> bool:
    """Run the test suite, unless it already passed on exactly this code, these tests and these dependencies (the
    weekly data-only rebuild then takes seconds, not the suite's minutes). `force` runs it regardless."""
    tests = ROOT / "tests"
    if not tests.is_dir():
        return True
    stamp, h = ROOT / "build" / ".tests-passed", _tests_hash()
    if not force and stamp.exists() and stamp.read_text(encoding="utf-8") == h:
        log("  pytest: skipped, passed already on this code, these tests and these dependencies")
        return True
    log("  pytest")
    cmd = [sys.executable, "-m", "pytest", "-q", "-x", "--cov=kbp", str(tests)]
    ok = subprocess.run(cmd, cwd=ROOT, check=False).returncode == 0
    if ok:
        write_atomic(stamp, h)
    return ok


def stale_lock_warning(lock_gw: int | None, through_gw: int) -> str | None:
    """A warning when the newest roster lock is for a gameweek already played. Ownership can come from a newer
    Players export, but the lineup (who is in the ACTIVE slots) only comes from a lock, so the lineup-aware
    numbers would describe a lineup that no longer exists."""
    if lock_gw is None or lock_gw > through_gw:
        return None
    nxt = through_gw + 1
    return (
        f"  WARNING: the newest roster lock is for GW{lock_gw} but the next gameweek is GW{nxt}; the lineup-aware "
        f"numbers use an old lineup. Pull rosters_gw{nxt} into data/raw/<season>/api/."
    )


def lineup_log_reach() -> int | None:
    """The newest gameweek the lineup-change log has an edit for, or None without a log."""
    from kbp import league
    from kbp.ingest import lineup_log
    from kbp.replay import find_lineup_log

    log = find_lineup_log()
    if log is None:
        return None
    return max(
        (c.week for c in lineup_log.parse_lineup_log(log.read_text(encoding="utf-8"), league.LEAGUE)), default=None
    )


def stale_lineup_log_warning(log_gw: int | None, through_gw: int) -> str | None:
    """A warning when the lineup-change log stops before the last gameweek played. Fantrax has no endpoint for it,
    so it is exported by hand; without the week's edits that week's lineups cannot be rebuilt or checked."""
    if log_gw is not None and log_gw >= through_gw:
        return None
    reach = f"only reaches GW{log_gw}" if log_gw is not None else "is missing"
    return (
        f"  WARNING: the lineup-change log {reach} but GW{through_gw} has been played. Export Fantrax's "
        f"Transaction History -> Lineup to data/raw/<season>/gw{through_gw:02d}/lineup_log_cumulative.csv."
    )


def _log_stale_inputs(through_gw: int, log: Log) -> None:
    """Warn about the lineup-change log falling behind. Lineups come from the daily API pulls, so the log only
    cross-checks them; a lag is worth knowing, not worth refusing the build."""
    if stale := stale_lineup_log_warning(lineup_log_reach(), through_gw):
        log(stale)


def missing_for_season() -> list[str]:
    """What must be on file before the season config/league.yaml names can be built, and is not (docs/new-season.md)."""
    last = season_name.code(season_name.before(paths.SEASON))
    wanted = [
        *(paths.REFERENCE / f"{kind}_{last}.csv" for kind in ("players", "claims")),
        *(paths.PAST_STATS / f"{kind}_{last}.csv" for kind in ("outfield", "gk")),
        paths.START_ROSTERS,
        paths.FREE_AGENT_POOL,
        paths.START_PLAYERS,
    ]
    found = [f.relative_to(ROOT).as_posix() for f in wanted if not f.is_file()]
    if not list(paths.RAW_SEASON.glob("gw[0-9]*")):
        found.append(f"data/raw/{paths.SEASON}/gw01/ (the first gameweek's exports)")
    return found


def _season_gws() -> int:
    from kbp import league

    return league.LEAGUE.season_gws


def _season_ready(log: Log) -> bool:
    missing = missing_for_season()
    if missing:
        log(f"=== build REFUSED: {paths.SEASON} is not set up; see docs/new-season.md. Missing: ===")
        for name in missing:
            log(f"    {name}")
    return not missing


def _fresh_state(log: Log, force: bool = False) -> bool:
    """Replay the state, check the inputs reach the gameweek Fantrax is on and that they add up. False (with the reasons
    logged) when a card would be built on stale or broken data; the earlier outputs are deleted too, so none is left to
    mislead."""
    try:
        through = rebuild_state(log, force=force)
        if problems := freshness_problems(through):
            raise StaleInputs(problems)
    except StaleInputs as e:
        clean_outputs()
        log("=== build REFUSED: stale or broken inputs; no card is built on them ===")
        for p in e.problems:
            log(f"    {p}")
        return False
    return True


def run(force: bool = False, verify_browser: bool = True, tests: bool = True, log: Log = print) -> bool:
    """Order: tests, fold new weeks, freshness, changed cards, guards, browser check. Any failure stops delivery.
    `force` reruns the tests and ignores every checkpoint and stamp."""
    log("=== kbp build ===")
    if tests and not run_tests(log, force=force):
        log("=== tests FAILED; nothing built ===")
        return False
    if not _season_ready(log) or not _fresh_state(log, force=force):
        return False
    try:
        build_targets(log=log, force=force)
    except read_guard.UndeclaredRead as e:
        log(f"=== build FAILED: {e}. Declare them on the target (build.TABS or the board's data) ===")
        return False
    m = stamp_shell()
    log(f"  {footer_line(m).replace('&middot;', '-')}")
    _log_stale_inputs(m["through_gw"], log)
    ok = check_guards(SHELL_PATH.read_text(encoding="utf-8"), log, waits=may_wait(m["through_gw"], _season_gws()))
    if verify_browser:
        ok = verify(SHELL_PATH) and ok
    log("=== build OK ===" if ok else "=== build FAILED verification; do not deliver this file ===")
    return ok


def release(log: Log = print) -> bool:
    """Build the page that gets published, and only from committed code. The footer names a commit; if the tree
    has uncommitted changes that commit does not describe the page, so the release is refused before anything is
    built. On success writes the publishable fragment (no document wrapper) to build/release/."""
    changes = working_tree_changes()
    if changes:
        log("=== release REFUSED: uncommitted changes; commit first, then release ===")
        for line in changes[:10]:
            log(f"    {line}")
        return False
    if not run(log=log):
        return False
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if m["git_dirty"]:  # the build itself must not have touched tracked files
        log("=== release REFUSED: the build left the tree dirty ===")
        return False
    write_atomic(RELEASE_PATH, publishable(SHELL_PATH.read_text(encoding="utf-8")))
    log(f"=== release OK: commit {m['git_commit']} -> {RELEASE_PATH} ===")
    return True
