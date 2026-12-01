"""Incremental build. Each output declares its inputs; the build hashes them and skips any
target whose hash has not changed since it was last built.

An input is one of: data/config files (globs), the code the target imports (the import
closure of its module inside kbp, found from the source), or another target's output.
A change to any of those rebuilds that target and everything downstream of it, nothing else.

    kbp build            build what is out of date, then stamp, guard and browser-check
    kbp build --force    rebuild everything
Nothing in build/ is ever edited by hand.
"""

import ast
import hashlib
import importlib
import json
import os
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from kbp.analytics.season import Season
from kbp.boards import BOARDS, Board, to_json
from kbp.guards import check_guards
from kbp.paths import BUILD, ROOT, SHELL_PATH, STATE_PATH, TABS_DIR
from kbp.records import Log, Manifest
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


def sha256_file(p: str | Path) -> str:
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
        with os.fdopen(fd, "w") as f:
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


def module_closure(module: str) -> list[Path]:
    """Source files of `module` and every kbp module it imports, directly or transitively."""
    seen: set[str] = set()
    todo = [module]
    files: set[Path] = set()
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        if (f := _module_file(m)) is not None:
            files.add(f)
            todo += _kbp_imports(ast.parse(f.read_text()))
    return sorted(files)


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
COMMON_DATA = [STATE_REL, "config/**/*", "data/reference/**/*", "data/raw/2026-27/*.csv", "data/raw/2026-27/*.json"]

DATA_OUT = BUILD / "data"

TABS = [  # (module, output file, extra data patterns, boards the tab renders)
    (
        "next_opponent",
        "tab_next_opponent.html",
        ["@code/kbp/render/templates/*"],
        ["next_opponent", "bias_map", "player_movement", "efficiency"],
    ),
    ("swot_behavior", "tab_swot_behavior.html", ["@code/kbp/render/templates/*"], ["edge_lab", "edge_form"]),
    ("league_tables", "tab_league_tables.html", ["@code/kbp/render/templates/*"], ["luck_tables"]),
    (
        "fairvalue_efficiency",
        "tab_fairvalue_efficiency.html",
        ["@code/kbp/render/templates/*"],
        ["wire_board", "efficiency", "market_efficiency"],
    ),
    ("player_intelligence", "tab_player_intelligence.html", ["@code/kbp/render/templates/*"], ["player_intelligence"]),
    ("player_movement", "tab_player_movement.html", ["@code/kbp/render/templates/*"], ["player_movement"]),
    ("bias_map_live", "tab_bias.html", ["@code/kbp/render/templates/*"], ["bias_map"]),
]


def _board_fn(board: Board) -> Callable[[], str]:
    def run() -> str:
        return to_json(board.compute(Season()))

    return run


def _tab_fn(modname: str, needs: Sequence[str]) -> Callable[[], str]:
    def run() -> str:
        boards = {n: json.loads((DATA_OUT / f"{n}.json").read_text()) for n in needs}
        return importlib.import_module(f"kbp.render.tabs.{modname}").build_page(Season(), boards)

    return run


def _shell_fn() -> str:
    path = command_center.build(out_path=CORE)
    return Path(path).read_text()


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
            data=["@code/kbp/render/design_system.css"],
            after=[t.name for t in ts if t.name.startswith("tab:")],
        )
    )
    return ts


def target_hash(t: Target, hashes: Mapping[str, str]) -> str:
    files = expand(t.data) + module_closure(t.module)
    extra = "".join(hashes[a] for a in t.after)
    return hash_inputs(files, extra)


def build_targets(force: bool = False, log: Log = print) -> dict[str, str]:
    """Build every out-of-date target. Returns {name: 'built' | 'up to date'}."""
    STAMPS.mkdir(parents=True, exist_ok=True)
    result: dict[str, str] = {}
    hashes: dict[str, str] = {}
    for t in targets():
        h = target_hash(t, hashes)
        hashes[t.name] = h
        stamp = STAMPS / (t.name.replace(":", "_") + ".sha")
        if not force and t.out.exists() and stamp.exists() and stamp.read_text() == h:
            result[t.name] = "up to date"
        else:
            text = t.fn()
            if t.name != "shell":
                write_atomic(t.out, text)
            write_atomic(stamp, h)
            result[t.name] = "built"
        log(f"  {t.name:28s} {result[t.name]}")
    return result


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
    state = json.loads(STATE_PATH.read_text())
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
    prev = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else None
    m = make_manifest(prev)
    write_atomic(MANIFEST, json.dumps(m, indent=2, sort_keys=True))
    html = CORE.read_text().replace(BUILD_STAMP_TOKEN, footer_line(m))
    write_atomic(SHELL_PATH, html)
    return m


def run_tests(log: Log = print) -> bool:
    tests = ROOT / "tests"
    if not tests.is_dir():
        return True
    log("  pytest")
    return subprocess.run(["python3", "-m", "pytest", "-q", "-x", "--cov=kbp", str(tests)], cwd=ROOT).returncode == 0


def run(force: bool = False, verify_browser: bool = True, tests: bool = True, log: Log = print) -> bool:
    """Order: tests, build, guards, browser check. Any failure stops delivery."""
    log("=== kbp build ===")
    if tests and not run_tests(log):
        log("=== tests FAILED; nothing built ===")
        return False
    build_targets(force=force, log=log)
    before = SHELL_PATH.read_bytes() if SHELL_PATH.exists() else b""
    m = stamp_shell()
    changed = SHELL_PATH.read_bytes() != before
    log(f"  {footer_line(m).replace('&middot;', '-')}")
    ok = check_guards(SHELL_PATH.read_text(), log)
    if verify_browser and (changed or force):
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
    if not run(force=False, log=log):
        return False
    m = json.loads(MANIFEST.read_text())
    if m["git_dirty"]:  # the build itself must not have touched tracked files
        log("=== release REFUSED: the build left the tree dirty ===")
        return False
    write_atomic(RELEASE_PATH, publishable(SHELL_PATH.read_text()))
    log(f"=== release OK: commit {m['git_commit']} -> {RELEASE_PATH} ===")
    return True
