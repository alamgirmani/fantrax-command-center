# 0002. Layering, an acyclic import graph and pure analytics are enforced by tests

**Status:** Accepted
**Date:** 2026-11-05

## Context
The first version was a handful of scripts that imported each other freely. A refactor once broke the weekly
ingest silently because it called helpers that had moved. Diagrams and conventions do not survive a season of weekly
patches; a failing test does.

## Decision
Dependencies point one way: `records/paths/league/gameweek -> ingest -> domain -> analytics -> render`, with the
orchestrators (`build`, `cli`, `weekly`, `replay`, `guards`, `verify`, `invariants`, `boards`) on top. Only
`kbp.ingest` touches the disk; analytics are functions of the state and of what `ingest.loaders` hands them, and take
the `League` as an argument. `tests/quality.py` checks: no upward import, no import cycle (counting imports inside
functions), no disk call in `analytics`, only named process edges read the active league, no dead code.

## Consequences
- Any board can be tested from plain data, and a missing file is handled in one place.
- A new module must be placed in a layer; the test names the offending import.
- The cost is some indirection (loaders, `Season` for shared derivations) that a script would not need.
