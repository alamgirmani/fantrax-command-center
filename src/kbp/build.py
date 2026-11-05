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
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from kbp.paths import (API_DIR, BUILD, CONFIG, DATA, DESIGN_CSS, RAW, RAW_SEASON, REFERENCE, ROOT,
                       SHELL_PATH, STATE_PATH, TABS_DIR)

STAMPS = BUILD / '.stamps'
CORE = BUILD / '.core' / 'shell.html'
MANIFEST = BUILD / 'manifest.json'
SRC = ROOT / 'src'
BUILD_STAMP_TOKEN = '<!--KBP-BUILD-STAMP-->'


# ---- hashing and file helpers ----------------------------------------------------------

def sha256_file(p) -> str:
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_atomic(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def expand(patterns):
    """Files matching glob patterns relative to ROOT (a literal path counts as a pattern)."""
    out = set()
    for pat in patterns:
        for p in ROOT.glob(pat):
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc':
                out.add(p)
    return sorted(out)


def module_closure(module: str) -> list:
    """Source files of `module` and every kbp module it imports, directly or transitively."""
    seen, todo = set(), [module]
    while todo:
        m = todo.pop()
        if m in seen:
            continue
        seen.add(m)
        base = SRC / Path(*m.split('.'))
        f = base.with_suffix('.py') if base.with_suffix('.py').exists() else base / '__init__.py'
        if not f.exists():
            continue
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith('kbp'):
                todo.append(n.module)
                todo += [f'{n.module}.{a.name}' for a in n.names if (SRC / Path(*n.module.split('.')) / f'{a.name}.py').exists()]
            elif isinstance(n, ast.Import):
                todo += [a.name for a in n.names if a.name.startswith('kbp')]
    return sorted({(SRC / Path(*m.split('.'))).with_suffix('.py') if (SRC / Path(*m.split('.'))).with_suffix('.py').exists()
                   else SRC / Path(*m.split('.')) / '__init__.py' for m in seen
                   if (SRC / Path(*m.split('.'))).with_suffix('.py').exists() or (SRC / Path(*m.split('.')) / '__init__.py').exists()})


def hash_inputs(files, extra='') -> str:
    h = hashlib.sha256(extra.encode())
    for p in sorted(set(files)):
        h.update(str(p.relative_to(ROOT)).encode())
        h.update(sha256_file(p).encode())
    return h.hexdigest()


# ---- targets ---------------------------------------------------------------------------

@dataclass
class Target:
    name: str
    out: Path
    module: str                      # kbp module whose import closure is part of the inputs
    fn: Callable[[], str]            # returns the text to write
    data: list = field(default_factory=list)      # glob patterns relative to ROOT
    after: list = field(default_factory=list)     # names of targets this one consumes


STATE_REL = str(STATE_PATH.relative_to(ROOT))
COMMON_DATA = [STATE_REL, 'config/**/*', 'data/reference/**/*',
               'data/raw/2026-27/*.csv', 'data/raw/2026-27/*.json']

TABS = [
    ('swot_behavior', 'tab_swot_behavior.html', []),
    ('fairvalue_efficiency', 'tab_fairvalue_efficiency.html', ['data/raw/2026-27/api/*']),   # Wire board reads the API pulls
    ('player_intelligence', 'tab_player_intelligence.html', []),
    ('player_movement', 'tab_player_movement.html', []),
    ('bias_map_live', 'tab_bias.html', []),
]


def _tab_fn(modname):
    def run():
        return importlib.import_module(f'kbp.render.tabs.{modname}').build_page()
    return run


def _shell_fn():
    from kbp.render import command_center
    path = command_center.build(out_path=CORE)
    return Path(path).read_text()


def targets():
    ts = [Target(f'tab:{m}', TABS_DIR / out, f'kbp.render.tabs.{m}', _tab_fn(m), COMMON_DATA + extra) for m, out, extra in TABS]
    ts.append(Target('shell', CORE, 'kbp.render.command_center', _shell_fn,
                     data=[str(DESIGN_CSS.relative_to(ROOT))], after=[t.name for t in ts]))
    return ts


def target_hash(t: Target, hashes: dict) -> str:
    files = expand(t.data) + module_closure(t.module)
    extra = ''.join(hashes[a] for a in t.after)
    return hash_inputs(files, extra)


def build_targets(force=False, log=print) -> dict:
    """Build every out-of-date target. Returns {name: 'built' | 'up to date'}."""
    STAMPS.mkdir(parents=True, exist_ok=True)
    result, hashes = {}, {}
    for t in targets():
        h = target_hash(t, hashes)
        hashes[t.name] = h
        stamp = STAMPS / (t.name.replace(':', '_') + '.sha')
        if not force and t.out.exists() and stamp.exists() and stamp.read_text() == h:
            result[t.name] = 'up to date'
        else:
            text = t.fn()
            if t.name != 'shell':
                write_atomic(t.out, text)
            write_atomic(stamp, h)
            result[t.name] = 'built'
        log(f'  {t.name:28s} {result[t.name]}')
    return result


# ---- manifest and footer ---------------------------------------------------------------

def _git(*args):
    try:
        return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return None


def make_manifest(prev=None) -> dict:
    state = json.loads(STATE_PATH.read_text())
    inputs = {str(p.relative_to(ROOT)): sha256_file(p) for p in
              expand(['data/raw/**/*', STATE_REL, 'config/**/*'])}
    core = {
        'git_commit': _git('rev-parse', '--short', 'HEAD') or 'unknown',
        'git_dirty': bool(_git('status', '--porcelain', '--', 'src', 'config', 'data')),
        'through_gw': state['meta']['elapsed_gw'],
        'inputs': inputs,
        'config_hash': hashlib.sha256(b''.join(sha256_file(p).encode() for p in expand(['config/**/*']))).hexdigest(),
    }
    prev_core = {k: v for k, v in (prev or {}).items() if k != 'built_at'}
    core['built_at'] = prev['built_at'] if prev and prev_core == core else datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return core


def footer_line(m: dict) -> str:
    dirty = ' (uncommitted changes)' if m['git_dirty'] else ''
    return (f"Built {m['built_at'][:10]} &middot; commit {m['git_commit']}{dirty} &middot; "
            f"data through GW{m['through_gw']} &middot; {len(m['inputs'])} input files")


def stamp_shell() -> dict:
    prev = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else None
    m = make_manifest(prev)
    write_atomic(MANIFEST, json.dumps(m, indent=2, sort_keys=True))
    html = CORE.read_text().replace(BUILD_STAMP_TOKEN, footer_line(m))
    write_atomic(SHELL_PATH, html)
    return m


def run(force=False, verify_browser=True, log=print) -> bool:
    from kbp.guards import check_guards
    from kbp.verify import verify
    log('=== kbp build ===')
    result = build_targets(force=force, log=log)
    before = SHELL_PATH.read_bytes() if SHELL_PATH.exists() else b''
    m = stamp_shell()
    changed = SHELL_PATH.read_bytes() != before
    log(f'  {footer_line(m).replace("&middot;", "-")}')
    ok = check_guards(SHELL_PATH.read_text())
    if verify_browser and (changed or force):
        ok = verify(SHELL_PATH) and ok
    log('=== build OK ===' if ok else '=== build FAILED verification; do not deliver this file ===')
    return ok
