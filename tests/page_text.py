"""What a page says, as lines of text to compare and to read in a diff: headings, sentences, table rows and chart
titles, with [good] or [bad] before words the page colours so. Drawings and scripts are left out, and of the panels that
are the same card for another week, table or manager only the one shown is read. Long tables keep their first rows and
the last."""

import os
from html.parser import HTMLParser

from tests.conftest import GOLDEN

BREAKS = {
    "p",
    "div",
    "li",
    "h1",
    "h2",
    "h3",
    "tr",
    "table",
    "summary",
    "section",
    "details",
    "ul",
    "ol",
    "button",
    "option",
    "label",
}
SKIPPED = {"script", "style", "svg", "iframe"}
VOID = {"br", "img", "input", "meta", "link", "hr", "col"}
MARKS = {
    "good": "[good] ",
    "bad": "[bad] ",
    "no-good": "[good] ",
    "no-bad": "[bad] ",
    "pace-cold": "[good] ",
    "pace-hot": "[bad] ",
}
AGAIN = {"lt-week", "lt-proj"}  # a panel for each week or table, one of them shown
FIRST_ROWS = 4


class _Reader(HTMLParser):
    def __init__(self, viewer: str) -> None:
        super().__init__()
        self.viewer = viewer
        self.lines: list[str] = []
        self.words: list[str] = []
        self.open: list[tuple[str, bool]] = []  # each open tag, and whether what is in it is left out
        self.rows: list[list[str]] = []  # the rows of each open table

    def _flush(self) -> None:
        line = " ".join("".join(self.words).split())
        self.words = []
        if line:
            (self.rows[-1] if self.rows else self.lines).append(line)

    def _breaks(self, tag: str) -> bool:
        """Whether a tag starts a new line; in a table only a row does."""
        return tag in BREAKS and (not self.rows or tag in ("tr", "table"))

    def _for_another(self, meant: str | None) -> bool:
        """Whether an element with this data-for is hidden from the viewer, as templates/page.js decides it."""
        return meant is not None and (not self.viewer if meant == "*" else meant != self.viewer)

    def handle_starttag(self, tag, attrs):
        given = dict(attrs)
        out = (self.open and self.open[-1][1]) or tag in SKIPPED
        out = out or ("hidden" in given and bool(AGAIN & set((given.get("class") or "").split())))
        out = out or self._for_another(given.get("data-for"))
        if tag not in VOID:
            self.open.append((tag, bool(out)))
        if out:
            if tag == "svg" and given.get("aria-label") and not any(left_out for _, left_out in self.open[:-1]):
                self.words.append(f"(chart: {given['aria-label']})")
            return
        if self._breaks(tag) or tag == "br":
            self._flush()
        if tag == "table":
            self.rows.append([])
        if tag in ("td", "th"):
            self.words.append(" | ")
        self.words += [MARKS[c] for c in (given.get("class") or "").split() if c in MARKS]

    def handle_endtag(self, tag):
        while self.open and self.open[-1][0] != tag:
            self.open.pop()
        if not self.open or self.open.pop()[1]:
            return
        if self._breaks(tag):
            self._flush()
        if tag == "table":
            rows = self.rows.pop()
            left = len(rows) - FIRST_ROWS - 2
            kept = [*rows[: FIRST_ROWS + 1], f"... {left} more rows", rows[-1]] if left > 0 else rows
            (self.rows[-1] if self.rows else self.lines).extend(kept)

    def handle_data(self, data):
        if not (self.open and self.open[-1][1]):
            self.words.append(data)


def read(html: str, viewer: str = "") -> str:
    """The text of a page as one manager sees it, or whoever has chosen no team; a line for each thing it says."""
    reader = _Reader(viewer)
    reader.feed(html)
    reader.close()
    reader._flush()
    return "\n".join(reader.lines) + "\n"


def approved(name, text):
    """Compare a page's text with tests/fixtures/golden/page_<name>.txt; KBP_UPDATE_GOLDEN=1 rewrites it to approve a
    change."""
    path = GOLDEN / f"page_{name}.txt"
    if os.environ.get("KBP_UPDATE_GOLDEN"):
        path.write_text(text, encoding="utf-8", newline="\n")
        return
    assert path.exists(), f"no golden file {path.name}: write it with KBP_UPDATE_GOLDEN=1, review it and commit it"
    assert text.splitlines() == path.read_text(encoding="utf-8").splitlines(), (
        f"the {name} page says something else; review it, then rerun with KBP_UPDATE_GOLDEN=1"
    )


def flowing(html: str) -> str:
    """Markup with every run of whitespace as one space, as a browser shows it: a template may break a line anywhere."""
    return " ".join(html.split())
