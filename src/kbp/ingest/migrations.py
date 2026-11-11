"""Upgrade a stored season state to the current schema version, one step per version.

`meta.schema_version` records the shape a file was written in. Loading runs every step from that version up to
`SCHEMA_VERSION`, so an old file is still readable and the code only ever deals with the newest shape. A file from
a *newer* version is refused: guessing at a shape this code does not know would corrupt it on the next save.

To change the shape: bump `SCHEMA_VERSION`, write `_vN_to_vN+1`, register it in `MIGRATIONS`, and add a test with a
state in the old shape (tests/test_migrations.py)."""

from collections.abc import Callable
from typing import Any

from kbp.ingest import provenance
from kbp.ingest.schema import SCHEMA_VERSION, StateError

type Raw = dict[str, Any]  # a state as read from disk, before it is known to be valid


def _v1_to_v2(raw: Raw) -> None:
    """v2 adds `provenance`. Everything already stored has no recorded source."""
    unrecorded = provenance.UNRECORDED
    lineups = {
        label: {mgr: unrecorded.copy() for mgr in managers} for label, managers in raw.get("team_rosters", {}).items()
    }
    for label, managers in raw.get("starting_xi", {}).items():
        for mgr in managers:
            lineups.setdefault(label, {}).setdefault(mgr, unrecorded.copy())
    raw["provenance"] = {
        "lineups": lineups,
        "matchups": {label: unrecorded.copy() for label in raw.get("matchups", {})},
    }


def _v2_to_v3(raw: Raw) -> None:
    """v3 drops `__i` from failed bids: the parse-order helper had leaked into the stored records."""
    for bid in raw.get("failed_bids", []):
        bid.pop("__i", None)


MIGRATIONS: dict[int, Callable[[Raw], None]] = {1: _v1_to_v2, 2: _v2_to_v3}  # keyed by the version they upgrade FROM


def migrate(raw: Raw) -> Raw:
    """`raw` upgraded in place to the current version (and returned)."""
    version = raw.setdefault("meta", {}).get("schema_version", 1)  # a missing meta fails validation afterwards
    if version > SCHEMA_VERSION:
        raise StateError(f"state is schema v{version}, newer than this code understands (v{SCHEMA_VERSION})")
    while version < SCHEMA_VERSION:
        MIGRATIONS[version](raw)
        version += 1
        raw["meta"]["schema_version"] = version
    return raw
