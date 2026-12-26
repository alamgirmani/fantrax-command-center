"""The golden comparison absorbs last-bit float noise between machines and nothing coarser."""

from tests.conftest import THIN_ABOVE, THIN_KEEPS, near, settle_floats, thin


def test_only_last_bit_noise_is_forgiven():
    # last bit noise between machines compares equal
    # the Edge Lab confidence interval as three machines computed it
    mac, linux, windows = 0.08974389940653005, 0.08974389940653016, 0.0897438994065301
    assert settle_floats(mac) == settle_floats(linux) == settle_floats(windows)

    # a real change still fails
    assert settle_floats(0.0897438994) != settle_floats(0.0897439994)
    assert settle_floats({"a": [1.5, {"b": 2.25}]}) == {"a": [1.5, {"b": 2.25}]}
    assert settle_floats({"n": 3, "s": "x", "none": None}) == {"n": 3, "s": "x", "none": None}


def test_a_thinned_table_still_shows_any_changed_number():
    short = {"a": [1, 2], "b": None}
    assert thin(short) == short  # nothing to thin

    table = {f"p{i:03}": {"pts": float(i), "name": "x"} for i in range(THIN_ABOVE * 4)}
    small = thin(table)
    assert small["entries"] == len(table) and len(small["kept"]) == THIN_KEEPS
    assert {"p000", f"p{len(table) - 1:03}"} <= set(small["kept"])  # both ends are kept
    left_out = next(k for k in table if k not in small["kept"])
    assert thin({**table, left_out: {"pts": 0.5, "name": "x"}}) != small
    assert thin({**table, left_out: {**table[left_out], "pts": -table[left_out]["pts"]}}) != small  # a flipped sign
    assert thin(list(table.values()))["sum"] == small["sum"]


def test_near_forgives_a_fits_stopping_point_and_nothing_coarser():
    assert near({"a": [0.00797407, "x", None, 3]}, {"a": [0.00797408, "x", None, 3]})
    assert not near({"a": 0.0079}, {"a": 0.0080})
    assert not near({"a": 1}, {"a": 2}) and not near([1.0], [1.0, 2.0]) and not near({"a": 1.0}, {"b": 1.0})
    assert not near(1.0, None) and not near(1.0, True) and not near("x", "y")
