# 0008. Distinct types for player, manager and gameweek ids; a strict model for every stored shape

**Status:** Accepted
**Date:** 2026-11-11

## Context
A player id, a manager name and a gameweek label are all strings, and the code passes them around in the same
dictionaries. Swapping two (a manager where a gameweek goes) type-checks and fails quietly: the lookup returns
nothing and the board shows an empty row. The state model also allowed unknown keys, so a typo or a helper that
leaked into the state was carried along without complaint.

## Decision
- `Pid`, `Manager` and `GwLabel` are `typing.NewType`s of `str` (`kbp.records`). They are minted only where a raw
  string becomes one: the CSV and API parsers (`canon_mgr`, `parse_player_stats`, the roster parsers), the league
  configuration (`League.managers`, `renames`, `team_ids`), `gameweek.label` and `gameweek.canonical`. Everything
  downstream receives them already typed, so passing the wrong kind of string is a `mypy` error.
- Every stored shape in `kbp.ingest.schema` (state, meta, player stat, standings week, matchup, claim pair, failed
  bid, trade event and asset, bench flag, provenance) is a pydantic model with `extra="forbid"`. A key nobody
  declared fails validation on load and on save.
- Board output (`Row`, a `dict[str, Any]`) stays untyped on purpose: each board is a document for one template and
  is pinned by its golden file (see `kbp.records`).

## Consequences
- The first strict validation found a real defect: failed bids stored the parse-order helper `__i`. It is no longer
  stored and schema v3 removes it from existing files (`kbp migrate`).
- Moving to the new types took about 80 annotation fixes and no behaviour change (NewType is the identity at run
  time); the golden files and replay are unchanged.
- Adding a field means declaring it in the model, and a migration if existing files need it. That is the point.
- `Any` remains in the board and DataFrame code (156 mentions across the package, down from 187), where the shape
  is the template's rather than the domain's.
