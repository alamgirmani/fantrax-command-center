"""Deal the tests into N groups that take about as long as each other, for CI to run on N machines at once
(`pytest --shard 2/4`). Every test lands in exactly one group, whatever is added: SECONDS only balances them."""

from collections.abc import Iterable

# Seconds measured on GitHub's machines, for the units that take long enough to matter; anything not listed counts as DEFAULT.
# Each CI group prints its slowest tests: refresh these when one group runs well behind the others.
DEFAULT = 2
SECONDS = {
    "cards": 125,
    "test_build.py::test_an_unchanged_card_is_skipped_and_force_rebuilds_every_one": 102,
    "test_replay.py": 100,
    "test_build.py::test_a_changed_input_rebuilds_its_card_and_everything_built_on_it": 75,
    "test_build.py::test_the_built_shell_passes_the_guards": 68,
    "test_build.py::test_every_target_writes_its_output": 48,
    "test_cli.py": 45,
    "test_weekly.py": 45,
    "test_state.py": 35,
    "test_build.py::test_a_lost_output_is_rebuilt_even_when_its_stamp_matches": 30,
    "test_build.py::test_outputs_no_current_card_produces_are_deleted": 30,
    "test_build.py::test_a_card_that_reads_an_undeclared_file_fails_the_build_and_leaves_no_stamp": 30,
    "test_matchup_backtest.py": 21,
    "test_shell.py": 20,
    "test_migrations.py": 15,
    "test_build.py::test_the_state_is_folded_from_checkpoints_and_force_drops_them": 12,
    "test_catch_up.py": 12,
    "test_forecasts.py": 8,
    "test_invariants.py": 8,
    "test_quality.py": 8,
}


def unit(file: str, test: str, card_files: set[str]) -> str:
    """What has to stay together: a file, as its tests share fixtures; every file that uses `board_data`, which takes
    a minute to compute once; and, in test_build.py, each test on its own, as they are slow and share nothing."""
    if file in card_files:
        return "cards"
    return f"{file}::{test}" if file == "test_build.py" else file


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
