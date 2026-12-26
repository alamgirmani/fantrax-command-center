"""The pages that say how the code is (README, CONTRIBUTING, docs/*.md) name only what exists. What tells how it came to
be (the changelog, the decision records, research and the archive) may name what is gone."""

import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CURRENT = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *sorted((ROOT / "docs").glob("*.md"))]
SOURCES = ("src", "tests", "docs", "config", ".github", "data/state", "data/reference")


def _found(file, known):
    """A bare name may be anywhere; one with a folder is taken from the root of the repo or of the code."""
    return file in known if "/" not in file else any((ROOT / base / file).exists() for base in ("", "src"))


def _missing(text):
    """The files and `kbp` names a text gives that are not there."""
    known = {p.name for folder in SOURCES for p in (ROOT / folder).rglob("*")} | {p.name for p in ROOT.iterdir()}
    files = set(re.findall(r"(?<![\w./<>*-])[\w./-]+\.(?:py|md|ya?ml|js|j2|toml|lock)\b", text))
    names = set(re.findall(r"`(kbp(?:\.\w+)+)", text))
    return sorted({f for f in files if not _found(f, known)} | {n for n in names if not _there(n)})


def _there(name):
    """Whether a dotted name is a module, or something in one."""
    parts = name.split(".")
    for k in range(len(parts), 0, -1):
        try:
            found = importlib.import_module(".".join(parts[:k]))
        except ModuleNotFoundError:
            continue
        for part in parts[k:]:
            found = getattr(found, part, None)
        return found is not None
    return False


@pytest.mark.parametrize("page", CURRENT, ids=lambda p: p.name)
def test_the_page_names_only_what_exists(page):
    assert _missing(page.read_text(encoding="utf-8")) == []


def test_a_name_that_is_gone_is_found():
    told = "`kbp.boards.BOARDS`, `kbp.boards.NOPE` and `kbp.nope`; see rebuild_all.py and tests/conftest.py"
    assert _missing(told) == ["kbp.boards.NOPE", "kbp.nope", "rebuild_all.py"]
