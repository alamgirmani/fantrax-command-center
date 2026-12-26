"""Measurements behind the quality gates (used by tests/test_quality.py and `kbp review`)."""

import ast
import collections
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
PKG = SRC / "kbp"
BASELINE = Path(__file__).resolve().parent / "quality_baseline.json"

# Lower layers never import higher ones.
LAYERS = {
    "season_name": 0,
    "paths": 0,
    "league": 0,
    "gameweek": 0,
    "records": 0,
    "ingest": 1,
    "domain": 2,
    "analytics": 3,
    "render": 4,
}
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


def _kbp_imports(node):
    """The kbp modules an import statement pulls in (empty for any other node)."""
    if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("kbp"):
        return [f"kbp.{a.name}" for a in node.names] if node.module == "kbp" else [node.module]
    if isinstance(node, ast.Import):
        return [a.name for a in node.names if a.name.startswith("kbp")]
    return []


def layering_violations():
    """[(importer, imported)] where a module imports from a higher layer."""
    out = []
    for name, f in modules():
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            out.extend((name, t) for t in _kbp_imports(n) if layer_of(t) > layer_of(name))
    return sorted(set(out))


def _import_graph():
    """{module: {kbp modules it imports, anywhere in the file}}."""
    graph = {name: set() for name, _ in modules()}
    for name, f in modules():
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            graph[name].update(t for t in _kbp_imports(n) if t in graph)
    return graph


def _cycles(graph):
    """Groups of more than one node that can all reach each other (Tarjan's strongly connected components)."""
    index, low, stack, on_stack, groups = {}, {}, [], set(), []

    def visit(v):
        index[v] = low[v] = len(index)
        stack.append(v)
        on_stack.add(v)
        for w in graph[v]:
            if w not in index:
                visit(w)
            if w in on_stack:
                low[v] = min(low[v], low[w])
        if low[v] != index[v]:
            return
        group = [stack.pop()]
        while group[-1] != v:
            group.append(stack.pop())
        on_stack.difference_update(group)
        if len(group) > 1:
            groups.append(sorted(group))

    for v in graph:
        if v not in index:
            visit(v)
    return sorted(groups)


def import_cycles():
    """Groups of kbp modules that import each other in a loop (empty = the import graph is a DAG). Counts imports
    anywhere in a file, including function-level ones, so a lazy import cannot hide a cycle. The layer rule
    orders layers; this also catches cycles among modules of the SAME layer, which that rule cannot see."""
    return _cycles(_import_graph())


def tool_output(tool, *args, findings):
    """What a checker prints. It exits 0 when clean and `findings` when it found something; anything else (it is not
    installed, or it crashed) raises, because no output would otherwise read as nothing found."""
    if importlib.util.find_spec(tool) is None:
        raise RuntimeError(f"{tool} is not installed: pip install -r requirements.lock")
    r = subprocess.run([sys.executable, "-m", tool, *args], capture_output=True, text=True, check=False)
    if r.returncode not in (0, findings):
        raise RuntimeError(f"{tool} exited {r.returncode}: {(r.stderr or r.stdout)[-500:]}")
    return r.stdout


def ruff_counts():
    out = tool_output("ruff", "check", str(PKG), str(Path(__file__).parent), "--output-format", "json", findings=1)
    return dict(sorted(collections.Counter(d["code"] for d in json.loads(out)).items()))


def _code_lines(node):
    """Lines a function spends on code: its span minus the docstring, which is prose rather than logic."""
    span = node.end_lineno - node.lineno + 1
    first = node.body[0]
    if isinstance(first, ast.Expr) and isinstance(getattr(first.value, "value", None), str):
        span -= first.end_lineno - first.lineno + 1
    return span


def long_functions(limit=60):
    """['module:function'] for functions with more than `limit` lines of code (docstring excluded)."""
    return sorted(
        f"{name}:{n.name}"
        for name, f in modules()
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
        if isinstance(n, ast.FunctionDef) and _code_lines(n) > limit
    )


COMPLEXITY_LIMIT = 10  # radon grade B ends at 10; anything above is grade C or worse


def complex_functions(limit=COMPLEXITY_LIMIT):
    """['module:function (complexity)'] for functions or methods whose cyclomatic complexity exceeds `limit`, as radon
    measures it (it counts boolean operators and comprehension conditions, which ruff's mccabe does not)."""
    from radon.complexity import cc_visit

    return sorted(
        f"{name}:{b.name} ({b.complexity})"
        for name, f in modules()
        for b in cc_visit(f.read_text(encoding="utf-8"))
        if b.complexity > limit
    )


TEXT_IO = {"open", "fdopen", "read_text", "write_text"}
NOT_FILES = {"tarfile", "webbrowser", "gzip", "zipfile", "subprocess"}  # `.open` on these is not a text file


def _binary_mode(call):
    """True when the call's mode argument (keyword, or a string positional) contains 'b'."""
    modes = [k.value for k in call.keywords if k.arg == "mode"] + list(call.args)
    return any(isinstance(m, ast.Constant) and isinstance(m.value, str) and "b" in m.value for m in modes)


def _unspecified_encoding(node):
    """A text-mode open/read_text/write_text call that leaves the encoding to the platform: UTF-8 on macOS and
    Linux, the ANSI code page (cp1252) on Windows, where an accented player name then fails to read."""
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
    receiver = f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else ""
    if name not in TEXT_IO or receiver in NOT_FILES or _binary_mode(node):
        return False
    return not any(k.arg in ("encoding", None) for k in node.keywords)


def unspecified_encodings(roots=None):
    """['path:line'] for text file calls without an explicit encoding, in the package and the tests."""
    files = sorted(p for r in roots or (PKG, Path(__file__).parent) for p in r.rglob("*.py"))
    return [
        f"{p.name}:{n.lineno}"
        for p in files
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
        if _unspecified_encoding(n)
    ]


def dead_code():
    out = tool_output("vulture", str(PKG), "--min-confidence", "80", findings=3)
    return [ln for ln in out.splitlines() if ln.strip()]


ENTRY_POINTS = {"build_page", "main"}  # called by name from the build graph / console script


def _definitions_and_references():
    """({(module, name): node} for top-level functions/classes, Counter of every name/attribute/import used)."""
    defs, refs = {}, collections.Counter()
    for name, f in modules():
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in tree.body:
            if isinstance(n, ast.FunctionDef | ast.ClassDef):
                defs[(name, n.name)] = n
        for n in ast.walk(tree):
            if isinstance(n, ast.Name):
                refs[n.id] += 1
            elif isinstance(n, ast.Attribute):
                refs[n.attr] += 1
            elif isinstance(n, ast.ImportFrom):
                refs.update(a.name for a in n.names)
    return defs, refs


def dead_functions():
    """Top-level functions and classes in src/kbp that nothing else in src/kbp refers to."""
    defs, refs = _definitions_and_references()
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
    BASELINE.write_text(json.dumps(snapshot(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {BASELINE}")
