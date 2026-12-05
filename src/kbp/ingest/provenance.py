"""Where each stored lineup and matchup score came from.

The state keeps no history of its own, so without this a number in it is a fact with no source: was this
gameweek's XI a roster pull, a hand-typed list, or a reconstruction from the lineup log? Every ingest step records
the answer next to the value it stores, and a value stored before this existed is marked `unrecorded` rather than
guessed at."""

from collections.abc import Iterable

from kbp.records import GwLabel, Manager, Provenance, SeasonState, Source

UNRECORDED: Source = {"kind": "unrecorded", "file": None}


def empty() -> Provenance:
    return {"lineups": {}, "matchups": {}}


def record_lineups(state: SeasonState, gw_label: GwLabel, managers: Iterable[Manager], source: Source) -> None:
    by_manager = state["provenance"]["lineups"].setdefault(gw_label, {})
    for mgr in managers:
        by_manager[mgr] = source.copy()  # a copy, so no two entries share one dict


def record_matchups(state: SeasonState, gw_labels: Iterable[GwLabel], source: Source) -> None:
    for label in gw_labels:
        state["provenance"]["matchups"][label] = source.copy()


def is_final(state: SeasonState, gw_label: GwLabel) -> bool:
    """Whether the week's matchup scores are Fantrax's final record (taken after stat corrections stopped counting):
    official, so neither an export block nor the standings may override them."""
    return state["provenance"]["matchups"].get(gw_label, UNRECORDED)["kind"] == "api_final"


def note_adjusted(state: SeasonState, gw_label: GwLabel, count: int = 1) -> None:
    """A stored matchup score was overridden by the standings."""
    entry = state["provenance"]["matchups"].setdefault(gw_label, UNRECORDED.copy())
    entry["adjusted"] = entry.get("adjusted", 0) + count
