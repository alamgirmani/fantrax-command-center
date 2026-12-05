# 0006. Every stored lineup and matchup week records where it came from

**Status:** Accepted
**Date:** 2026-11-11

## Context
A starting XI could have come from an API roster lock, a per-team roster export, names typed in chat, or a rebuild
from the lineup log, and these are not equally trustworthy. The state stored the value and forgot its source, so a
suspicious number could not be traced, and a rule such as "prefer the rebuild unless the pull matches the score"
could not be audited after the fact.

## Decision
`state["provenance"]` holds, per gameweek and manager for lineups and per gameweek for matchups, a `Source`: its
`kind` (`api_pull`, `api_final` (Fantrax's record taken after the week, ADR 0013), `roster_csv`, `matchups_csv`, `typed`, `lineup_log`, `derived`, `unrecorded`; `derived` was added by ADR 0009 for a skipped week worked out from the league table), the file it came from (API
pull file names carry the pull date) and, for matchups, how many scores the standings later overrode. Every ingest
step records the source next to the value it stores. Values stored before schema v2 are marked `unrecorded` by the
v1-to-v2 migration rather than guessed.

## Consequences
- Any lineup or score can be traced to a file, and `replay` and `compare` ignore provenance (a replay legitimately
  has different file names).
- Each new ingest path must record its source; `tests/test_migrations.py` has one test per path.
- Provenance covers lineups and matchups only; claims, trades and stats are replayable from the raw folder, which is
  the stronger guarantee.
