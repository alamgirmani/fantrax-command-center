"""Jinja environment. Autoescape is on, so values are escaped by default; the number filters
return Markup because they emit entities (&mdash;) on purpose."""

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup

from kbp.analytics import auction_ladder, auction_stages
from kbp.render import charts

TEMPLATES = Path(__file__).resolve().parent / "templates"
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def money(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"${round(n)}"


def fmt0(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{round(n):,}"


def f1(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{n:.1f}"


def f2(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{n:.2f}"


def signed0(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{n:+,.0f}"


def signed1(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{round(n, 1) or 0.0:+.1f}"  # never -0.0


def pct0(p: float | None) -> str:
    return Markup("&mdash;") if p is None else f"{p * 100:.0f}%"


def signed_money(n: float | None) -> str:
    """Whole-dollar delta with its sign; zero shows as a dash."""
    if not n:
        return Markup("&mdash;")
    return f"+${round(n)}" if n > 0 else f"-${round(abs(n))}"


def row_with(rows: Iterable[Mapping[str, Any]], key: str, value: Any) -> Mapping[str, Any] | None:
    """The first of some rows with this `value`, or None: a card then says what it says without one."""
    return next((r for r in rows if r[key] == value), None)


def having(rows: Iterable[Mapping[str, Any]], key: str, value: Any) -> list[Mapping[str, Any]]:
    """The rows whose list under `key` holds `value`."""
    return [r for r in rows if value in r[key]]


def nth(n: int) -> str:
    """A place as it is said: 1st, 2nd, 3rd, 11th."""
    return f"{n}{'th' if n % 100 in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def when(iso: str) -> str:
    """A deadline as the page says it: "Wed 23 Dec, 18:30" (English whatever the computer's language)."""
    t = datetime.fromisoformat(iso)
    return f"{DAYS[t.weekday()]} {t.day} {MONTHS[t.month - 1]}, {t:%H:%M}"


def pos_badge(pos: str, eligible: Sequence[str] | None = None) -> str:
    """Displayed position plus any other eligible positions (F/M). The displayed position is filtered out of
    the eligibility list: the two come from different source columns and can disagree on which is primary."""
    others = [e for e in (eligible or []) if e != pos]
    return Markup.escape(pos) if not others else Markup("/").join([Markup.escape(pos), *map(Markup.escape, others)])


def phase(key: str | None) -> Markup:
    """The phase the room was in, or should be in, as a small word beside a price; nothing where it is not known."""
    return Markup(' <span class="room-phase">{}</span>').format(auction_stages.TAGS[key]) if key else Markup("")


def make_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
        undefined=StrictUndefined,  # a field no board has stops the build; it does not print as nothing
    )
    env.filters.update(
        money=money,
        fmt0=fmt0,
        f1=f1,
        f2=f2,
        signed0=signed0,
        signed1=signed1,
        pct0=pct0,
        team=charts.team,
        signed_money=signed_money,
        pos_badge=pos_badge,
        when=when,
        nth=nth,
        row_with=row_with,
        having=having,
        worth=auction_ladder.worth,
        phase=phase,
    )
    env.globals.update(
        {
            f.__name__: f
            for f in (
                charts.bars,
                charts.ranges,
                charts.pairs,
                charts.shares,
                charts.lines,
                charts.scatter,
                charts.wash,
            )
        }
    )
    return env


ENV = make_env()
