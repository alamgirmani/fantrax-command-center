"""Quality gates. Zero tolerance where it is already clean (dead code, F-class lint); a ratchet where it is not.
The ratchet compares with tests/quality_baseline.json in BOTH directions: a regression fails, and an
improvement also fails until the baseline is lowered (`python tests/quality.py`), so the file always
equals reality and debt can only shrink."""

import ast
import json
import re
import subprocess
import sys

import pytest

from tests import quality as q


@pytest.fixture(scope="module")
def baseline():
    return json.loads(q.BASELINE.read_text(encoding="utf-8"))


def test_no_dead_or_unreferenced_code():
    # no dead code
    assert q.dead_code() == []

    # no unreferenced functions
    assert q.dead_functions() == []


def test_the_dead_code_gate_flags_an_unused_import(tmp_path, monkeypatch):
    (tmp_path / "m.py").write_text("import os\n", encoding="utf-8")
    monkeypatch.setattr(q, "PKG", tmp_path)
    assert len(found := q.dead_code()) == 1 and "unused import 'os'" in found[0]


def test_a_checker_that_is_missing_or_crashes_fails_the_gate():
    """No output from a checker that never ran must not read as nothing found."""
    with pytest.raises(RuntimeError, match="no_such_checker is not installed"):
        q.tool_output("no_such_checker", findings=1)
    with pytest.raises(RuntimeError, match="ruff exited 2"):
        q.tool_output("ruff", "check", "--no-such-option", findings=1)


def test_the_layers_and_imports_stay_clean(baseline):
    # layering has no new violations
    now = [list(v) for v in q.layering_violations()]
    assert now == baseline["layering"], "layering changed: fix the new import, or lower the baseline if you removed one"

    # the import graph is acyclic
    assert q.import_cycles() == []

    # pyflakes class findings are zero
    assert not {k for k in q.ruff_counts() if k.startswith("F")}

    # only the process edges read the active league
    """Analysis takes a League argument. Only the code that chooses the league may read the default."""
    allowed = {"kbp.cli", "kbp.build", "kbp.weekly", "kbp.analytics.season", "kbp.league"}
    readers = {
        name
        for name, f in q.modules()
        if any(_reads_active_league(n) for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))))
    }
    assert readers <= allowed, f"read the active league directly: {sorted(readers - allowed)}"

    # lint counts match baseline
    now = q.ruff_counts()
    worse = {k: v for k, v in now.items() if v > baseline["ruff"].get(k, 0)}
    assert not worse, f"new lint findings: {worse}"
    assert now == baseline["ruff"], "lint improved: run `python tests/quality.py` to lower the baseline"


def test_the_cycle_detector_finds_a_cycle(tmp_path, monkeypatch):
    pkg = tmp_path / "kbp"
    pkg.mkdir()
    (pkg / "a.py").write_text("from kbp import b\n", encoding="utf-8")
    (pkg / "b.py").write_text("def f():\n    from kbp import a\n", encoding="utf-8")
    (pkg / "c.py").write_text("from kbp import a\n", encoding="utf-8")
    monkeypatch.setattr(q, "SRC", tmp_path)
    monkeypatch.setattr(q, "PKG", pkg)
    assert q.import_cycles() == [["kbp.a", "kbp.b"]]


def test_no_check_is_switched_off_in_the_package():
    """A line that needs an exception from the formatter, the linter or mypy is written another way."""
    off = ("# noqa", "# type: ignore", "# fmt: ")
    found = [f"{name}: {mark}" for name, f in q.modules() for mark in off if mark in f.read_text(encoding="utf-8")]
    assert found == []


def test_templates_keep_to_the_line_limit_and_leave_scripts_and_styles_to_their_files():
    """Ruff reads no template, and Prettier and ESLint (package.json) read only files of scripts and styles."""
    templates = {f.name: f.read_text(encoding="utf-8") for f in (q.PKG / "render" / "templates").glob("*.html.j2")}
    long = [
        f"{name}:{n}" for name, t in templates.items() for n, line in enumerate(t.splitlines(), 1) if len(line) > 120
    ]
    assert long == []
    scripts = [
        (name, x)
        for name, t in templates.items()
        for s in re.findall(r"<script>(.*?)</script>", t, re.DOTALL)
        for x in s.splitlines()
    ]
    data = re.compile(r"\s*(const \w+ = .*\{\{.*\}\}.*;|\{% include .* %\})?\s*")  # what the build hands a script
    assert [name for name, line in scripts if not data.fullmatch(line)] == []


def test_no_function_is_too_long_or_tangled(baseline):
    # functions over 60 lines match baseline
    now = q.long_functions()
    added = sorted(set(now) - set(baseline["long_functions"]))
    assert not added, f"new long functions (split them): {added}"
    assert now == baseline["long_functions"], "a long function shrank: run `python tests/quality.py`"

    # zero tolerance, not a ratchet: every function is at most 10 (radon's grade B); split it, don't raise the limit
    assert q.complex_functions() == []


def test_the_complexity_gate_flags_a_tangle(tmp_path, monkeypatch):
    pkg = tmp_path / "kbp"
    pkg.mkdir()
    branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(12))
    (pkg / "tangle.py").write_text(
        f"def f(x):\n{branches}\n    return -1\n\ndef g(x):\n    return x\n", encoding="utf-8"
    )
    monkeypatch.setattr(q, "SRC", tmp_path)
    monkeypatch.setattr(q, "PKG", pkg)
    assert q.complex_functions() == ["kbp.tangle:f (13)"]


def test_every_text_file_call_names_its_encoding():
    """The platform default is cp1252 on Windows: without encoding="utf-8" an accented name breaks the build there."""
    assert q.unspecified_encodings() == []


def test_the_encoding_gate_flags_a_platform_default(tmp_path):
    (tmp_path / "m.py").write_text(
        "open(p)\nopen(p, 'rb')\nopen(p, encoding='utf-8')\np.read_text()\np.write_text(s, **kw)\n"
        "tarfile.open(p)\nos.fdopen(fd, 'w')\np.open(mode='wb')\n",
        encoding="utf-8",
    )
    assert q.unspecified_encodings([tmp_path]) == ["m.py:1", "m.py:4", "m.py:7"]


def test_the_package_type_checks_with_every_function_annotated():
    result = subprocess.run(
        [sys.executable, "-m", "mypy"], cwd=q.SRC.parent, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout[-2000:]


def _reads_active_league(node):
    """`from kbp.league import LEAGUE` or `<module>.LEAGUE`: the process-wide default, not the League type."""
    if isinstance(node, ast.ImportFrom):
        return any(a.name == "LEAGUE" for a in node.names)
    return isinstance(node, ast.Attribute) and node.attr == "LEAGUE"


DISK_CALLS = {"open", "read_text", "read_bytes", "read_csv", "read_json", "glob", "rglob", "iterdir", "exists"}


def test_analytics_never_touches_the_disk_itself():
    """Analytics are functions of what kbp.ingest.loaders (or the season state) hand them, so a missing or odd file is
    dealt with in one place and every board can be tested from plain data."""
    offenders = []
    for path in sorted((q.PKG / "analytics").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else None
                if name in DISK_CALLS:
                    offenders.append(f"{path.name}:{node.lineno} {name}")
    assert not offenders, offenders
