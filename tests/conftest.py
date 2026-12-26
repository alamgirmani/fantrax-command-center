"""Tests run against a frozen copy of the GW9 inputs, extracted to a temp dir and selected with
KBP_ROOT before kbp is imported, so no test depends on the live repo data moving week to week."""

import copy
import json
import math
import os
import tarfile
import tempfile
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
_root = Path(tempfile.mkdtemp(prefix="kbp-fixture-"))
with tarfile.open(HERE / "fixtures" / "gw9.tar.gz") as _t:
    _t.extractall(_root, filter="data")
os.environ["KBP_ROOT"] = str(_root)  # must happen before the first `import kbp`

GOLDEN = HERE / "fixtures" / "golden"


@pytest.fixture(scope="session", autouse=True)
def _short_simulations():
    """The auction played a few times instead of hundreds: no test reads its odds, and a full run takes a minute of
    every build."""
    from kbp.analytics import auction_sim

    auction_sim.SIMS = auction_sim.CHECKS = 6  # type: ignore[misc]


def pytest_addoption(parser):
    parser.addoption("--shard", metavar="K/N", help="run the K-th of N groups of about equal length (tests/shards.py)")


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--shard"):
        return
    from tests import shards

    k, n = shards.parse(config.getoption("--shard"))
    card_files = {i.path.name for i in items if "board_data" in i.fixturenames}
    units = {i: shards.unit(i.path.name, card_files) for i in items}
    group = shards.deal(units.values(), n)
    config.hook.pytest_deselected(items=[i for i in items if group[units[i]] != k])
    items[:] = [i for i in items if group[units[i]] == k]


@pytest.fixture(scope="session")
def state():
    from kbp.ingest.state_io import load_state
    from kbp.paths import STATE_PATH

    return load_state(json_path=STATE_PATH)


@pytest.fixture(scope="session")
def season():
    """One Season over the frozen inputs, shared by every test that needs derived data."""
    from kbp.analytics.season import Season

    return Season()


@pytest.fixture(scope="session")
def board_data(season):
    """Every registered board computed once (the slow ones fit models), as the build would store them."""
    import json

    from kbp.boards import BOARDS, to_json

    return {name: json.loads(to_json(b.compute(season))) for name, b in BOARDS.items()}


@pytest.fixture(scope="session")
def page_boards():
    """Every board of a real build, all of them full and the same on every computer (tests/make_page_boards.py)."""
    from tests import make_page_boards

    return make_page_boards.load()


@pytest.fixture
def mutable_state(state):
    return copy.deepcopy(state)


@pytest.fixture(scope="session")
def lg():
    """The active league configuration (config/league.yaml)."""
    from kbp import league

    return league.LEAGUE


@pytest.fixture(scope="session")
def players(state, lg):
    from kbp.domain import players as dplayers
    from kbp.ingest import state_io

    pl = state_io.build_players_index(lg)
    pl = dplayers.current_index(pl, state)
    return pl


GOLDEN_DIGITS = 9  # significant digits compared: far below anything shown, far above the last-bit noise of BLAS


def settle_floats(obj):
    """obj with every float rounded to GOLDEN_DIGITS significant digits. A least-squares fit or a summation
    can differ in the last bits between machines (different BLAS, different SIMD), so exact equality on
    floats fails on a computer that is not the one that wrote the golden file."""
    if isinstance(obj, float):
        return float(f"{obj:.{GOLDEN_DIGITS}g}")
    if isinstance(obj, dict):
        return {k: settle_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [settle_floats(v) for v in obj]
    return obj


def near(a, b):
    """Whether two documents agree, numbers to a part in ten million or a millionth: a fit that searches for its answer
    stops that close to it on one machine and another, which is coarser than the last-bit noise `settle_floats`
    absorbs."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(near(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(near, a, b))
    if isinstance(a, float) and isinstance(b, int | float) and not isinstance(b, bool):
        return math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-6)
    return type(a) is type(b) and a == b


def alike(a, b):
    return settle_floats(a) == settle_floats(b)


THIN_ABOVE = 12  # a list or table longer than this is thinned in a board's golden file
THIN_KEEPS = 5


def _numbers(obj):
    """Every number anywhere in obj."""
    if isinstance(obj, dict | list):
        for v in obj.values() if isinstance(obj, dict) else obj:
            yield from _numbers(v)
    elif isinstance(obj, int | float) and not isinstance(obj, bool):
        yield obj


def thin(obj):
    """obj small enough to review: a long list or table keeps THIN_KEEPS entries spread over it, with how many there are
    and what all their numbers and their sizes add up to, so a changed number in an entry left out still shows. A dict
    with plain values in it is one record, not a table, and keeps its fields."""
    if not isinstance(obj, dict | list):
        return obj
    record = isinstance(obj, dict) and not all(isinstance(v, dict | list) for v in obj.values())
    if record or len(obj) <= THIN_ABOVE:
        return {k: thin(v) for k, v in obj.items()} if isinstance(obj, dict) else [thin(v) for v in obj]
    keys = sorted(obj) if isinstance(obj, dict) else range(len(obj))
    numbers = list(_numbers(obj))
    return {
        "entries": len(obj),
        "sum": math.fsum(numbers),
        "sum_of_sizes": math.fsum(map(abs, numbers)),
        "kept": {
            str(keys[i * (len(keys) - 1) // (THIN_KEEPS - 1)]): thin(obj[keys[i * (len(keys) - 1) // (THIN_KEEPS - 1)]])
            for i in range(THIN_KEEPS)
        },
    }


@pytest.fixture
def golden():
    """golden(name, obj): compare obj with tests/fixtures/golden/<name>.json, floats to GOLDEN_DIGITS
    significant digits. A changed number, or a missing file, fails; KBP_UPDATE_GOLDEN=1 rewrites the file to approve
    it."""

    def check(name, obj, same=alike):
        path = GOLDEN / f"{name}.json"
        actual = json.loads(json.dumps(obj, sort_keys=True, default=str))
        if os.environ.get("KBP_UPDATE_GOLDEN"):
            path.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            return
        assert path.exists(), f"no golden file {path.name}: write it with KBP_UPDATE_GOLDEN=1, review it and commit it"
        expected = json.loads(path.read_text(encoding="utf-8"))
        assert same(actual, expected), (
            f"{name} differs from golden; review the change, then rerun with KBP_UPDATE_GOLDEN=1"
        )

    return check
