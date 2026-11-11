# 0004. Starting XIs are rebuilt from the lineup-change log and kept only if they reproduce the score

**Status:** Accepted
**Date:** 2026-11-06

## Context
The starting XI behind each gameweek feeds the bench-watch and outcome-flip analyses, which are the evidence for
calling a manager's decision a mistake. The stored XIs came from roster pulls taken at an arbitrary moment (some
before the week's edits), so against the official scores GW5-GW7 and GW9 were off by 3 to 14 points per team on
average. Fantrax exports a log of every Active/Reserve move with a timestamp and the gameweek it was for.

## Decision
`kbp.ingest.lineup_log` walks backward from the latest roster pull (taken before its gameweek is played, so no
automatic substitution has touched it), undoing newest first the lineup edits, waiver pickups and trades, to give
each earlier gameweek's XI as the manager set it. A pickup takes over the dropped player's slot; a trade does the
same player for player; at equal timestamps a roster move precedes a lineup edit. A rebuilt lineup is valid only
with eleven starters, all on the roster. Per manager-week the system keeps whichever of the stored and rebuilt XI
reproduces the official matchup score better after the auto-sub rule, so a wrong rebuild cannot replace a good pull.

## Consequences
- Mean gap to the official score fell from 8-14 points to 0.6-2.4 for the weeks that were stale.
- The walk is exact only as far as the log, claims and trades are complete; eleven manager-weeks stay more than three
  points off and the flips board marks them unverified. A fresher claims/trades export improves the rebuild.
- Property tests pin the invariant that matters: for any sequence of swaps, `rebuild` returns every earlier lineup.
