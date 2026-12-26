"""Cutting a release (.github/scripts/release.py): the changelog and the version move together, and nothing is lost."""

import importlib.util
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOG = """# Changelog

## [Unreleased]

### Fixed
- one
  on two lines

### Added
- two

### Fixed
- three

## [0.3.0] - 2026-11-11

### Added
- old
"""
PROJECT = '[project]\nname = "kbp"\nversion = "0.3.0"\n'


@pytest.fixture(scope="module")
def rel():
    spec = importlib.util.spec_from_file_location("release", ROOT / ".github" / "scripts" / "release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_entries_move_under_the_version_one_heading_of_each_kind(rel):
    log, project = rel.cut(LOG, PROJECT, "0.4.0", date(2026, 12, 27))
    assert log == (
        "# Changelog\n\n## [Unreleased]\n\n## [0.4.0] - 2026-12-27\n\n### Added\n- two\n\n"
        "### Fixed\n- one\n  on two lines\n- three\n\n## [0.3.0] - 2026-11-11\n\n### Added\n- old\n"
    )
    assert rel.current(project) == "0.4.0"
    assert rel.notes(log, "0.4.0").startswith("### Added\n- two") and rel.notes(log, "0.3.0") == "### Added\n- old"


@pytest.mark.parametrize("version", ["0.3.0", "0.2.9", "0.4", "next"])
def test_a_version_comes_after_the_last(rel, version):
    with pytest.raises(SystemExit, match="does not come after"):
        rel.cut(LOG, PROJECT, version, date(2026, 12, 27))


def test_main_only_gets_what_has_a_version(rel, tmp_path, monkeypatch):
    monkeypatch.setattr(rel, "ROOT", tmp_path)
    (tmp_path / "CHANGELOG.md").write_text(LOG, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(PROJECT, encoding="utf-8")
    with pytest.raises(SystemExit, match="still under Unreleased"):
        rel.main(["check"])
    rel.main(["cut", "0.10.0"])
    rel.main(["check"])
    with pytest.raises(SystemExit, match="nothing is under Unreleased"):
        rel.main(["cut", "0.11.0"])
    with pytest.raises(SystemExit, match="under no heading: - loose"):
        rel.cut(LOG.replace("### Fixed\n- one", "- loose\n\n### Fixed\n- one"), PROJECT, "0.4.0", date(2026, 12, 27))
    with pytest.raises(SystemExit, match=r"no entries for 9\.9\.9"):
        rel.notes(LOG, "9.9.9")


def test_no_entry_of_the_real_changelog_is_lost(rel):
    """Cut as it stands, or with an entry added when nothing is waiting."""
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    if not rel._split(log)[1]:
        log = log.replace(rel.UNRELEASED, f"{rel.UNRELEASED}\n### Added\n- something\n", 1)
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    after, _ = rel.cut(log, project, "99.0.0", date(2026, 12, 27))
    kept = [line for line in log.splitlines() if line and not line.startswith("#")]
    assert sorted(line for line in after.splitlines() if line and not line.startswith("#")) == sorted(kept)
