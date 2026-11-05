"""Jinja environment. Autoescape is on, so values are escaped by default; the number filters
return Markup because they emit entities (&mdash;) on purpose."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from kbp import league
from kbp.analytics import movement

TEMPLATES = Path(__file__).resolve().parent / "templates"


def money(n):
    return Markup("&mdash;") if n is None else f"${round(n)}"


def dpp(n):
    """Keeps cents: $/pt is routinely under $1 and would round to $0 under money()."""
    return Markup("&mdash;") if n is None else f"${n:.2f}"


def fmt0(n):
    return Markup("&mdash;") if n is None else f"{round(n):,}"


def f1(n):
    return Markup("&mdash;") if n is None else f"{n:.1f}"


def f2(n):
    return Markup("&mdash;") if n is None else f"{n:.2f}"


def signed1(n):
    return Markup("&mdash;") if n is None else f"{n:+.1f}"


def pct0(p):
    return Markup("&mdash;") if p is None else f"{p * 100:.0f}%"


def user_row(name):
    return Markup(" style='font-weight:700;'") if name == league.USER_MGR else Markup("")


def signed_money(n):
    """Whole-dollar delta with its sign; zero shows as a dash."""
    if not n:
        return Markup("&mdash;")
    return f"+${round(n)}" if n > 0 else f"-${round(abs(n))}"


def pos_badge(pos, eligible=None):
    """Displayed position plus any other eligible positions (F/M). The displayed position is filtered out of
    the eligibility list: the two come from different source columns and can disagree on which is primary."""
    others = [e for e in (eligible or []) if e != pos]
    return Markup.escape(pos) if not others else Markup("/").join([Markup.escape(pos), *map(Markup.escape, others)])


def verdict_color(verdict):
    return movement.VERDICT_COLOR.get(verdict, "var(--text-secondary)")


def make_env():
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
    )
    return env


ENV = make_env()
