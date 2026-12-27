"""Deal the tests into N groups that take about as long as each other, for CI to run on N machines at once
(`pytest --shard 2/4`). Every test lands in exactly one group, whatever is added: SECONDS only balances them."""

from collections.abc import Iterable

# Seconds measured with four groups running side by side, for the units that take long enough to matter; anything not
# listed counts as DEFAULT. Each CI group prints its slowest tests: refresh these when one group runs well behind the
# others.
DEFAULT = 2
SECONDS = {
    "cards": 152,
    "test_build.py": 140,
    "test_replay.py": 107,
    "test_weekly.py": 63,
    "test_matchup_backtest.py": 51,
    "test_cli.py": 48,
    "test_first_weeks.py": 15,
    "test_simulator.py": 18,
    "test_page_scripts.py": 25,
    "test_state.py": 35,
    "test_forecasts.py": 19,
    "test_migrations.py": 19,
    "test_quality.py": 11,
    "test_golden.py": 10,
    "test_invariants.py": 9,
    "test_catch_up.py": 8,
    "test_charts.py": 5,
}


def unit(file: str, card_files: set[str]) -> str:
    """What has to stay together: a file, as its tests share fixtures and what they built; and every file that uses
    `board_data`, which takes a minute to compute once."""
    return "cards" if file in card_files else file


def deal(units: Iterable[str], n: int) -> dict[str, int]:
    """{unit: group 1..n}: the longest unit first, each to the group with the least to do."""
    load = [0] * n
    out: dict[str, int] = {}
    for u in sorted(set(units), key=lambda u: (-SECONDS.get(u, DEFAULT), u)):
        i = load.index(min(load))
        load[i] += SECONDS.get(u, DEFAULT)
        out[u] = i + 1
    return out


def parse(text: str) -> tuple[int, int]:
    """'2/4' -> (2, 4)."""
    k, n = (int(x) for x in text.split("/"))
    if not 1 <= k <= n:
        raise ValueError(f"--shard {text}: want K/N with 1 <= K <= N")
    return k, n
