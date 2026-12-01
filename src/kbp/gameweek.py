"""Gameweek labels in one place. The exports and the state spell a gameweek several ways ("GW10", "10", 10),
so every conversion goes through here instead of a private regex per module."""

import re
from collections.abc import Iterable
from typing import Any

from kbp.records import GwLabel


def number(label: Any) -> int | None:
    """The gameweek number in a label ("GW10", "gw10", "10", 10), or None when there is none."""
    m = re.search(r"\d+", "" if label is None else str(label))
    return int(m.group()) if m else None


def label(n: int) -> GwLabel:
    """The state's spelling of gameweek n: "GW10"."""
    return GwLabel(f"GW{n}")


def canonical(value: Any) -> GwLabel | None:
    """ "2" or 2 -> "GW2"; an existing label is returned in canonical form; blank/None -> None; text with no
    number comes back stripped and unchanged, so callers can tell it was not a gameweek."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    n = number(text)
    return label(n) if n is not None else GwLabel(text)


def sort_key(label_: Any) -> tuple[bool, int]:
    """Sort labels numerically ("GW10" after "GW2"); labels with no number sort last."""
    n = number(label_)
    return (n is None, n or 0)


def spans(labels: Iterable[Any]) -> list[int]:
    """How many gameweeks each snapshot covers: its number less the previous snapshot's (the first counts from
    zero). A snapshot taken after a skipped week covers more than one, so its change is a total over several
    gameweeks, not one week's. A label with no number covers one."""
    out, previous = [], 0
    for label_ in labels:
        n = number(label_)
        out.append(1 if n is None else max(n - previous, 1))
        previous = previous if n is None else n
    return out
