"""Measurements behind the quality gates (used by tests/test_quality.py and `kbp review`)."""

import ast
import collections
import json
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
PKG = SRC / "kbp"
BASELINE = Path(__file__).resolve().parent / "quality_baseline.json"

# Lower layers never import higher ones.
LAYERS = {"paths": 0, "league": 0, "ingest": 1, "domain": 2, "analytics": 3, "render": 4}
TOP = 5  # orchestration: build, cli, weekly, guards, verify, invariants


def layer_of(module: str) -> int:
    parts = module.split(".")
    return LAYERS.get(parts[1], TOP) if len(parts) > 1 else TOP


def modules():
    for f in sorted(PKG.rglob("*.py")):
        rel = f.relative_to(SRC).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts.pop()
        yield ".".join(parts), f


def layering_violations():
    """[(importer, imported)] where a module imports from a higher layer."""
    out = []
    for name, f in modules():
        for n in ast.walk(ast.parse(f.read_text())):
            targets = []
            if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("kbp"):
                targets = [f"kbp.{a.name}" for a in n.names] if n.module == "kbp" else [n.module]
            elif isinstance(n, ast.Import):
                targets = [a.name for a in n.names if a.name.startswith("kbp")]
            for t in targets:
                if layer_of(t) > layer_of(name):
                    out.append((name, t))
    return sorted(set(out))


def ruff_counts():
    r = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(PKG), str(Path(__file__).parent), "--output-format", "json"],
        capture_output=True,
        text=True,
        check=False,
    )
    return dict(sorted(collections.Counter(d["code"] for d in json.loads(r.stdout or "[]")).items()))


def long_functions(limit=60):
    """['module:function'] for functions longer than `limit` lines."""
    out = []
    for name, f in modules():
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.FunctionDef) and n.end_lineno - n.lineno + 1 > limit:
                out.append(f"{name}:{n.name}")
    return sorted(out)


def dead_code():
    r = subprocess.run(
        [sys.executable, "-m", "vulture", str(PKG), "--min-confidence", "80"],
        capture_output=True,
        text=True,
        check=False,
    )
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


ENTRY_POINTS = {"build_page", "main"}  # called by name from the build graph / console script


def dead_functions():
    """Top-level functions and classes in src/kbp that nothing else in src/kbp refers to."""
    defs, refs = {}, collections.Counter()
    for name, f in modules():
        tree = ast.parse(f.read_text())
        for n in tree.body:
            if isinstance(n, ast.FunctionDef | ast.ClassDef):
                defs[(name, n.name)] = n
        for n in ast.walk(tree):
            if isinstance(n, ast.Name):
                refs[n.id] += 1
            elif isinstance(n, ast.Attribute):
                refs[n.attr] += 1
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    refs[a.name] += 1
    out = []
    for (mod, fn), node in defs.items():
        own = sum(1 for k in ast.walk(node) if isinstance(k, ast.Name) and k.id == fn)  # recursion does not count
        if fn not in ENTRY_POINTS and refs[fn] - own <= 0:
            out.append(f"{mod}:{fn}")
    return sorted(out)


def snapshot():
    return {
        "ruff": ruff_counts(),
        "long_functions": long_functions(),
        "layering": [list(v) for v in layering_violations()],
    }


if __name__ == "__main__":
    BASELINE.write_text(json.dumps(snapshot(), indent=2, sort_keys=True) + "\n")
    print(f"wrote {BASELINE}")
