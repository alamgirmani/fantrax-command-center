"""The charts every tab draws with, called from the templates: horizontal bars, ranges, pairs, stacked shares, lines
and scatters. Each takes the board's own rows and the names of the fields to draw, so a chart can only show numbers a
board computed. The value is always written beside its mark and the table stays on the page; a mark's details are in
`data-tip`, which templates/page.js shows. The styles are in design_system.css (`.ch-`).

A field is a dotted path into a row ("draft.over"). Rows without the value are left out."""

import math
from collections.abc import Callable, Mapping, Sequence
from itertools import chain
from typing import Any, Final

from markupsafe import Markup, escape

type Rows = Sequence[Mapping[str, Any]]

WIDTH, HEIGHT = 720, 300
PLOT: Final = (46, 700, 14, 268)  # left, right, top, bottom
CLOSE: Final = 13  # labels nearer than this, up and down, are moved apart

FORMATS: Final[Mapping[str, Callable[[float], str]]] = {
    "0": lambda v: f"{v:,.0f}",
    "1": lambda v: f"{v:.1f}",
    "2": lambda v: f"{v:.2f}",
    "%": lambda v: f"{v * 100:.0f}%",
    "$": lambda v: f"${v:,.0f}",
    "+1": lambda v: f"{v:+.1f}",
    "+0": lambda v: f"{v:+,.0f}",
    "+2": lambda v: f"{v:+.2f}",
}


def field(row: Mapping[str, Any], path: str) -> Any:
    """The value at a dotted path, None from where a part of it is None. A name no row has is an error, not a gap."""
    value: Any = row
    for part in path.split("."):
        value = None if value is None else value[part]
    return value


def _having(rows: Rows, *paths: str) -> list[Mapping[str, Any]]:
    return [r for r in rows if all(field(r, p) is not None for p in paths)]


def team(name: Any) -> str:
    """The mark of what belongs to a manager's team: templates/page.js makes it stand out for whoever has chosen it."""
    return Markup(f' data-mgr="{escape(name)}"') if name else Markup("")


def _row(name: Any, pick: bool, track: str, value: str, tip: str) -> str:
    mark = team(name) if pick else ""
    return (
        f'<div class="ch-row"{mark} data-tip="{escape(tip)}"><span class="ch-name">{escape(name)}</span>'
        f'<span class="ch-track">{track}</span><span class="ch-value">{escape(value)}</span></div>'
    )


def _box(kind: str, title: str, inside: str, key: str = "") -> Markup:
    return Markup(  # every value inside has been escaped above
        f'<div class="ch {kind}" role="group" aria-label="{escape(title)}">'
        f'<p class="ch-title">{escape(title)}</p>{key}{inside}</div>'
    )


def _key(names: Sequence[str]) -> str:
    keys = "".join(f'<span><i class="ch-s{k}"></i>{escape(n)}</span>' for k, n in enumerate(names, 1))
    return f'<p class="ch-key">{keys}</p>'


def bars(
    rows: Rows, name: str, value: str, title: str, fmt: str = "1", pick: bool = False, tip: str | None = None
) -> Markup:
    """One bar a row from a shared zero; below zero it runs the other way in the other colour. With `pick` the
    rows are managers: the one whose team is chosen keeps the colour and the others step back. `tip` is a field with
    the words to show for a row."""
    kept, show = _having(rows, value), FORMATS[fmt]
    if not kept:
        return Markup("")
    values = [float(field(r, value)) for r in kept]
    low, high = min(0.0, *values), max(0.0, *values)
    span, out = (high - low) or 1.0, []
    for r, v in zip(kept, values, strict=True):
        left, wide = (min(v, 0.0) - low) / span * 100, abs(v) / span * 100
        side = " down" if v < 0 else ""
        track = f'<i class="ch-bar{side}" style="left:{left:.1f}%;width:{wide:.1f}%"></i>'
        if low < 0:
            track += f'<i class="ch-zero" style="left:{-low / span * 100:.1f}%"></i>'
        words = field(r, tip) if tip else None
        out.append(_row(field(r, name), pick, track, show(v), words or f"{field(r, name)}: {show(v)}"))
    return _box("ch-bars" + (" pick" if pick else ""), title, "".join(out))


def _scale(values: Sequence[float]) -> Callable[[Any], float]:
    """Where a value lies, in percent, on a line that holds every one of `values` and zero."""
    first = min(0.0, *values)
    span = (max(values) - first) or 1.0
    return lambda v: (float(v) - first) / span * 100


def ranges(
    rows: Rows,
    name: str,
    low: str,
    middle: str,
    high: str,
    title: str,
    fmt: str = "0",
    pick: bool = False,
    now: str | None = None,
    likely: tuple[str, str] | None = None,
) -> Markup:
    """A band from `low` to `high` with a dot at `middle`; `now` adds a mark for where the row stands today, and
    `likely` a darker band between two more fields, the range that holds half the time."""
    kept, show = _having(rows, low, middle, high), FORMATS[fmt]
    if not kept:
        return Markup("")
    at, out = _scale([float(field(r, p)) for r in kept for p in (low, high, *([now] if now else []))]), []
    for r in kept:
        (a, m, b), who = (field(r, p) for p in (low, middle, high)), field(r, name)

        def band(kind: str, c: float, d: float) -> str:
            return f'<i class="{kind}" style="left:{at(c):.1f}%;width:{at(d) - at(c):.1f}%"></i>'

        track, tip = band("ch-band", a, b), f"{who}: {show(m)}, most likely {show(a)} to {show(b)}"
        if likely:
            c, d = (field(r, p) for p in likely)
            track += band("ch-likely", c, d)
            tip = f"{who}: {show(m)}; {show(c)} to {show(d)} half the time, {show(a)} to {show(b)} four times in five"
        track += f'<i class="ch-dot" style="left:{at(m):.1f}%"></i>'
        if now:
            track += f'<i class="ch-now" style="left:{at(field(r, now)):.1f}%"></i>'
            tip += f"; {show(field(r, now))} now"
        out.append(_row(who, pick, track, show(m), tip))
    return _box("ch-ranges", title, "".join(out))


def pairs(
    rows: Rows, name: str, one: str, two: str, names: tuple[str, str], title: str, fmt: str = "1", lead: bool = False
) -> Markup:
    """Two dots a row joined by a line, on one scale from zero. At the end, how far two is past one; with `lead`, how
    far one is past two."""
    kept, show = _having(rows, one, two), FORMATS[fmt]
    if not kept:
        return Markup("")
    top, out = max(max(float(field(r, one)), float(field(r, two)), 0.0) for r in kept) or 1.0, []
    for r in kept:
        a, b = float(field(r, one)), float(field(r, two))
        x, y = max(a, 0) / top * 100, max(b, 0) / top * 100
        track = (
            f'<i class="ch-join" style="left:{min(x, y):.1f}%;width:{abs(y - x):.1f}%"></i>'
            f'<i class="ch-dot ch-s1" style="left:{x:.1f}%"></i><i class="ch-dot ch-s2" style="left:{y:.1f}%"></i>'
        )
        tip = f"{field(r, name)}: {names[0]} {show(a)}, {names[1]} {show(b)}"
        gap = a - b if lead else b - a
        out.append(
            _row(
                field(r, name), False, track, ("-" if gap < 0 and show(-gap) != show(0) else "+") + show(abs(gap)), tip
            )
        )
    return _box("ch-pairs", title, "".join(out), _key(names))


def shares(rows: Rows, name: str, parts: Sequence[tuple[str, str]], title: str) -> Markup:
    """One full-width bar a row split into its shares (up to three), each written inside where it fits."""
    kept, out = _having(rows, *(p for p, _ in parts)), []
    if not kept:
        return Markup("")
    for r in kept:
        told = [(float(field(r, p)), n) for p, n in parts]
        split = "".join(
            f'<i class="ch-part ch-s{k}" style="flex:{v:.4f}">{f"{v:.0%}" if v >= 0.12 else ""}</i>'
            for k, (v, _) in enumerate(told, 1)
            if v > 0
        )
        out.append(
            _row(field(r, name), False, split, "", f"{field(r, name)}: " + ", ".join(f"{n} {v:.0%}" for v, n in told))
        )
    return _box("ch-shares", title, "".join(out), _key([n for _, n in parts]))


def _ticks(low: float, high: float) -> list[float]:
    """Two to six round numbers from below `low` to above `high`; one value alone still gets an axis."""
    step = 10 ** math.floor(math.log10((high - low) or 1.0))
    step = next(s for s in (step / 5, step / 2, step, 2 * step, 5 * step) if (high - low) / s <= 5)
    first = math.floor(low / step)
    return [first * step + k * step for k in range(max(math.ceil(high / step) - first, 1) + 1)]


class _Axes:
    """The plot area of an SVG chart: where a value goes, and its grid."""

    def __init__(self, xs: Sequence[float], ys: Sequence[float]) -> None:
        self.across, self.up = _ticks(min(xs), max(xs)), _ticks(min(ys), max(ys))

    def x(self, v: float) -> float:
        return round(PLOT[0] + (v - self.across[0]) / (self.across[-1] - self.across[0]) * (PLOT[1] - PLOT[0]), 1)

    def y(self, v: float) -> float:
        return round(PLOT[3] - (v - self.up[0]) / (self.up[-1] - self.up[0]) * (PLOT[3] - PLOT[2]), 1)

    def grid(self, fx: str, fy: str, xname: str, yname: str) -> str:
        rows = "".join(
            f'<line x1="{PLOT[0]}" x2="{PLOT[1]}" y1="{self.y(v)}" y2="{self.y(v)}" class="ch-grid"/>'
            f'<text x="{PLOT[0] - 6}" y="{self.y(v) + 4}" text-anchor="end">{FORMATS[fy](v)}</text>'
            for v in self.up
        )
        columns = "".join(
            f'<text x="{self.x(v)}" y="{PLOT[3] + 15}" text-anchor="middle">{FORMATS[fx](v)}</text>'
            for v in self.across
        )
        return (
            f'{rows}{columns}<text x="{PLOT[1]}" y="{HEIGHT - 3}" text-anchor="end">{escape(xname)}</text>'
            f'<text x="{PLOT[0]}" y="10">{escape(yname)}</text>'
        )


def _drawing(kind: str, title: str, inside: str, key: str = "") -> Markup:
    svg = f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="{escape(title)}">{inside}</svg>'
    return _box(kind, title, f'<div class="ch-scroll">{svg}</div>', key)


def _line(axes: _Axes, s: Mapping[str, Any], look: str, fmt: str, xname: str) -> str:
    """One line with a dot to point at for each of its values."""
    spots = [(axes.x(x), axes.y(y), x, y) for x, y in s["points"]]
    dots = "".join(
        f'<circle class="ch-point {look}" cx="{px}" cy="{py}" r="4" '
        f'data-tip="{escape(s["name"])}: {FORMATS[fmt](y)} ({escape(xname)} {x})"/>'
        for px, py, x, y in spots
    )
    path = " ".join(f"{px},{py}" for px, py, _, _ in spots)
    return f'<polyline class="ch-line {look}" points="{path}"/>{dots}'


def lines(series: Rows, xname: str, yname: str, title: str, fmt: str = "0", pick: bool = False) -> Markup:
    """{name, points: [(x, y), ...]} drawn as lines. With `pick` the lines are managers': the one whose team is
    chosen is in colour and the rest are grey, told apart by pointing at them; without, up to three lines each have a
    colour and a key."""
    drawn = [s for s in series if s["points"]]
    if not drawn:
        return Markup("")
    axes = _Axes(*zip(*chain.from_iterable(s["points"] for s in drawn), strict=True))
    grid = axes.grid("0", fmt, xname, yname)
    if not pick:
        inside = "".join(_line(axes, s, f"ch-l{k}", fmt, xname) for k, s in enumerate(drawn, 1))
        return _drawing("ch-lines", title, grid + inside, _key([s["name"] for s in drawn]))
    inside = "".join(f"<g{team(s['name'])}>{_line(axes, s, 'ch-rest', fmt, xname)}</g>" for s in drawn)
    key = '<span><i class="ch-s1"></i><b data-viewer-name></b></span><span><i class="ch-s2"></i>everybody else</span>'
    return _drawing("ch-lines pick", title, grid + inside, f'<p class="ch-key" data-for="*" hidden>{key}</p>')


type _Box = tuple[float, float, float]  # what a word or a dot takes up: its left edge, height and right edge


def _clear(y: float, step: float, left: float, right: float, taken: Sequence[_Box]) -> float:
    """The height nearest to `y`, a `step` at a time, where nothing `taken` lies between `left` and `right`."""
    near = [h for a, h, b in taken if a < right and left < b]
    return next((at for at in (y + k * step for k in range(5)) if all(abs(h - at) >= CLOSE for h in near)), y)


def _quarters(axes: _Axes, middle: tuple[float, float], corners: Sequence[str], taken: Sequence[_Box]) -> str:
    """The two lines that split a scatter, and the name of each quarter in its corner, moved in where a name or a dot
    is in the way."""
    mx, my, (left, right, top, bottom) = axes.x(middle[0]), axes.y(middle[1]), PLOT
    out = "".join(
        f'<line x1="{a}" x2="{b}" y1="{c}" y2="{d}" class="ch-half"/>'
        for a, b, c, d in ((mx, mx, top, bottom), (left, right, my, my))
    )
    at = [(x, y, step) for y, step in ((top + 12, CLOSE), (bottom - 6, -CLOSE)) for x in (left + 6, right)]
    for (x, y, step), words in zip(at, corners, strict=False):
        end, start = ("end", x - 7 * len(words)) if x == right else ("start", x)
        height = _clear(y, step, start, start + 7 * len(words), taken)
        out += f'<text x="{x}" y="{height}" text-anchor="{end}" class="ch-corner">{escape(words)}</text>'
    return out


def _ways(x: float, y: float, wide: float) -> list[tuple[_Box, str]]:
    """The places a name `wide` can have by its dot, the nearest first, each with the end that is by the dot; only those
    inside the plot, if there are any."""
    ways = [
        ((at, y + row * CLOSE, at + wide), end)
        for row in (0, 1, -1, 2, -2, 3, -3)
        for at, end in ((x, "start"), (x - 16 - wide, "end"))
    ]
    left, right, top, bottom = PLOT
    return [w for w in ways if left <= w[0][0] and w[0][2] <= right + 6 and top <= w[0][1] <= bottom + 4] or ways


def _beside(spots: Sequence[tuple[float, float, str]]) -> list[tuple[_Box, str]]:
    """Where the name of each dot goes: what it takes up, and the end of it that is by the dot. Right of the dot where
    that is free, else left of it, else a row or more down or up; where nothing is free, over the fewest others."""
    taken = [_dot(x, y) for x, y, _who in spots]
    out: dict[int, tuple[_Box, str]] = {}
    for i, (x, y, who) in sorted(enumerate(spots), key=lambda s: (s[1][1], s[1][0])):
        out[i] = min(_ways(x, y, 7 * len(who)), key=lambda w: sum(_over(w[0], t) for t in taken))
        taken.append(out[i][0])
    return [out[i] for i in range(len(spots))]


def _dot(x: float, y: float) -> _Box:
    """What the dot of a name that starts at `x` takes up."""
    return x - 14, y, x - 2


def _taken(spots: Sequence[tuple[float, float, str]], places: Sequence[tuple[_Box, str]]) -> list[_Box]:
    """What the dots and their names take up."""
    return [*(_dot(x, y) for x, y, _who in spots), *(box for box, _end in places)]


def _over(a: _Box, b: _Box) -> bool:
    """Whether two would print over each other; rounding can leave two that just clear a hair closer than CLOSE."""
    return abs(a[1] - b[1]) < CLOSE - 1e-6 and a[0] < b[2] and b[0] < a[2]


def _spot(at: tuple[float, float, str], place: tuple[_Box, str], tip: str, mine: str) -> tuple[str, str]:
    """A dot's name and the dot."""
    (x, y, who), ((left, height, right), end) = at, place
    where = f'x="{right:.1f}" text-anchor="end"' if end == "end" else f'x="{left:.1f}"'
    return (
        f'<text class="ch-who"{mine} {where} y="{height:.1f}">{escape(who)}</text>',
        f'<circle class="ch-spot"{mine} cx="{x - 8:.1f}" cy="{y - 4:.1f}" r="5" data-tip="{escape(tip)}"/>',
    )


def scatter(
    rows: Rows,
    name: str,
    x: str,
    y: str,
    xname: str,
    yname: str,
    title: str,
    fmt: tuple[str, str] = ("1", "1"),
    pick: bool = False,
    middle: tuple[float, float] | None = None,
    corners: Sequence[str] = (),
) -> Markup:
    """A named dot a row. `middle` draws the two lines that split the plot, and `corners` names its quarters: top left,
    top right, bottom left, bottom right. With `pick` the dots are managers, as in `bars`."""
    kept = _having(rows, x, y)
    if not kept:
        return Markup("")
    axes = _Axes([float(field(r, x)) for r in kept], [float(field(r, y)) for r in kept])
    out = axes.grid(*fmt, xname, yname)
    spots = [(axes.x(float(field(r, x))) + 8, axes.y(float(field(r, y))) + 4, str(field(r, name))) for r in kept]
    places, drawn = _beside(spots), []
    out += _quarters(axes, middle, corners, _taken(spots, places)) if middle else ""
    for r, at, place in zip(kept, spots, places, strict=True):
        tip = f"{at[2]}: {xname} {FORMATS[fmt[0]](field(r, x))}, {yname} {FORMATS[fmt[1]](field(r, y))}"
        drawn.append(_spot(at, place, tip, team(at[2]) if pick else ""))
    out += "".join(chain(*zip(*drawn, strict=True)))  # every name, then every dot, so no name hides a dot
    return _drawing("ch-scatter" + (" pick" if pick else ""), title, out)


def wash(value: float | None, most: float = 1.0) -> Markup:
    """The style of a table cell shaded by its value, as deep as it is far from zero."""
    if not value:
        return Markup("")
    deep = f"{min(abs(value) / most, 1.0) * 55:.0f}"
    return Markup("") if deep == "0" else Markup(f' style="--{"up" if value > 0 else "dn"}:{deep}%"')
