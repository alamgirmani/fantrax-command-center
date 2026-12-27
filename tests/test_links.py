"""Whether a gap or a likeness is more than luck makes (kbp.analytics.links), and the colours in their order."""

import numpy as np
import pytest

from kbp.analytics import links
from kbp.render.tabs import behaviour


def test_managers_are_apart_only_when_luck_would_not_set_them_so():
    rng = np.random.default_rng(1)
    alike = [rng.normal(2, 3, 20).tolist() for _ in range(9)]
    assert links.apart(alike) > links.SURE  # everybody gains, nobody more than the others
    assert links.apart([*alike, rng.normal(12, 3, 20).tolist()]) < links.SURE
    assert links.apart([[1.0] * (links.LEAST - 1), [2.0, 3.0] * links.LEAST]) is None


def test_a_habit_comes_back_when_every_season_agrees_with_the_next():
    assert links.chance([1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6]) == pytest.approx(0)
    assert links.chance([1, 1, 1], [1, 2, 3]) is None and links.chance([1, 2], [1, 2]) is None
    assert links.comes_back([(0.8, 0.01), (0.7, links.SURE)])
    assert not links.comes_back([(0.8, 0.01), (0.7, 0.06)]) and not links.comes_back([(-0.8, 0.01)])
    assert not links.comes_back([]) and not links.comes_back([(None, None)])


def test_the_colours_go_from_the_best_down_and_unknown_last():
    kept = {"doubt": "Small doubt", "note": "Unknown", "right": "Right price", "risk": "At your risk", "steal": "Steal"}
    assert list(behaviour._colours({**kept, "warning": "Warning"})) == [
        "steal", "right", "doubt", "warning", "risk", "note",
    ]  # fmt: skip
