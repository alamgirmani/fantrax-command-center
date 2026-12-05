# 0013. Fantrax's final record, when it exists, decides a finished week's score

**Status:** Accepted
**Date:** 2026-12-05
**Supersedes:** [0003](0003-standings-are-authoritative-for-matchups.md) for every week with a final record

## Context
ADR 0003 made the standings' week-on-week change in FPts the score of a week, because the matchup page and the
standings disagreed after the fact (GW3 and GW4 by up to about three points per team) and an API pull taken during
GW8 was not final. At the time no record taken after the week was settled existed.

Since then the daily pull keeps `final_matchups_gw<n>`, Fantrax's matchup scores taken after the end-of-week autosub
batch and once stat corrections stopped counting (six hours after the last match). Comparing it with the stored
scores for GW1-GW13 showed:

- The GW3/GW4 disagreement is a timing effect, not a scoring one. A standings snapshot taken before GW3's stat
  corrections landed (a clearance, an interception, a dispossession, each worth a point or less) moved those points
  into GW4's change. For every affected team, the two weeks together are identical in both sources (Grey Wardens:
  77 + 75 stored, 80.25 + 71.75 in the final record, 152 either way).
- The final record's season totals equal the GW13 league table to the hundredth for every team.
- No week's result (W/D/L) differs between the two, so the table never depended on the choice.

## Decision
A week's matchup scores come from its `final_matchups` pull when one exists, recorded with provenance kind
`api_final`. Nothing overrides them: an export's restated block skips the week, and
`reconcile_matchups_with_standings` leaves it alone. Weeks without a final record keep ADR 0003's rule (API pull,
then the export's own-week block, then the standings' change).

## Consequences
- Each week's score is the one Fantrax shows for that week, with corrections in the week they belong to, so the
  per-week views (luck, flips, forecasts scored against results) use the official numbers.
- `matchups_tie_to_standings` still holds: it compares season totals, which the final record matches exactly.
- The rebuilt lineups reproduce 121 of 130 final scores to the cent. The other 9 (GW3 and GW4) are a limit of the
  data: player stats arrive as season-to-date snapshots, so a corrected stat lands in whichever week's snapshot first
  includes it. The final record's per-team category totals show which stat moved (a ±1 in one category), but not
  for which player.
- `tests/test_weekly.py::test_fantraxs_final_record_of_a_week_is_never_overridden` enforces the rule.
