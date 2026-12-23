"""CI's split of the suite: whatever the tests are, each runs on exactly one machine."""

import pytest

from tests import shards


@pytest.mark.parametrize("n", [1, 3, 4, 50])
def test_every_unit_lands_in_exactly_one_group(n):
    units = [*shards.SECONDS, *(f"test_new_{i}.py" for i in range(30))]
    dealt = shards.deal(units, n)
    assert set(dealt) == set(units)
    assert set(dealt.values()) <= set(range(1, n + 1))


def test_the_deal_does_not_depend_on_the_order_tests_are_collected():
    units = [*shards.SECONDS, "test_new.py"]
    assert shards.deal(units, 4) == shards.deal(reversed(units), 4)


def test_files_stay_whole_except_the_build_tests():
    assert shards.unit("test_a.py", "test_x", set()) == "test_a.py"
    assert shards.unit("test_a.py", "test_x", {"test_a.py"}) == "cards"
    assert shards.unit("test_build.py", "test_x", set()) == "test_build.py::test_x"


@pytest.mark.parametrize("text", ["0/4", "5/4", "2"])
def test_a_shard_that_does_not_exist_is_refused(text):
    with pytest.raises(ValueError):
        shards.parse(text)
