"""A release's version in one step: `python .github/scripts/release.py cut 0.5.0`, and then a pull request into main.

    cut VERSION   CHANGELOG.md's Unreleased entries go under a heading for VERSION, and pyproject.toml gets the number
    check         fails while anything is still under Unreleased: what lands on main has a version (release-guard.yml)
    notes         the version in pyproject.toml, and its entries on the next lines, for the tag (release.yml)

Plain Python, so that the workflows install nothing."""

import re
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNRELEASED = "## [Unreleased]\n"
ORDER = ("Added", "Changed", "Removed", "Fixed", "Tests")  # and any other heading after these


def _split(log: str) -> tuple[str, str, str]:
    """(what comes before the Unreleased entries, those entries, the versions already out)."""
    before, _, rest = log.partition(UNRELEASED)
    entries, heading, released = rest.partition("\n## [")
    return before, entries.strip("\n"), heading.lstrip("\n") + released


def _grouped(entries: str) -> str:
    """The entries under one heading of each kind, however often it was written."""
    kinds: dict[str, list[str]] = {}
    loose, *parts = re.split(r"^### ", entries, flags=re.MULTILINE)
    if loose.strip():
        raise SystemExit(f"an entry stands under no heading: {loose.strip().splitlines()[0]}")
    for part in parts:
        kind, _, text = part.partition("\n")
        kinds.setdefault(kind.strip(), []).append(text.strip("\n"))
    order = sorted(kinds, key=lambda k: ORDER.index(k) if k in ORDER else len(ORDER))
    return "\n\n".join(f"### {kind}\n" + "\n".join(kinds[kind]) for kind in order)


def current(project: str) -> str:
    return re.search(r'^version = "([^"]+)"', project, re.MULTILINE)[1]


def cut(log: str, project: str, version: str, day: date) -> tuple[str, str]:
    """(the changelog, pyproject.toml) with the Unreleased entries released as `version`."""
    before, entries, released = _split(log)
    was = current(project)
    if not entries:
        raise SystemExit("nothing is under Unreleased, so there is nothing to release")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version) or _number(version) <= _number(was):
        raise SystemExit(f"{version} does not come after {was}")
    log = f"{before}{UNRELEASED}\n## [{version}] - {day}\n\n{_grouped(entries)}\n\n{released}"
    return log, project.replace(f'version = "{was}"', f'version = "{version}"', 1)


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def notes(log: str, version: str) -> str:
    """The entries of `version`."""
    found = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", log, re.MULTILINE | re.DOTALL)
    if not found:
        raise SystemExit(f"CHANGELOG.md has no entries for {version}")
    return found[1].strip("\n")


def main(args: Sequence[str]) -> None:
    changelog, pyproject = ROOT / "CHANGELOG.md", ROOT / "pyproject.toml"
    log, project = (p.read_text(encoding="utf-8") for p in (changelog, pyproject))
    match args:
        case ["cut", version]:
            for path, text in zip((changelog, pyproject), cut(log, project, version, date.today()), strict=True):
                path.write_text(text, encoding="utf-8", newline="\n")
            print(f"{version}: commit it on dev, and open the pull request into main")
        case ["check"]:
            if _split(log)[1]:
                raise SystemExit("entries are still under Unreleased: run python .github/scripts/release.py cut X.Y.Z")
        case ["notes"]:
            print(current(project), notes(log, current(project)), sep="\n")
        case _:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
