"""CI's split of the suite: whatever the tests are, each runs on exactly one machine."""

import pytest

from tests import shards


def test_every_unit_lands_in_exactly_one_group_whatever_the_order():
    units = [*shards.SECONDS, *(f"test_new_{i}.py" for i in range(30))]
    for n in (1, 3, 4, 50):
        dealt = shards.deal(units, n)
        assert set(dealt) == set(units) and set(dealt.values()) <= set(range(1, n + 1))
        assert dealt == shards.deal(reversed(units), n)
    assert shards.unit("test_a.py", set()) == "test_a.py" and shards.unit("test_a.py", {"test_a.py"}) == "cards"
    for wrong in ("0/4", "5/4", "2"):
        with pytest.raises(ValueError):
            shards.parse(wrong)
