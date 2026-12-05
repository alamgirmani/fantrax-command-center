# 0003. The standings, not the matchup page, decide a week's score

**Status:** Superseded by [0013](0013-fantraxs-final-record-decides-a-finished-week.md) for weeks with a final record
**Date:** 2026-11-06

## Context
Replaying GW1-GW9 from the raw exports showed that Fantrax's matchup page and its standings disagree after the fact:
GW3 and GW4 differ by up to about three points per team, the next week's export restates the previous week's block,
and the API pull for GW8 was taken before the scores were final. The league table (what decides the title) is built
from the standings.

## Decision
A week's matchup score is the standings' own week-on-week change in FPts, and the result (W/D/L) is recomputed from
it. An export's block replaces a stored week only when it is the run's own gameweek; earlier blocks only fill gaps.
API pulls go in before the CSV. `reconcile_matchups_with_standings` applies the rule and logs every adjustment, and
the count is kept in `provenance.matchups[GWn].adjusted`.

## Consequences
- Matchup scores tie to the standings to the hundredth (`kbp check` verifies it), so luck and flip analyses agree
  with the table.
- A score the standings cannot confirm (no snapshot pair) is left as exported.
- If Fantrax ever corrects the standings retroactively, the matchups follow on the next ingest.
