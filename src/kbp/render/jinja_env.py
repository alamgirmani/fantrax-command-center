"""Jinja environment. Autoescape is on, so values are escaped by default; the number filters
return Markup because they emit entities (&mdash;) on purpose."""

from collections.abc import Sequence
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from kbp.analytics import timeline

TEMPLATES = Path(__file__).resolve().parent / "templates"


def money(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"${round(n)}"


def dpp(n: float | None) -> str:
    """Keeps cents: $/pt is routinely under $1 and would round to $0 under money()."""
    return Markup("&mdash;") if n is None else f"${n:.2f}"


def fmt0(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{round(n):,}"


def f1(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{n:.1f}"


def f2(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{n:.2f}"


def signed1(n: float | None) -> str:
    return Markup("&mdash;") if n is None else f"{n:+.1f}"


def pct0(p: float | None) -> str:
    return Markup("&mdash;") if p is None else f"{p * 100:.0f}%"


def user_row(name: str, user: str) -> str:
    """Bold the row of the user's own team; `user` is the league's user team, passed in by the page."""
    return Markup(" style='font-weight:700;'") if name == user else Markup("")


def signed_money(n: float | None) -> str:
    """Whole-dollar delta with its sign; zero shows as a dash."""
    if not n:
        return Markup("&mdash;")
    return f"+${round(n)}" if n > 0 else f"-${round(abs(n))}"


def pos_badge(pos: str, eligible: Sequence[str] | None = None) -> str:
    """Displayed position plus any other eligible positions (F/M). The displayed position is filtered out of
    the eligibility list: the two come from different source columns and can disagree on which is primary."""
    others = [e for e in (eligible or []) if e != pos]
    return Markup.escape(pos) if not others else Markup("/").join([Markup.escape(pos), *map(Markup.escape, others)])


def verdict_color(verdict: str) -> str:
    return timeline.VERDICT_COLOR.get(verdict, "var(--text-secondary)")


PACE_COLOR = {
    "holding": "var(--status-good)",
    "diverging": "var(--status-critical)",
    "mixed": "var(--text-secondary)",
    "no-signal": "var(--text-muted)",
    "early": "var(--text-muted)",
}


def pace_color(tag: str) -> str:
    return PACE_COLOR.get(tag, "var(--text-secondary)")


def ordinal(n: int) -> str:
    """The suffix for a rank: 1 -> st, 2 -> nd, 11 -> th."""
    if 10 <= n % 100 <= 20:
        return "th"
    return {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def an_or_a(n: int) -> str:
    """Article for a number read aloud: an 8-spot, an 11-spot, an 18-spot jump; a 3-spot jump."""
    return "an" if str(n).startswith(("8", "11", "18")) else "a"


def make_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )
    env.filters.update(
        money=money,
        dpp=dpp,
        fmt0=fmt0,
        f1=f1,
        f2=f2,
        signed1=signed1,
        pct0=pct0,
        user_row=user_row,
        signed_money=signed_money,
        pos_badge=pos_badge,
        verdict_color=verdict_color,
        pace_color=pace_color,
        ordinal=ordinal,
        an_or_a=an_or_a,
    )
    return env


ENV = make_env()
