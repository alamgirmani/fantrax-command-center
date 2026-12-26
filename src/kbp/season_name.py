"""Season names. A season is written "2026-27" in config/league.yaml and in folder names, and "2627" (its code) inside
file names. config/league.yaml is the one place that says which season is on; everything else is worked out from it."""

import re

_NAME = re.compile(r"(\d{4})-(\d{2})")


def checked(name: str) -> str:
    """`name` if it is a season ("2026-27"), else a ValueError that says what one looks like."""
    m = _NAME.fullmatch(name)
    if m is None or int(m.group(2)) != (int(m.group(1)) + 1) % 100:
        raise ValueError(f"config/league.yaml: season must look like 2026-27, not {name!r}")
    return name


def starting(year: int) -> str:
    """The season that starts in `year`: 2026 is 2026-27."""
    return f"{year}-{(year + 1) % 100:02d}"


def after(name: str) -> str:
    """The season after `name`: 2026-27 -> 2027-28."""
    return starting(int(name[:4]) + 1)


def before(name: str) -> str:
    """The season before `name`: 2026-27 -> 2025-26."""
    return starting(int(name[:4]) - 1)


def code(name: str) -> str:
    """How a season is written inside file names: 2026-27 -> 2627."""
    return name[2:4] + name[5:]


def named(short: str) -> str:
    """The season a code stands for: 2627 -> 2026-27."""
    return starting(2000 + int(short[:2]))
