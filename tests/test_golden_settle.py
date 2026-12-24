"""The golden comparison absorbs last-bit float noise between machines and nothing coarser."""

from tests.conftest import settle_floats


def test_only_last_bit_noise_is_forgiven():
    # last bit noise between machines compares equal
    # the Edge Lab confidence interval as three machines computed it
    mac, linux, windows = 0.08974389940653005, 0.08974389940653016, 0.0897438994065301
    assert settle_floats(mac) == settle_floats(linux) == settle_floats(windows)

    # a real change still fails
    assert settle_floats(0.0897438994) != settle_floats(0.0897439994)
    assert settle_floats({"a": [1.5, {"b": 2.25}]}) == {"a": [1.5, {"b": 2.25}]}
    assert settle_floats({"n": 3, "s": "x", "none": None}) == {"n": 3, "s": "x", "none": None}
