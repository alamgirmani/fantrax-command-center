# 0001. The season state is one validated JSON file, versioned and migrated on load

**Status:** Accepted
**Date:** 2026-11-11

## Context
The season is ten managers, nine to thirty-eight gameweeks and a few thousand player lines: about 6.5 MB. One
person runs the weekly cycle on a laptop. The state is read by every board and rewritten by every ingest. An early
version of the pipeline could leave a half-written file behind, and a misshapen file only showed up three tabs later.
A database would add a service, a driver and a migration tool to solve a problem a file does not have at this size.

## Decision
- The state is one JSON document, `data/state/live-season-state.json`, described by TypedDicts (`kbp.records`) for
  the code and by pydantic models (`kbp.ingest.schema`) for the file boundary.
- It is validated on every load and every save. A save writes a sibling file, re-reads and validates it, then swaps
  it in with `os.replace`; the previous good copy stays as `.prev`.
- `meta.schema_version` names the shape. `kbp.ingest.migrations.migrate` upgrades an older file one version at a
  time on load, refuses a newer one, and writes nothing; the upgraded shape reaches disk on the next save or with
  `kbp migrate`. The code therefore only ever sees the newest shape.
- Weekly input reaches `run_weekly_update` as one frozen value, `WeekInputs`, never as a list of loose arguments.

## Consequences
- Easy: diffing, backing up, replaying, shipping the repo as a git bundle. A corrupt state fails at the boundary.
- Costly: every change to the shape needs a version bump, a migration and a test in `tests/test_migrations.py`.
  The file is rewritten whole on every save, which is fine at this size and would not be at ten times it.
- Revisit when the state outgrows tens of megabytes or a second writer appears.

## Addendum (2026-11-11): the state file and repository size
The state is ~6.7 MB of JSON and has been committed 16 times. After `git gc --aggressive` the whole repository,
history included, is 4.3 MB: git stores the versions as deltas, and the file changes little from week to week. A
history rewrite (filter-repo, release assets, snapshots outside git) would cost more than it saves, so the state
stays in the tree. Revisit if the packed repository passes ~50 MB, or when a second season's state is added. Run
`git gc` after a batch of state commits; `.gitattributes` keeps the file out of text diffs.
