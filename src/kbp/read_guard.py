"""Catch a build step reading a data file it did not declare.

The incremental build skips a card, or a gameweek's fold, when the hash of its declared inputs is unchanged. That is
only safe if the declaration is complete: a step that also reads an undeclared file would keep showing a number from
the old version of that file. So while a step runs, every file it opens for reading is checked against what it
declared (an audit hook on `open`), and a read outside it fails the build, naming the file.

Code is not checked here (.py files: the module import closure is hashed instead), nor anything outside the data root
and the code tree (temporary files), nor the virtualenv and git internals.
"""

import os
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from kbp.paths import ROOT

SRC = Path(__file__).resolve().parents[1]
CODE_SUFFIXES = {".py", ".pyc", ".pyi", ".pth", ".typed"}
SKIP_PARTS = {".venv", ".git", "__pycache__", "site-packages"}
WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


class UndeclaredRead(Exception):
    """A step read data it did not declare; its cached result could go stale without anyone knowing."""

    def __init__(self, step: str, files: Iterable[Path]):
        self.step, self.files = step, sorted(files)
        super().__init__(f"{step} read files it does not declare: " + ", ".join(_show(f) for f in self.files))


def _show(p: Path) -> str:
    for base in (ROOT, SRC):
        if base in p.parents:
            return p.relative_to(base).as_posix()
    return str(p)


@dataclass
class Watch:
    step: str
    allowed: frozenset[Path]
    undeclared: set[Path] = field(default_factory=set)

    def see(self, p: Path) -> None:
        if p in self.allowed or p.suffix in CODE_SUFFIXES or SKIP_PARTS & set(p.parts):
            return
        if ROOT in p.parents or SRC in p.parents:
            self.undeclared.add(p)


_watches: list[Watch] = []


def is_read(mode: object, flags: object) -> bool:
    """True when an `open` audit event opens a file for reading only."""
    if isinstance(mode, str):
        return not set(mode) & set("wax+")
    return isinstance(flags, int) and not flags & WRITE_FLAGS


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if event != "open" or not _watches:
        return
    path, mode, flags = args
    if isinstance(path, str | bytes | os.PathLike) and is_read(mode, flags):
        p = Path(os.fsdecode(path)).resolve()
        for w in _watches:
            w.see(p)


@cache
def _install() -> None:
    """Listen to every `open` from now on. Once is enough, and an audit hook cannot be taken away again."""
    sys.addaudithook(_hook)


@contextmanager
def declared(step: str, files: Iterable[Path]) -> Iterator[Watch]:
    """Run the body, then raise UndeclaredRead if it read a data file not among `files`."""
    _install()
    w = Watch(step, frozenset(Path(f).resolve() for f in files))
    _watches.append(w)
    try:
        yield w
    finally:
        _watches.remove(w)
    if w.undeclared:
        raise UndeclaredRead(step, w.undeclared)
