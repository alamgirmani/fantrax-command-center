"""Jinja environment. Autoescape is on, so values are escaped by default; the number filters
return Markup because they emit entities (&mdash;) on purpose."""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

from kbp import league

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


def signed1(n):
    return Markup("&mdash;") if n is None else f"{n:+.1f}"


def pct0(p):
    return Markup("&mdash;") if p is None else f"{p * 100:.0f}%"


def user_row(name):
    return Markup(" style='font-weight:700;'") if name == league.USER_MGR else Markup("")


def make_env():
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=False,
    )
    env.filters.update(money=money, dpp=dpp, fmt0=fmt0, f1=f1, signed1=signed1, pct0=pct0, user_row=user_row)
    return env


ENV = make_env()
