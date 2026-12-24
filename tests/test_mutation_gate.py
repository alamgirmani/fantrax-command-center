"""The nightly mutation gate's arithmetic."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("mutation_gate", Path(__file__).with_name("mutation_gate.py"))
assert _spec and _spec.loader
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)


def test_the_ratio_counts_every_mutant_a_test_could_judge_and_nothing_else():
    assert gate.kill_ratio({"killed": 90, "survived": 10, "no_tests": 500}) == 0.9
    assert gate.kill_ratio({"killed": 8, "survived": 0, "timeout": 1, "suspicious": 1}) == 0.8
    assert gate.kill_ratio({"no_tests": 4}) == 1.0
