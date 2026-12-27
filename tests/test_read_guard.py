"""The read guard: a build step that reads a data file it did not declare fails, naming the file."""

import os

import pytest

from kbp import read_guard
from kbp.paths import ROOT


@pytest.fixture
def files():
    d = ROOT / "data" / "guard_test"
    d.mkdir(parents=True, exist_ok=True)
    a, b = d / "a.csv", d / "b.csv"
    a.write_text("a", encoding="utf-8")
    b.write_text("b", encoding="utf-8")
    yield a, b
    a.unlink()
    b.unlink()
    d.rmdir()


def test_declared_reads_pass(files):
    a, _ = files
    with read_guard.declared("step", [a]) as w:
        a.read_text(encoding="utf-8")
    assert w.undeclared == set()


def test_an_undeclared_read_fails_and_names_the_file(files):
    a, b = files
    with pytest.raises(read_guard.UndeclaredRead) as e, read_guard.declared("data:x", [a]):
        b.read_text(encoding="utf-8")
    assert e.value.files == [b.resolve()] and "data:x read files it does not declare: data/guard_test/b.csv" in str(
        e.value
    )


def test_writes_code_and_files_outside_the_data_root_are_not_reads_of_data(files, tmp_path):
    _, b = files
    with read_guard.declared("step", []):
        b.write_text("new", encoding="utf-8")
        (tmp_path / "scratch.txt").write_text("x", encoding="utf-8")
        (tmp_path / "scratch.txt").read_text(encoding="utf-8")
        open(read_guard.__file__, encoding="utf-8").close()


def test_only_watched_steps_are_checked(files):
    files[1].read_text(encoding="utf-8")  # no step running: nothing to check


def test_is_read_tells_reads_from_writes():
    assert read_guard.is_read("r", None) and read_guard.is_read("rb", None)
    assert (
        not read_guard.is_read("w", None) and not read_guard.is_read("r+", None) and not read_guard.is_read("ab", None)
    )
    assert read_guard.is_read(None, os.O_RDONLY) and not read_guard.is_read(None, os.O_WRONLY | os.O_CREAT)
    assert not read_guard.is_read(None, None)
