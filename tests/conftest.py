"""Tests run against a frozen copy of the GW9 inputs, extracted to a temp dir and selected with
KBP_ROOT before kbp is imported, so no test depends on the live repo data moving week to week."""

import copy
import json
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
    auction_sim.PLANS = 2  # type: ignore[misc]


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


@pytest.fixture
def golden():
    """golden(name, obj): compare obj with tests/fixtures/golden/<name>.json, floats to GOLDEN_DIGITS
    significant digits. A changed number fails with a diff you review; KBP_UPDATE_GOLDEN=1 rewrites the
    file to approve it."""

    def check(name, obj):
        path = GOLDEN / f"{name}.json"
        actual = json.loads(json.dumps(obj, sort_keys=True, default=str))
        if os.environ.get("KBP_UPDATE_GOLDEN") or not path.exists():
            path.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            return
        expected = json.loads(path.read_text(encoding="utf-8"))
        assert settle_floats(actual) == settle_floats(expected), (
            f"{name} differs from golden; review the change, then rerun with KBP_UPDATE_GOLDEN=1"
        )

    return check
