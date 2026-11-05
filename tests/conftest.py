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
def players(state):
    from kbp.domain import players as dplayers
    from kbp.ingest import state_io

    pl = state_io.build_players_index()
    pl = dplayers.current_index(pl, state)
    return pl


@pytest.fixture
def golden():
    """golden(name, obj): compare obj with tests/fixtures/golden/<name>.json. A changed number fails with a
    diff you review; KBP_UPDATE_GOLDEN=1 rewrites the file to approve it."""

    def check(name, obj):
        path = GOLDEN / f"{name}.json"
        actual = json.loads(json.dumps(obj, sort_keys=True, default=str))
        if os.environ.get("KBP_UPDATE_GOLDEN") or not path.exists():
            path.write_text(json.dumps(actual, indent=2, sort_keys=True) + "\n")
            return
        expected = json.loads(path.read_text())
        assert actual == expected, f"{name} differs from golden; review the change, then rerun with KBP_UPDATE_GOLDEN=1"

    return check
