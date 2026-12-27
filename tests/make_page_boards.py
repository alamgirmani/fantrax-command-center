"""Freeze the boards the pages are tested on: `kbp build`, then `python tests/make_page_boards.py`.

Writes tests/fixtures/page_boards.json.gz from build/data. The frozen inputs (make_fixture.py) stop at GW9 and lack a
season of stats, so several boards are empty on them, and what is computed can differ in a last digit from one computer
to another. These are the boards of a real build, all of them full, and the same everywhere: a page rendered from them
says the same words on every computer. Freeze them again when a board gains or loses something a page reads
(tests/test_page_text.py says so), and approve the pages' new text with KBP_UPDATE_GOLDEN=1."""

import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "page_boards.json.gz"


def freeze(folder: Path, out: Path = OUT) -> int:
    """The boards of a build, written as one file; how many there were."""
    boards = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(folder.glob("*.json"))}
    text = json.dumps(boards, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    out.write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    return len(boards)


def load(path: Path = OUT) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))


if __name__ == "__main__":
    n = freeze(ROOT / "build" / "data")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB, {n} boards)")
